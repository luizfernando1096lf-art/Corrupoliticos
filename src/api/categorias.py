"""Normalização das descrições de despesa da Câmara e do Senado.

A Câmara publica ~19 tipos detalhados; o Senado publica apenas 8 tipos
agregados (a CEAPS reúne locomoção, hospedagem, alimentação e combustíveis
em uma única rubrica). O mapeamento abaixo preserva essa diferença para
não superestimar categorias como "Combustíveis" ao comparar as duas casas.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.utils.text import normalize_key

OUTROS = "Outros"


@dataclass(frozen=True)
class CategoriaInfo:
    nome: str
    cor: str
    descricao: str


CATEGORIAS: tuple[CategoriaInfo, ...] = (
    CategoriaInfo("Passagens Aéreas", "#3B82F6", "Bilhetes aéreos e reembolsos de passagens"),
    CategoriaInfo("Passagens Terrestres, Marítimas e Fluviais", "#60A5FA", "Transporte intermunicipal e interestadual"),
    CategoriaInfo("Combustíveis e Lubrificantes", "#F59E0B", "Abastecimento de veículos"),
    CategoriaInfo("Locação de Veículos e Aeronaves", "#F97316", "Fretamento e locação de veículos/aeronaves"),
    CategoriaInfo("Táxi, Pedágio e Estacionamento", "#FB923C", "Deslocamentos urbanos"),
    CategoriaInfo("Alimentação", "#EF4444", "Refeições do parlamentar"),
    CategoriaInfo("Hospedagem", "#EC4899", "Hotéis e pernoites"),
    CategoriaInfo("Locomoção, Hospedagem e Alimentação", "#E879F9", "Rubrica agregada da CEAPS do Senado"),
    CategoriaInfo("Aluguel de Escritório", "#8B5CF6", "Aluguel de imóveis para escritório político"),
    CategoriaInfo("Manutenção de Escritório", "#A78BFA", "Condomínio, energia, água e reparos"),
    CategoriaInfo("Material de Escritório e Serviços Postais", "#14B8A6", "Material de consumo, postagem e publicações"),
    CategoriaInfo("Divulgação", "#00C48C", "Publicidade e divulgação do mandato"),
    CategoriaInfo("Consultoria e Assessoria", "#22D3EE", "Pesquisas, consultorias e trabalhos técnicos"),
    CategoriaInfo("Telefonia e Internet", "#0EA5E9", "Telefonia, internet e comunicação"),
    CategoriaInfo("Segurança", "#64748B", "Segurança privada"),
    CategoriaInfo("Auxílio-Moradia", "#EAB308", "Complementação de auxílio-moradia"),
    CategoriaInfo("Cursos e Eventos", "#84CC16", "Cursos, palestras e eventos"),
    CategoriaInfo(OUTROS, "#94A3B8", "Despesas não classificadas"),
)


def _info_map() -> dict[str, CategoriaInfo]:
    return {info.nome: info for info in CATEGORIAS}


INFO_POR_NOME = _info_map()
CORES = {nome: info.cor for nome, info in INFO_POR_NOME.items()}


# Regras ordenadas: a primeira que casar vence.
_REGRAS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("LOCOMOCAO HOSPEDAGEM",), "Locomoção, Hospedagem e Alimentação"),
    (("PASSAGENS TERRESTRES", "PASSAGENS MARITIMAS", "PASSAGENS FLUVIAIS"), "Passagens Terrestres, Marítimas e Fluviais"),
    (("PASSAGEM AEREA", "PASSAGENS AEREAS"), "Passagens Aéreas"),
    (("AERONAVE", "VEICULOS AUTOMOTORES"), "Locação de Veículos e Aeronaves"),
    (("COMBUSTIVEIS", "LUBRIFICANTES"), "Combustíveis e Lubrificantes"),
    (("TAXI", "PEDAGIO", "ESTACIONAMENTO"), "Táxi, Pedágio e Estacionamento"),
    (("ALIMENTACAO",), "Alimentação"),
    (("HOSPEDAGEM",), "Hospedagem"),
    (("ALUGUEL DE IMOVEIS", "LOCACAO OU AQUISICAO DE IMOVEIS", "ALUGUEL DE IMOVEL"), "Aluguel de Escritório"),
    (("MANUTENCAO DE ESCRITORIO",), "Manutenção de Escritório"),
    (
        (
            "MATERIAL DE CONSUMO",
            "MATERIAL DE ESCRITORIO",
            "SERVICOS POSTAIS",
            "DESPESAS POSTAIS",
            "ASSINATURA DE PUBLICACOES",
            "LOCACAO DE MOVEIS",
        ),
        "Material de Escritório e Serviços Postais",
    ),
    (("DIVULGACAO", "PUBLICIDADE"), "Divulgação"),
    (("CONSULTORIA", "ASSESSORIA", "PESQUISA E TRABALHOS TECNICOS"), "Consultoria e Assessoria"),
    (("TELEFONIA", "INTERNET", "TELECOMUNICACOES"), "Telefonia e Internet"),
    (("SEGURANCA",), "Segurança"),
    (("AUXILIO MORADIA", "AUXILIO-MORADIA"), "Auxílio-Moradia"),
    (("CURSO", "PALESTRA", "EVENTO SIMILAR"), "Cursos e Eventos"),
)


def normalizar_categoria(descricao: str | None) -> str:
    """Converte a descrição original em uma categoria normalizada."""
    chave = normalize_key(descricao)
    if not chave:
        return OUTROS
    for termos, categoria in _REGRAS:
        if any(termo in chave for termo in termos):
            return categoria
    return OUTROS


def cor_categoria(nome: str | None) -> str:
    return CORES.get(nome or "", CORES[OUTROS])


def descricao_categoria(nome: str | None) -> str:
    info = INFO_POR_NOME.get(nome or "")
    return info.descricao if info else ""
