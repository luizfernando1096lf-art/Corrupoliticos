"""Importação das planilhas públicas de sanções (CEIS e CNEP).

Os arquivos são baixados do Portal da Transparência sem chave de API, no
formato ZIP com um CSV separado por ``;`` e codificação latin-1. Apenas
pessoas jurídicas têm o CNPJ reaproveitado; para pessoas físicas o CPF **não**
é gravado, e o cruzamento com sócios é feito pelo nome completo, com aviso de
homônimo.

Nada aqui conclui irregularidade: uma sanção pública é um fato a conferir.
"""
from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Callable, Iterable, Sequence

import requests

from src.utils.text import clean_text, normalize_key, only_digits, parse_date

BASE_URL = "https://portaldatransparencia.gov.br/download-de-dados"
DATASETS = ("ceis", "cnep")
ROTULOS = {"ceis": "CEIS", "cnep": "CNEP"}

# Colunas normalizadas dos dois arquivos. O CNEP tem uma coluna extra
# (``VALOR DA MULTA``), por isso o mapeamento é feito pelo nome do cabeçalho,
# nunca pela posição.
_COLUNAS = {
    "tipo": ("TIPO DE PESSOA",),
    "documento": ("CPF OU CNPJ DO SANCIONADO",),
    "nome": ("NOME DO SANCIONADO", "NOME INFORMADO PELO ORGAO SANCIONADOR"),
    "razao": ("RAZAO SOCIAL - CADASTRO RECEITA", "RAZAO SOCIAL"),
    "categoria": ("CATEGORIA DA SANCAO",),
    "inicio": ("DATA INICIO SANCAO",),
    "fim": ("DATA FINAL SANCAO",),
    "processo": ("NUMERO DO PROCESSO",),
    "orgao": ("ORGAO SANCIONADOR",),
    "uf_orgao": ("UF ORGAO SANCIONADOR",),
    "fundamentacao": ("FUNDAMENTACAO LEGAL",),
}


class SancoesError(RuntimeError):
    """Falha apresentável ao usuário ao baixar ou ler as sanções."""


@dataclass(frozen=True)
class SancaoPublica:
    fonte: str
    tipo_pessoa: str
    documento: str | None
    nome: str
    nome_chave: str
    categoria: str
    orgao: str
    inicio: date | None
    fim: date | None
    processo: str
    fundamentacao: str
    uf_orgao: str

    def como_dict(self) -> dict[str, Any]:
        return asdict(self)


def _nome_dataset(dataset: str) -> str:
    chave = str(dataset or "").strip().lower()
    if chave not in DATASETS:
        raise SancoesError(
            f"Conjunto desconhecido: {dataset!r}. Use 'ceis' ou 'cnep'."
        )
    return chave


def _url(dataset: str, dia: str) -> str:
    return f"{BASE_URL}/{dataset}/{dia}"


def baixar_sancoes(
    dataset: str,
    *,
    data: str | None = None,
    timeout: int = 180,
    tentativas: int = 5,
    session: requests.Session | None = None,
) -> tuple[str, bytes]:
    """Baixa o ZIP oficial e devolve ``(AAAAMMDD, conteudo)``.

    Quando ``data`` não é informada, tenta o dia atual e os anteriores, porque
    o Portal nem sempre publica o arquivo do dia em fins de semana e feriados.
    """
    chave = _nome_dataset(dataset)
    if data:
        datas = [str(data).strip()]
    else:
        hoje = date.today()
        datas = [
            (hoje - timedelta(days=atraso)).strftime("%Y%m%d")
            for atraso in range(max(1, tentativas))
        ]
    cliente = session or requests
    erros: list[str] = []
    for dia in datas:
        try:
            resposta = cliente.get(_url(chave, dia), timeout=timeout)
        except requests.RequestException as exc:
            erros.append(f"{dia}: {exc}")
            continue
        conteudo = resposta.content or b""
        if resposta.status_code == 200 and conteudo.startswith(b"PK"):
            return dia, conteudo
        erros.append(f"{dia}: HTTP {resposta.status_code}")
    detalhe = "; ".join(erros[-3:]) or "sem resposta"
    raise SancoesError(
        f"Não foi possível baixar o {ROTULOS[chave]} ({detalhe}). "
        "Tente novamente mais tarde ou use --arquivo com o ZIP/CSV local."
    )


