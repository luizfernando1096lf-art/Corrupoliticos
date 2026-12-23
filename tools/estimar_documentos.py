"""Estima o espaco necessario para baixar os comprovantes de um ano.

A amostragem e estratificada por tipo de link (PDF direto, portal NFC-e, etc.),
porque os links da Camara misturam PDFs com paginas de "Nota Fiscal Eletronica"
que redirecionam para portais estaduais da SEFAZ (captcha, JavaScript ou
verificacao) e nao podem ser arquivadas automaticamente.

Mede o tamanho real via HTTP (HEAD ou requisicao com Range), sem gravar nada, e
extrapola para o total de links unicos de cada estrato.

Uso:
    python -m src.localdb start
    python tools/estimar_documentos.py --ano 2026 --amostra 80
    python tools/estimar_documentos.py --ano 2026 --amostra 80 --json estimativa.json
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.config import Settings  # noqa: E402
from src.database.connection import Database  # noqa: E402

UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
    )
}

LIMITE_LEITURA = 8 * 1024 * 1024  # teto de seguranca ao ler corpo sem Content-Length


def classificar_url(url: str) -> str:
    """Tipo declarado pela URL, usado apenas para estratificar a amostra."""
    u = url.lower()
    if "nota-fiscal-eletronica" in u:
        return "nfe"
    if ".pdf" in u:
        return "pdf"
    return "outro"


@dataclass
class Medicao:
    url: str
    fonte: str = ""
    grupo: str = ""
    status: int | None = None
    tipo: str = ""
    tamanho: int = 0
    categoria: str = "erro"
    erro: str = ""
    amostra_corpo: str = ""

    @property
    def e_pdf(self) -> bool:
        return self.categoria == "pdf"

    @property
    def e_portal(self) -> bool:
        return self.categoria == "portal_nfe"


def _categoria_por_tipo(tipo: str) -> str:
    if tipo == "application/pdf":
        return "pdf"
    if tipo.startswith("image/"):
        return "imagem"
    if "html" in tipo or "xml" in tipo:
        return "html"
    return "outro"


def _medir_get(url: str, timeout: int) -> Medicao:
    medicao = Medicao(url=url)
    try:
        resposta = requests.get(
            url,
            allow_redirects=True,
            timeout=timeout,
            headers={**UA, "Range": "bytes=0-1023"},
            stream=True,
        )
        medicao.status = resposta.status_code
        medicao.tipo = (resposta.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if resposta.status_code == 204:
            medicao.categoria = "vazio"
            medicao.erro = "sem documento digitalizado (204)"
            resposta.close()
            return medicao
        if resposta.status_code >= 400:
            medicao.erro = f"HTTP {resposta.status_code}"
            resposta.close()
            return medicao

        faixa = resposta.headers.get("Content-Range") or ""
        if resposta.status_code == 206 and "/" in faixa:
            total = faixa.rsplit("/", 1)[1]
            if total.isdigit():
                medicao.tamanho = int(total)
                medicao.categoria = _categoria_por_tipo(medicao.tipo)
                resposta.close()
                return medicao

        # Servidor ignorou o Range: le um trecho para classificar e medir.
        lido = 0
        pedaco = b""
        for bloco in resposta.iter_content(64 * 1024):
            lido += len(bloco)
            if len(pedaco) < 4096:
                pedaco += bloco
            if lido >= LIMITE_LEITURA:
                break
        resposta.close()
        medicao.tamanho = lido
        medicao.amostra_corpo = pedaco[:1200].decode("utf-8", "replace")
        medicao.categoria = _categoria_por_tipo(medicao.tipo)
        if medicao.categoria == "html":
            texto = medicao.amostra_corpo.lower()
            if (
                "nota fiscal" in texto
                or "nfce" in texto
                or "captcha" in texto
                or classificar_url(url) == "nfe"
            ):
                medicao.categoria = "portal_nfe"
                medicao.erro = "pagina de portal NFC-e (nao e o documento)"
        return medicao
    except Exception as exc:  # noqa: BLE001
        medicao.erro = f"{type(exc).__name__}: {exc}"[:160]
        return medicao


def medir(url: str, timeout: int = 30) -> Medicao:
    medicao = Medicao(url=url, grupo=classificar_url(url))
    try:
        resposta = requests.head(url, allow_redirects=True, timeout=timeout, headers=UA)
        medicao.status = resposta.status_code
        medicao.tipo = (resposta.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if resposta.status_code == 204:
            medicao.categoria = "vazio"
            medicao.erro = "sem documento digitalizado (204)"
            return medicao
        if resposta.status_code >= 400:
            resposta.close()
            return _medir_get(url, timeout)
        tamanho = resposta.headers.get("Content-Length")
        categoria = _categoria_por_tipo(medicao.tipo)
        if tamanho and int(tamanho) > 0 and categoria != "html":
            medicao.tamanho = int(tamanho)
            medicao.categoria = categoria
            return medicao
        resposta.close()
        return _medir_get(url, timeout)
    except Exception as exc:  # noqa: BLE001
        medicao.erro = f"{type(exc).__name__}: {exc}"[:160]
        return medicao


@dataclass
class Fonte:
    fonte: str
    notas: int = 0
    com_link: int = 0
    links_unicos: int = 0
    por_grupo: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    medicoes: list[Medicao] = field(default_factory=list)

    def do_grupo(self, grupo: str) -> list[Medicao]:
        return [m for m in self.medicoes if m.grupo == grupo]


def _carregar(db: Database, ano: int) -> list[Fonte]:
    with db.cursor() as cur:
        cur.execute(
            """
            SELECT fonte,
                   COUNT(*) AS notas,
                   SUM(url_documento IS NOT NULL AND TRIM(url_documento) <> '') AS com_link,
                   COUNT(DISTINCT CASE
                       WHEN url_documento IS NOT NULL AND TRIM(url_documento) <> ''
                       THEN url_documento END) AS links_unicos
            FROM despesas
            WHERE ano = %s
            GROUP BY fonte
            ORDER BY notas DESC
            """,
            (ano,),
        )
        fontes = {
            str(row["fonte"]): Fonte(
                fonte=str(row["fonte"]),
                notas=int(row["notas"] or 0),
                com_link=int(row["com_link"] or 0),
                links_unicos=int(row["links_unicos"] or 0),
            )
            for row in cur.fetchall()
        }
        cur.execute(
            """
            SELECT fonte, url_documento
            FROM despesas
            WHERE ano = %s
              AND url_documento IS NOT NULL AND TRIM(url_documento) <> ''
            """,
            (ano,),
        )
        vistos: dict[str, set[str]] = defaultdict(set)
        for row in cur.fetchall():
            fonte = str(row["fonte"])
            url = str(row["url_documento"])
            if url in vistos[fonte]:
                continue
            vistos[fonte].add(url)
            fontes[fonte].por_grupo[classificar_url(url)].append(url)
    return list(fontes.values())


def _amostrar(fonte: Fonte, quantidade: int, seed: int) -> None:
    for grupo, urls in sorted(fonte.por_grupo.items()):
        if not urls:
            continue
        rng = random.Random(f"{seed}-{fonte.fonte}-{grupo}")
        escolhidas = rng.sample(urls, min(quantidade, len(urls)))
        print(
            f"  {fonte.fonte}/{grupo}: medindo {len(escolhidas)} de {len(urls):,} links...".replace(",", "."),
            flush=True,
        )
        with ThreadPoolExecutor(max_workers=8) as pool:
            medicoes = list(pool.map(medir, escolhidas))
        for medicao, escolhida in zip(medicoes, escolhidas):
            medicao.fonte = fonte.fonte
            medicao.grupo = grupo
            medicao.url = escolhida
        fonte.medicoes.extend(medicoes)


def _gb(valor: float) -> str:
    return f"{valor / 1_000_000_000:,.2f} GB".replace(",", ".")


def _mb(valor: float) -> str:
    return f"{valor / 1_000_000:,.2f} MB".replace(",", ".")


def _num(valor: float) -> str:
    return f"{valor:,.0f}".replace(",", ".")


@dataclass
class EstimativaGrupo:
    fonte: str
    grupo: str
    links: int
    amostra: int
    pdfs: int
    portais: int
    vazios: int
    erros: int
    media: float
    mediana: float
    p90: float
    desvio: float
    total: float
    total_min: float
    total_max: float
    tamanhos: list[int] = field(default_factory=list)

    @property
    def taxa_pdf(self) -> float:
        return self.pdfs / self.amostra if self.amostra else 0.0


def _bootstrap_media(valores: list[int], reamostras: int = 10_000, seed: int = 7) -> tuple[float, float]:
    """Intervalo de 95% para a media, robusto a caudas longas."""
    if len(valores) < 3:
        return 0.0, 0.0
    rng = random.Random(f"bootstrap-{seed}-{len(valores)}")
    medias = []
    n = len(valores)
    for _ in range(reamostras):
        amostra = [valores[rng.randrange(n)] for _ in range(n)]
        medias.append(sum(amostra) / n)
    medias.sort()
    return medias[int(0.025 * reamostras)], medias[int(0.975 * reamostras) - 1]


def _estimar(fonte: Fonte) -> list[EstimativaGrupo]:
    resultados: list[EstimativaGrupo] = []
    for grupo, urls in sorted(fonte.por_grupo.items()):
        medicoes = fonte.do_grupo(grupo)
        if not medicoes:
            continue
        pdfs = [m for m in medicoes if m.e_pdf]
        n = len(medicoes)
        media = statistics.fmean(m.tamanho for m in pdfs) if pdfs else 0.0
        desvio = statistics.stdev(m.tamanho for m in pdfs) if len(pdfs) > 1 else 0.0
        amostra_ordenada = sorted(m.tamanho for m in pdfs)
        p90 = (
            amostra_ordenada[max(0, int(round(0.9 * (len(amostra_ordenada) - 1))))]
            if amostra_ordenada
            else 0.0
        )
        validos_estimados = len(urls) * (len(pdfs) / n)
        tamanhos = [m.tamanho for m in pdfs]
        if len(tamanhos) >= 3:
            media_min, media_max = _bootstrap_media(tamanhos, seed=7)
        else:
            erro = 1.96 * desvio / (len(pdfs) ** 0.5) if len(pdfs) > 1 else 0.0
            media_min, media_max = max(0.0, media - erro), media + erro
        resultados.append(
            EstimativaGrupo(
                fonte=fonte.fonte,
                grupo=grupo,
                links=len(urls),
                amostra=n,
                pdfs=len(pdfs),
                portais=sum(1 for m in medicoes if m.e_portal),
                vazios=sum(1 for m in medicoes if m.categoria == "vazio"),
                erros=sum(1 for m in medicoes if m.categoria in {"erro", "html", "outro", "imagem"}),
                media=media,
                mediana=statistics.median(m.tamanho for m in pdfs) if pdfs else 0.0,
                p90=p90,
                desvio=desvio,
                total=validos_estimados * media,
                total_min=validos_estimados * media_min,
                total_max=validos_estimados * media_max,
                tamanhos=tamanhos,
            )
        )
    return resultados


def _relatorio(ano: int, fontes: list[Fonte], estimativas: list[EstimativaGrupo]) -> dict:
    print(f"\nAno analisado: {ano}")
    print("=" * 78)

    total_notas = sum(f.notas for f in fontes)
    total_links = sum(f.links_unicos for f in fontes)
    print(f"Notas no banco: {_num(total_notas)}")
    print(f"Notas com link: {_num(sum(f.com_link for f in fontes))}")
    print(f"Links unicos: {_num(total_links)}")

    total_arquivavel = 0.0
    total_pdfs = 0.0
    total_portais = 0
    total_vazios = 0

    for fonte in fontes:
        print(f"\n[{fonte.fonte}]  notas: {_num(fonte.notas)} | links unicos: {_num(fonte.links_unicos)}")
        for est in [e for e in estimativas if e.fonte == fonte.fonte]:
            print(
                f"  grupo '{est.grupo}': {_num(est.links)} links | "
                f"amostra {est.amostra} | PDF {est.pdfs} | portal {est.portais} | "
                f"vazio {est.vazios} | outros {est.erros}"
            )
            if est.pdfs:
                print(
                    f"    PDF medio {_mb(est.media)} | mediana {_mb(est.mediana)} | "
                    f"p90 {_mb(est.p90)}"
                )
                print(
                    f"    estimativa: {_num(est.links * est.taxa_pdf)} arquivos x "
                    f"{_mb(est.media)} = {_gb(est.total)} "
                    f"(faixa {_gb(est.total_min)} a {_gb(est.total_max)})"
                )
            if est.portais:
                print(
                    f"    ATENCAO: {est.portais}/{est.amostra} sao paginas de portal NFC-e, "
                    "nao documentos baixaveis automaticamente."
                )
            total_arquivavel += est.total
            total_pdfs += est.links * est.taxa_pdf
            total_portais += est.portais
            total_vazios += est.vazios

    total_min = sum(e.total_min for e in estimativas)
    total_max = sum(e.total_max for e in estimativas)

    print("\n" + "=" * 78)
    print(f"DOCUMENTOS ARQUIVAVEIS (PDF) ESTIMADOS: {_num(total_pdfs)}")
    print(f"ESPACO BRUTO ESTIMADO: {_gb(total_arquivavel)}")
    print(f"Faixa de confianca da media (95%): {_gb(total_min)} a {_gb(total_max)}")

    portais_totais = sum(
        e.links * (e.portais / e.amostra) for e in estimativas if e.amostra and e.portais
    )
    if portais_totais:
        print(
            "Links de portal NFC-e (nao arquivaveis automaticamente): "
            f"{_num(portais_totais)}"
        )
    if total_vazios:
        print("Ha documentos sem digitalizacao (HTTP 204) na amostra.")

    texto = total_pdfs * 8_000
    ocr_tmp = total_pdfs * 0.3 * 2 * 300_000
    embeddings = total_pdfs * 10 * 1536 * 4 * 1.15
    print("\nEspaco adicional para cruzamento com IA:")
    print(f"- texto extraido + metadados: {_gb(texto)} (8 KB/documento)")
    print(
        f"- imagens temporarias para OCR: {_gb(ocr_tmp)} "
        "(30% dos PDFs digitalizados, 2 paginas x 300 KB; apagaveis)"
    )
    print(
        f"- embeddings para busca semantica: {_gb(embeddings)} "
        "(10 trechos/documento x 1.536 dimensoes, float32 + 15% de indice)"
    )

    cenario_texto = total_arquivavel + texto
    cenario_busca = total_arquivavel + texto + embeddings
    cenario_pico = total_arquivavel + texto + ocr_tmp + embeddings
    print(f"\nPDFs + texto: {_gb(cenario_texto)}")
    print(f"PDFs + texto + embeddings: {_gb(cenario_busca)}")
    print(f"Pico durante o processamento (com OCR): {_gb(cenario_pico)}")
    print(f"Recomendacao com 20% de folga: {_gb(cenario_busca * 1.2)} livres")

    horas = total_pdfs / (4 * 3600)
    print(
        f"\nTempo de download: ~{horas:.1f} h a 4 arquivos/s; "
        f"~{horas*4:.1f} h a 1 arquivo/s."
    )

    return {
        "ano": ano,
        "notas": total_notas,
        "links_unicos": total_links,
        "documentos_pdf_estimados": round(total_pdfs),
        "gb_bruto": round(total_arquivavel / 1_000_000_000, 3),
        "gb_bruto_min": round(total_min / 1_000_000_000, 3),
        "gb_bruto_max": round(total_max / 1_000_000_000, 3),
        "gb_texto": round(texto / 1_000_000_000, 3),
        "gb_embeddings": round(embeddings / 1_000_000_000, 3),
        "gb_ocr_temporario": round(ocr_tmp / 1_000_000_000, 3),
        "gb_total_recomendado": round(cenario_busca * 1.2 / 1_000_000_000, 3),
        "links_portal_nfe": portais_totais,
        "por_grupo": [asdict(e) for e in estimativas],
        "falhas": [
            {
                "fonte": m.fonte,
                "grupo": m.grupo,
                "url": m.url,
                "categoria": m.categoria,
                "status": m.status,
                "erro": m.erro,
            }
            for f in fontes
            for m in f.medicoes
            if not m.e_pdf
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ano", type=int, default=2026)
    parser.add_argument("--amostra", type=int, default=80, help="links por estrato")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--fonte", action="append", default=[], help="limita a uma fonte (repetivel)")
    parser.add_argument("--json", dest="arquivo_json", default="")
    args = parser.parse_args()

    db = Database(Settings.load().db, pool_size=2)
    db.connect()
    try:
        fontes = _carregar(db, args.ano)
        if args.fonte:
            desejadas = {f.lower() for f in args.fonte}
            fontes = [f for f in fontes if f.fonte.lower() in desejadas]
        print(f"Carregados {_num(sum(f.links_unicos for f in fontes))} links unicos de {args.ano}.")
        for fonte in fontes:
            _amostrar(fonte, args.amostra, args.seed)
        estimativas = [e for fonte in fontes for e in _estimar(fonte)]
        resumo = _relatorio(args.ano, fontes, estimativas)
        if args.arquivo_json:
            saida = Path(args.arquivo_json)
            saida.write_text(json.dumps(resumo, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"\nResultado salvo em {saida}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
