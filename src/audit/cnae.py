"""Compatibilidade entre a atividade principal (CNAE) e a categoria da despesa.

O enriquecimento por CNPJ grava o CNAE principal informado pela Receita
(BrasilAPI). Uma empresa pode prestar o serviço por uma atividade secundária,
então um CNAE principal diferente do esperado **não prova** irregularidade:
apenas indica que o objeto social cadastrado não cobre, à primeira vista, a
despesa declarada.

Somente categorias com atividade econômica razoavelmente delimitada entram na
regra. As divisões 74 (outras atividades profissionais, científicas e técnicas)
e 82 (serviços administrativos e complementares) são tratadas como neutras,
porque aparecem em fornecedores dos mais variados ramos e, sozinhas, não
sustentam um alerta.
"""
from __future__ import annotations

from typing import Any

# Prefixos de CNAE considerados neutros: presentes em prestadores de serviços
# genéricos de praticamente qualquer categoria.
CNAE_NEUTROS: tuple[str, ...] = ("74", "82")

# Prefixos aceitos por categoria (2 dígitos = divisão; 4 = classe).
# A comparação é feita por ``startswith`` sobre os dígitos do CNAE.
CNAE_POR_CATEGORIA: dict[str, tuple[str, ...]] = {
    # 5111 transporte aéreo de passageiros; 7911/7912 agências e operadores.
    "Passagens Aéreas": ("5111", "7911", "7912"),
    # 49 transporte terrestre; 50 aquaviário; 79 agências de viagem.
    "Passagens Terrestres, Marítimas e Fluviais": ("49", "50", "79"),
    # 4732 varejo de combustíveis; 4681 atacado de combustíveis.
    "Combustíveis e Lubrificantes": ("4732", "4681"),
    # 7711 locação de automóveis; 7719 locação de outros meios de transporte.
    "Locação de Veículos e Aeronaves": ("7711", "7719"),
    # 49 transporte de passageiros; 52 estacionamento e apoio ao transporte.
    "Táxi, Pedágio e Estacionamento": ("49", "52"),
    # 56 alimentação.
    "Alimentação": ("56",),
    # 55 alojamento.
    "Hospedagem": ("55",),
    # Rubrica agregada do Senado: transporte, hospedagem, alimentação e agências.
    "Locomoção, Hospedagem e Alimentação": ("49", "50", "51", "55", "56", "79"),
    # 68 atividades imobiliárias.
    "Aluguel de Escritório": ("68",),
    # 35/36/37 utilidades; 43 obras e manutenção; 81 serviços para edifícios.
    "Manutenção de Escritório": ("35", "36", "37", "43", "81"),
    # 46 atacado; 47 varejo; 53 correios e entregas.
    "Material de Escritório e Serviços Postais": ("46", "47", "53"),
    # 18 impressão; 58 edição; 73 publicidade; 74 design.
    "Divulgação": ("18", "58", "73", "74"),
    # 69 jurídica/contábil; 70 consultoria; 73 pesquisa de mercado; 74/82 serviços.
    "Consultoria e Assessoria": ("69", "70", "73", "74", "82"),
    # 61 telecomunicações; 63 tratamento de dados e portais.
    "Telefonia e Internet": ("61", "63"),
    # 80 segurança e vigilância.
    "Segurança": ("80",),
    # 79 agências; 82 organização de eventos; 85 educação; 90 cultura.
    "Cursos e Eventos": ("79", "82", "85", "90"),
}


def normalizar(cnae: Any) -> str:
    """Devolve somente os dígitos do CNAE (a BrasilAPI usa 7 dígitos)."""
    return "".join(ch for ch in str(cnae or "") if ch.isdigit())


def divisao(cnae: Any) -> str:
    """Divisão do CNAE (2 primeiros dígitos), ou vazio se inválido."""
    digitos = normalizar(cnae)
    return digitos[:2] if len(digitos) >= 4 else ""


def categorias_com_regra() -> tuple[str, ...]:
    return tuple(CNAE_POR_CATEGORIA)


def incompativel(categoria: str | None, cnae: Any) -> bool:
    """Indica se o CNAE principal destoa da categoria declarada.

    Devolve ``False`` quando não há regra para a categoria, quando o CNAE é
    inválido/ausente ou quando ele é de uma divisão neutra.
    """
    prefixos = CNAE_POR_CATEGORIA.get(str(categoria or "").strip())
    if not prefixos:
        return False
    digitos = normalizar(cnae)
    if len(digitos) < 4:
        return False
    if any(digitos.startswith(prefixo) for prefixo in CNAE_NEUTROS):
        return False
    return not any(digitos.startswith(prefixo) for prefixo in prefixos)


def descricao_esperada(categoria: str | None) -> str:
    """Lista curta dos prefixos de CNAE aceitos para a categoria."""
    prefixos = CNAE_POR_CATEGORIA.get(str(categoria or "").strip())
    if not prefixos:
        return ""
    return ", ".join(f"{p}xx" if len(p) == 2 else p for p in prefixos)