def _decodificar(bruto: bytes) -> str:
    for codificacao in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return bruto.decode(codificacao)
        except UnicodeDecodeError:
            continue
    return bruto.decode("latin-1", errors="replace")


def extrair_texto(conteudo: bytes) -> tuple[str, str]:
    """Devolve ``(nome_do_arquivo, texto)`` de um ZIP ou de um CSV bruto."""
    if conteudo.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
                nomes = [
                    nome
                    for nome in pacote.namelist()
                    if nome.lower().endswith((".csv", ".txt"))
                ]
                if not nomes:
                    raise SancoesError("O ZIP não contém arquivo CSV.")
                nome = nomes[0]
                return nome, _decodificar(pacote.read(nome))
        except zipfile.BadZipFile as exc:
            raise SancoesError("O arquivo baixado não é um ZIP válido.") from exc
    return "arquivo.csv", _decodificar(conteudo)


def _mapa_cabecalho(cabecalho: Sequence[str]) -> dict[str, int]:
    return {
        normalize_key(coluna): indice
        for indice, coluna in enumerate(cabecalho)
        if normalize_key(coluna)
    }


def _valor(
    linha: Sequence[str], mapa: dict[str, int], coluna: str
) -> str:
    for nome in _COLUNAS.get(coluna, ()):
        indice = mapa.get(normalize_key(nome))
        if indice is not None and indice < len(linha):
            return clean_text(linha[indice])
    return ""


def parse_texto(texto: str, fonte: str) -> list[dict[str, Any]]:
    """Converte o CSV do Portal em registros normalizados (sem CPF de PF)."""
    fonte = str(fonte or "").strip().upper()[:20]
    if not fonte:
        raise SancoesError("Informe a fonte (CEIS ou CNEP) do arquivo.")
    leitor = csv.reader(io.StringIO(texto), delimiter=";", quotechar='"')
    try:
        cabecalho = next(leitor)
    except StopIteration:
        return []
    mapa = _mapa_cabecalho(cabecalho)
    if not mapa:
        raise SancoesError("Cabeçalho do CSV não reconhecido.")
    registros: list[dict[str, Any]] = []
    vistos: set[tuple[Any, ...]] = set()
    for linha in leitor:
        if not any(campo.strip() for campo in linha):
            continue
        tipo = _valor(linha, mapa, "tipo").upper()[:1]
        documento = only_digits(_valor(linha, mapa, "documento"))
        if tipo not in ("F", "J"):
            tipo = "J" if len(documento) == 14 else "F"
        nome = (
            _valor(linha, mapa, "nome")
            or _valor(linha, mapa, "razao")
            or "—"
        )
        nome = clean_text(nome)[:255]
        if not nome or nome == "—":
            continue
        categoria = clean_text(_valor(linha, mapa, "categoria"))[:255]
        orgao = clean_text(_valor(linha, mapa, "orgao"))[:255]
        inicio = parse_date(_valor(linha, mapa, "inicio"))
        fim = parse_date(_valor(linha, mapa, "fim"))
        processo = clean_text(_valor(linha, mapa, "processo"))[:120]
        fundamentacao = clean_text(_valor(linha, mapa, "fundamentacao"))[:500]
        uf_orgao = clean_text(_valor(linha, mapa, "uf_orgao"))[:2].upper()
        # O CPF de pessoa física não é armazenado: o cruzamento com sócios é
        # feito pelo nome completo e sempre pede conferência de identidade.
        documento_publico = documento if tipo == "J" and len(documento) == 14 else None
        registro = SancaoPublica(
            fonte=fonte,
            tipo_pessoa=tipo,
            documento=documento_publico,
            nome=nome,
            nome_chave=normalize_key(nome)[:255],
            categoria=categoria,
            orgao=orgao,
            inicio=inicio,
            fim=fim,
            processo=processo,
            fundamentacao=fundamentacao,
            uf_orgao=uf_orgao,
        ).como_dict()
        chave = (
            registro["fonte"],
            registro["tipo_pessoa"],
            registro["documento"],
            registro["nome_chave"],
            registro["categoria"],
            registro["orgao"],
            registro["inicio"],
            registro["fim"],
            registro["processo"],
        )
        if chave in vistos:
            continue
        vistos.add(chave)
        registros.append(registro)
    return registros


