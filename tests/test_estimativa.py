"""Testes da ferramenta de estimativa de espaço em disco (sem internet)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _carregar():
    caminho = RAIZ / "tools" / "estimar_documentos.py"
    spec = importlib.util.spec_from_file_location("estimar_documentos", caminho)
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


estimar = _carregar()


def test_classificar_url_separa_pdf_portal_e_outros():
    assert estimar.classificar_url("https://x/8036500.pdf") == "pdf"
    assert (
        estimar.classificar_url("https://x/nota-fiscal-eletronica?ideDocumentoFiscal=1")
        == "nfe"
    )
    assert estimar.classificar_url("https://x/download/ceaps/documento/123") == "outro"


def test_categoria_por_tipo_reconhece_pdf_html_e_imagem():
    assert estimar._categoria_por_tipo("application/pdf") == "pdf"
    assert estimar._categoria_por_tipo("text/html") == "html"
    assert estimar._categoria_por_tipo("image/png") == "imagem"
    assert estimar._categoria_por_tipo("application/octet-stream") == "outro"


def test_bootstrap_media_respeita_ordem_dos_limites():
    valores = [100_000, 200_000, 300_000, 5_000_000, 250_000]
    minimo, maximo = estimar._bootstrap_media(valores, reamostras=500, seed=3)
    assert 0 < minimo <= maximo
    assert minimo >= min(valores) / 2


def test_estimativa_extrapola_pela_taxa_de_pdfs():
    fonte = estimar.Fonte(fonte="camara", notas=100, com_link=80, links_unicos=50)
    fonte.por_grupo["pdf"] = [f"u{i}.pdf" for i in range(50)]
    fonte.medicoes = [
        estimar.Medicao(url=f"u{i}.pdf", grupo="pdf", categoria="pdf", tamanho=400_000)
        for i in range(4)
    ]
    fonte.medicoes.append(
        estimar.Medicao(url="u9.pdf", grupo="pdf", categoria="portal_nfe", status=200)
    )
    estimativas = estimar._estimar(fonte)
    assert len(estimativas) == 1
    grupo = estimativas[0]
    assert grupo.pdfs == 4
    assert grupo.portais == 1
    assert grupo.taxa_pdf == 4 / 5
    assert grupo.total == 50 * (4 / 5) * 400_000


def test_estimativa_nao_conta_portal_como_documento():
    fonte = estimar.Fonte(fonte="camara", notas=10, com_link=10, links_unicos=9)
    fonte.por_grupo["nfe"] = [f"u{i}" for i in range(9)]
    fonte.medicoes = [
        estimar.Medicao(url=f"u{i}", grupo="nfe", categoria="portal_nfe", status=200)
        for i in range(3)
    ]
    grupo = estimar._estimar(fonte)[0]
    assert grupo.pdfs == 0
    assert grupo.total == 0
    assert grupo.portais == 3