def parse_arquivo(caminho: str, fonte: str) -> list[dict[str, Any]]:
    from pathlib import Path

    try:
        conteudo = Path(caminho).read_bytes()
    except OSError as exc:
        raise SancoesError(f"Não foi possível ler {caminho}: {exc}") from exc
    _, texto = extrair_texto(conteudo)
    return parse_texto(texto, fonte)


def resumo_registros(registros: Iterable[dict[str, Any]]) -> dict[str, Any]:
    total = fisicas = juridicas = com_cnpj = 0
    for registro in registros:
        total += 1
        if str(registro.get("tipo_pessoa") or "").upper() == "F":
            fisicas += 1
        else:
            juridicas += 1
        if str(registro.get("documento") or ""):
            com_cnpj += 1
    return {
        "total": total,
        "pessoas_fisicas": fisicas,
        "pessoas_juridicas": juridicas,
        "com_cnpj": com_cnpj,
    }


def importar_dataset(
    repo: Any,
    dataset: str,
    *,
    data: str | None = None,
    arquivo: str | None = None,
    timeout: int = 180,
    dry_run: bool = False,
    session: requests.Session | None = None,
    progresso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Baixa (ou lê) um dataset e substitui os registros daquela fonte."""
    chave = _nome_dataset(dataset)
    fonte = ROTULOS[chave]
    aviso = progresso or (lambda _mensagem: None)
    if arquivo:
        aviso(f"Lendo arquivo local do {fonte}…")
        registros = parse_arquivo(arquivo, fonte)
        referencia = str(data or "")
    else:
        aviso(f"Baixando {fonte} do Portal da Transparência…")
        referencia, conteudo = baixar_sancoes(
            chave, data=data, timeout=timeout, session=session
        )
        _, texto = extrair_texto(conteudo)
        aviso(f"Interpretando {fonte}…")
        registros = parse_texto(texto, fonte)
    resumo = resumo_registros(registros)
    resumo.update({"dataset": chave, "fonte": fonte, "referencia": referencia})
    if dry_run:
        resumo["gravados"] = {
            "pessoas": 0,
            "fornecedores": 0,
        }
        resumo["dry_run"] = True
        return resumo
    if not hasattr(repo, "substituir_sancoes"):
        raise SancoesError("O repositório não permite gravar sanções.")
    aviso(f"Gravando {fonte} ({resumo['total']} registros)…")
    resumo["gravados"] = repo.substituir_sancoes(fonte, registros)
    return resumo


def importar_sancoes(
    repo: Any,
    datasets: Sequence[str] = DATASETS,
    *,
    data: str | None = None,
    arquivo: str | None = None,
    timeout: int = 180,
    dry_run: bool = False,
    session: requests.Session | None = None,
    progresso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Importa CEIS e/ou CNEP e devolve um resumo consolidado."""
    escolhidos = [_nome_dataset(item) for item in datasets]
    if arquivo and len(escolhidos) != 1:
        raise SancoesError(
            "Com --arquivo, informe exatamente um dataset (ceis ou cnep)."
        )
    aviso = progresso or (lambda _mensagem: None)
    resultados = []
    for chave in escolhidos:
        resultados.append(
            importar_dataset(
                repo,
                chave,
                data=data,
                arquivo=arquivo,
                timeout=timeout,
                dry_run=dry_run,
                session=session,
                progresso=aviso,
            )
        )
    return {
        "dry_run": bool(dry_run),
        "datasets": resultados,
        "total": sum(int(item.get("total") or 0) for item in resultados),
        "pessoas_fisicas": sum(
            int(item.get("pessoas_fisicas") or 0) for item in resultados
        ),
        "pessoas_juridicas": sum(
            int(item.get("pessoas_juridicas") or 0) for item in resultados
        ),
        "com_cnpj": sum(int(item.get("com_cnpj") or 0) for item in resultados),
        "gravados": {
            "pessoas": sum(
                int((item.get("gravados") or {}).get("pessoas") or 0)
                for item in resultados
            ),
            "fornecedores": sum(
                int((item.get("gravados") or {}).get("fornecedores") or 0)
                for item in resultados
            ),
        },
    }
