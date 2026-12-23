"""Regras puras da auditoria: metadados, pontuação, filtros e narrativa.

Este módulo não acessa banco de dados nem rede. Ele concentra o conhecimento
sobre as regras para que o motor SQL (:mod:`src.audit.engine`), o motor em
memória (:mod:`src.audit.local`) e a interface compartilhem exatamente os
mesmos pesos, limiares e textos.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from src.utils.formatting import brl, cnpj_cpf, format_int

SEVERIDADES = ("alta", "media", "baixa")
ROTULO_SEVERIDADE = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}
COR_SEVERIDADE = {"alta": "#FF6B6B", "media": "#F5B546", "baixa": "#4C8DFF"}
# Confiança da identificação quando a regra não confirma a identidade.
# ``nome`` significa que só o nome completo foi comparado (sem CPF).
ROTULO_CONFIANCA = {"nome": "Só o nome foi comparado"}
FUNDO_INDICIO = {"alta": "#2A171A", "media": "#2A2517", "baixa": "#16212E"}
PESO_SEVERIDADE = {"alta": 20, "media": 10, "baixa": 4}
ORDEM_SEVERIDADE = {"alta": 0, "media": 1, "baixa": 2}

LIMITE_INDICIOS = 800

# Limiares usados pelas regras (expostos também na metodologia e nos testes).
MIN_AMOSTRA_OUTLIER = 30
DESVIOS_OUTLIER = 4.0
VALOR_MINIMO_OUTLIER = 100.0
CONCENTRACAO_MIN_NOTAS = 8
CONCENTRACAO_MIN_VALOR = 20_000.0
CONCENTRACAO_MIN_PARTICIPACAO = 0.40
RECORRENCIA_MIN_MESES = 6
DOCUMENTACAO_VALOR_MINIMO = 1_000.0
SEM_CNPJ_VALOR_MINIMO = 2_000.0
FORNECEDOR_COMPARTILHADO_MIN_PARLAMENTARES = 5
FORNECEDOR_COMPARTILHADO_MIN_NOTAS = 10

# Limiares das regras de cruzamento (aba "Cruzamentos").
DIVERGENCIA_VALOR_MINIMO = 0.01
DUPLICIDADE_SEMELHANTE_TOLERANCIA = 0.05
DUPLICIDADE_SEMELHANTE_VALOR_MINIMO = 200.0
FRACIONAMENTO_MIN_NOTAS = 3
FRACIONAMENTO_VALOR_MINIMO = 1_000.0
FRACIONAMENTO_SEVERIDADE_ALTA_VALOR = 5_000.0
DESLOCAMENTO_MIN_UFS = 2
DESLOCAMENTO_MIN_NOTAS = 2
DESLOCAMENTO_VALOR_MINIMO = 1_000.0
RECEM_ABERTO_DIAS = 180
RECEM_ABERTO_DIAS_CRITICO = 90
RECEM_ABERTO_VALOR_MINIMO = 1_000.0
RECEM_ABERTO_VALOR_CRITICO = 5_000.0

# Limiares da regra de glosa (valor de face x valor restituído).
GLOSA_VALOR_MINIMO = 500.0
GLOSA_PERCENTUAL_MINIMO = 0.25
GLOSA_SEVERIDADE_ALTA_PERCENTUAL = 0.50
GLOSA_SEVERIDADE_ALTA_VALOR = 5_000.0
GLOSA_TOTAL_VALOR_MINIMO = 200.0

# Concentração por grupo econômico (mesma raiz de CNPJ).
GRUPO_MIN_CNPJS = 2
GRUPO_MIN_NOTAS = 8
GRUPO_MIN_VALOR = 20_000.0
GRUPO_MIN_PARTICIPACAO = 0.40

# Documento reapresentado em outra data (mesmo documento, CNPJ e valor).
REAPRESENTADO_VALOR_MINIMO = 300.0

# CNAE principal incompatível com a categoria.
CNAE_VALOR_MINIMO = 1_000.0
CNAE_VALOR_ALTO = 5_000.0

# Nota em UF diferente do trecho do voo no mesmo dia.
VOO_VALOR_MINIMO = 500.0
VOO_VALOR_ALTO = 5_000.0

# Glosa recorrente no mesmo fornecedor, comparada à categoria.
GLOSA_RECORRENTE_MIN_NOTAS = 3
GLOSA_RECORRENTE_MIN_GLOSADAS = 2
GLOSA_RECORRENTE_TAXA_MINIMA = 0.25
GLOSA_RECORRENTE_DIFERENCA = 0.10
GLOSA_RECORRENTE_VALOR_MINIMO = 1_000.0
GLOSA_RECORRENTE_SEVERIDADE_ALTA_TAXA = 0.50
GLOSA_RECORRENTE_SEVERIDADE_ALTA_VALOR = 5_000.0

# Salto de gasto em relação ao padrão do próprio parlamentar/categoria.
SALTO_MESES_MINIMOS = 2
SALTO_FATOR = 2.0
SALTO_VALOR_MINIMO = 5_000.0
SALTO_SEVERIDADE_ALTA_FATOR = 3.0
SALTO_SEVERIDADE_ALTA_VALOR = 20_000.0

# Rede de vínculos (sócios, endereço, telefone, e-mail).
VINCULO_MIN_FORNECEDORES = 2
VINCULO_MIN_PARLAMENTARES = 2
CAPITAL_BAIXO_LIMITE = 10_000.0
CAPITAL_BAIXO_VOLUME_MINIMO = 100_000.0

# Passageiro recorrente fora do nome do parlamentar.
PASSAGEIRO_MIN_NOTAS = 5
PASSAGEIRO_VALOR_MINIMO = 5_000.0
PASSAGEIRO_ALTO_NOTAS = 10
PASSAGEIRO_ALTO_VALOR = 20_000.0

# Situação cadastral do fornecedor (snapshot do cadastro público).
SITUACOES_IRREGULARES = ("BAIXADA", "INAPTA", "SUSPENSA", "NULA")
SITUACAO_VALOR_MINIMO = 0.0

# Sobrepreço: fator sobre a mediana da categoria/UF.
SOBREPRECO_FATOR_MEDIO = 3.0
SOBREPRECO_FATOR_ALTO = 5.0
SOBREPRECO_AMOSTRA_MINIMA = 10
SOBREPRECO_VALOR_MINIMO = 1_000.0

# Aeroportos citados nos trechos publicados pelas duas casas. A UF do
# aeroporto é uma aproximação: o bilhete não informa onde o serviço foi
# prestado nem o deslocamento terrestre realizado no mesmo dia.
AEROPORTOS_UF: dict[str, str] = {
    "BSB": "DF",
    "GRU": "SP",
    "CGH": "SP",
    "VCP": "SP",
    "RAO": "SP",
    "SJP": "SP",
    "BAU": "SP",
    "ARU": "SP",
    "PPB": "SP",
    "TBT": "SP",
    "GIG": "RJ",
    "SDU": "RJ",
    "CNF": "MG",
    "UDI": "MG",
    "MOC": "MG",
    "IPN": "MG",
    "GVR": "MG",
    "IZA": "MG",
    "POA": "RS",
    "LVB": "RS",
    "PET": "RS",
    "BGX": "RS",
    "CXJ": "RS",
    "PFB": "RS",
    "SSA": "BA",
    "REC": "PE",
    "PNZ": "PE",
    "CAU": "PE",
    "FEN": "PE",
    "FOR": "CE",
    "JDO": "CE",
    "JJD": "CE",
    "CWB": "PR",
    "IGU": "PR",
    "LDB": "PR",
    "MGF": "PR",
    "FLN": "SC",
    "NVT": "SC",
    "JOI": "SC",
    "XAP": "SC",
    "CCI": "SC",
    "BEL": "PA",
    "MAB": "PA",
    "STM": "PA",
    "MAO": "AM",
    "TEF": "AM",
    "MNX": "AM",
    "GYN": "GO",
    "CGB": "MT",
    "OPS": "MT",
    "ROO": "MT",
    "CGR": "MS",
    "DOU": "MS",
    "BYO": "MS",
    "VIX": "ES",
    "NAT": "RN",
    "JPA": "PB",
    "CPV": "PB",
    "MCZ": "AL",
    "AJU": "SE",
    "THE": "PI",
    "PHB": "PI",
    "SLZ": "MA",
    "IMP": "MA",
    "PVH": "RO",
    "RBR": "AC",
    "MCP": "AP",
    "PMW": "TO",
    "BVB": "RR",
}


def ufs_do_trecho(trecho: Any) -> set[str]:
    """UFs dos aeroportos citados em um trecho (ex.: ``BSB/GRU/BSB``).

    Códigos desconhecidos são ignorados. Quando nenhum aeroporto é
    reconhecido, a regra de voo não deve opinar sobre aquele trecho.
    """
    codigos = re.findall(r"[A-Z]{3}", str(trecho or "").upper())
    return {AEROPORTOS_UF[codigo] for codigo in codigos if codigo in AEROPORTOS_UF}

BASE_LEGAL_GENERICA = (
    "Conferir a norma vigente da Câmara (CEAP) ou do Senado (CEAPS), as regras "
    "de comprovação documental e a compatibilidade com a atividade parlamentar. "
    "Este é um indício automatizado, não uma conclusão jurídica."
)

# Partículas que não distinguem nomes ("José da Silva" = "José Silva").
PARTICULAS_NOME = frozenset(
    {"de", "da", "do", "das", "dos", "e", "di", "du", "del", "la", "le", "van", "von"}
)

# Números de documento que, na prática, significam "sem número". Não podem ser
# usados para identificar a mesma nota: dezenas de recibos de Uber, por exemplo,
# saem como "S/N" e casariam entre si por coincidência de data e valor.
DOCUMENTOS_PLACEHOLDER = frozenset(
    {
        "0",
        "S N",
        "SN",
        "SEM NUMERO",
        "SEM N",
        "N D",
        "ND",
        "NAO INFORMADO",
        "NAO SE APLICA",
    }
)


def documento_util(valor: Any) -> bool:
    """Diz se o número do documento identifica a nota de forma útil."""
    from src.utils.text import normalize_key

    texto = normalize_key(str(valor or ""))
    return len(texto) >= 3 and texto not in DOCUMENTOS_PLACEHOLDER

# Títulos e sufixos que não identificam a pessoa ("Dr. Victor" = "Victor").
TITULOS_NOME = frozenset(
    {
        "dr",
        "dra",
        "sr",
        "sra",
        "deputado",
        "deputada",
        "senador",
        "senadora",
        "ministro",
        "ministra",
        "professor",
        "professora",
        "pastor",
        "pastora",
        "delegado",
        "delegada",
        "coronel",
        "capitao",
        "tenente",
        "sargento",
        "junior",
        "jr",
        "filho",
        "neto",
        "sobrinho",
    }
)


def tokens_nome(nome: Any) -> tuple[str, ...]:
    """Nome normalizado em tokens, sem partículas e em maiúsculas."""
    from src.utils.text import normalize_key

    return tuple(
        token
        for token in normalize_key(str(nome or "")).split()
        if token.lower() not in PARTICULAS_NOME
    )


def tokens_parecidos(primeiro: Sequence[str], segundo: Sequence[str]) -> bool:
    """Compara dois nomes já tokenizados.

    Só considera parecido quando o nome completo é igual (sem partículas) ou
    quando o nome menor aparece **inteiro** e em sequência no maior, com pelo
    menos dois tokens. Comparar apenas sobrenomes ou primeiros nomes gera
    homônimos em série ("Paulo Azi" casaria com qualquer Paulo).
    """
    a, b = tuple(primeiro), tuple(segundo)
    if not a or not b:
        return False
    if a == b:
        return True
    menor, maior = (a, b) if len(a) <= len(b) else (b, a)
    if len(menor) < 2:
        return False
    n = len(menor)
    return any(tuple(maior[i : i + n]) == menor for i in range(len(maior) - n + 1))


def nomes_parecidos(primeiro: Any, segundo: Any) -> bool:
    """Compara dois nomes completos (ver :func:`tokens_parecidos`)."""
    return tokens_parecidos(tokens_nome(primeiro), tokens_nome(segundo))


def _tokens_nome_sem_titulo(nome: Any) -> tuple[str, ...]:
    """Tokens do nome sem partículas e sem títulos como ``Dr.`` ou ``Junior``."""
    return tuple(
        token for token in tokens_nome(nome) if token.lower() not in TITULOS_NOME
    )


def _tokens_passageiro_semelhantes(
    primeiro: Sequence[str], segundo: Sequence[str]
) -> bool:
    """Comparação tolerante de dois nomes já tokenizados.

    Um nome pode aparecer inteiro dentro do outro. Tokens com três letras ou
    mais também são aceitos com pequena diferença de grafia; com menos de três
    letras a comparação aproximada produziria falsos positivos.
    """
    from difflib import SequenceMatcher

    if not primeiro or not segundo:
        return True
    if set(primeiro) <= set(segundo) or set(segundo) <= set(primeiro):
        return True
    for token in primeiro:
        if len(token) < 3:
            continue
        for outro in segundo:
            if len(outro) >= 3 and SequenceMatcher(None, token, outro).ratio() >= 0.85:
                return True
    return False


def tokens_passageiro_compativeis(parlamentar: Any, passageiro: Any) -> bool:
    """Diz se o passageiro pode ser o próprio parlamentar.

    O bilhete publica o nome completo ou abreviado, enquanto o cadastro usa
    nome de urna. Por isso a comparação é tolerante a nomes do meio, títulos
    (``Dr.``, ``Junior``) e pequenas grafias. Quando não há dado suficiente,
    devolve ``True`` para não gerar alerta sem base.
    """
    primeiro = _tokens_nome_sem_titulo(parlamentar)
    segundo = _tokens_nome_sem_titulo(passageiro)
    if not primeiro or not segundo:
        return True
    # O bilhete às vezes traz o nome civil abreviado com as iniciais dos nomes
    # do meio, como "LUIZ E DE Q C DA F ALBUQUERQUE". Sem o nome civil no
    # cadastro não há como reconstruí-lo; com duas ou mais iniciais soltas a
    # comparação devolve True para não acusar o próprio parlamentar. Quando o
    # nome civil está disponível, use :func:`passageiro_do_parlamentar`, que
    # confere as iniciais contra o nome completo.
    if sum(1 for token in segundo if len(token) == 1) >= 2:
        return True
    return _tokens_passageiro_semelhantes(primeiro, segundo)


def _alinhar_iniciais(
    referencia: Sequence[str], abreviado: Sequence[str]
) -> bool:
    """Confere se o nome abreviado acompanha o nome civil na mesma ordem.

    Cada token de uma letra casa com a inicial do próximo token do nome civil;
    os demais casam por igualdade ou grafia parecida. Nomes do meio podem ser
    omitidos, como em ``LUIZ E DE Q C DA F ALBUQUERQUE`` para
    ``LUIZ EDUARDO DE QUEIROZ CAMPOS DA FONTE ALBUQUERQUE``.
    """
    from difflib import SequenceMatcher

    if not referencia or not abreviado:
        return False
    posicao = 0
    for token in abreviado:
        encontrado = False
        while posicao < len(referencia):
            alvo = referencia[posicao]
            posicao += 1
            if len(token) == 1:
                if alvo.startswith(token):
                    encontrado = True
                    break
            elif token == alvo or (
                len(token) >= 3
                and len(alvo) >= 3
                and SequenceMatcher(None, token, alvo).ratio() >= 0.85
            ):
                encontrado = True
                break
        if not encontrado:
            return False
    return True


def nome_civil_compativeis(nome_civil: Any, passageiro: Any) -> bool:
    """Compara o nome civil completo do parlamentar com o nome do bilhete."""
    referencia = _tokens_nome_sem_titulo(nome_civil)
    candidato = _tokens_nome_sem_titulo(passageiro)
    if not referencia or not candidato:
        return True
    if any(len(token) == 1 for token in candidato):
        if _alinhar_iniciais(referencia, candidato):
            return True
    return _tokens_passageiro_semelhantes(referencia, candidato)


def passageiro_do_parlamentar(
    parlamentar: Any,
    passageiro: Any,
    nome_civil: Any = None,
) -> bool:
    """Diz se o passageiro pode ser o próprio parlamentar.

    Usa o nome civil quando disponível (a Câmara e o Senado publicam o nome
    completo) e, na falta dele, o nome de urna com a heurística de abreviação.
    O nome de urna também é conferido quando há nome civil, porque o bilhete
    pode trazer o nome pelo qual o parlamentar é conhecido.
    """
    if nome_civil and str(nome_civil).strip():
        if nome_civil_compativeis(nome_civil, passageiro):
            return True
        return _tokens_passageiro_semelhantes(
            _tokens_nome_sem_titulo(parlamentar),
            _tokens_nome_sem_titulo(passageiro),
        )
    return tokens_passageiro_compativeis(parlamentar, passageiro)


@dataclass(frozen=True)
class RegraInfo:
    id: str
    titulo: str
    descricao: str
    severidade: str
    como_calcula: str
    base_legal: str = BASE_LEGAL_GENERICA


REGRAS: dict[str, RegraInfo] = {
    "documento_duplicado": RegraInfo(
        id="documento_duplicado",
        titulo="Documento fiscal repetido",
        descricao=(
            "O mesmo documento fiscal (número, fornecedor, data e valor) aparece "
            "mais de uma vez. Pode indicar reembolso duplicado ou nota reapresentada."
        ),
        severidade="alta",
        como_calcula=(
            "Agrupa por documento + CNPJ + data + valor; sinaliza grupos com mais "
            "de uma nota. É grave quando envolve parlamentares diferentes."
        ),
    ),
    "documento_entre_parlamentares": RegraInfo(
        id="documento_entre_parlamentares",
        titulo="Mesmo documento reembolsado a mais de um parlamentar",
        descricao=(
            "O mesmo documento fiscal (número, fornecedor, data e valor) aparece "
            "em notas de parlamentares diferentes. Pode indicar reembolso da mesma "
            "despesa em mais de um gabinete ou reapresentação indevida da nota."
        ),
        severidade="alta",
        como_calcula=(
            "Agrupa por documento + CNPJ + data + valor e exige mais de um "
            "parlamentar. Gera um indício para cada parlamentar envolvido, para "
            "que o cruzamento apareça no perfil de todos — não apenas no primeiro."
        ),
        base_legal=(
            "Conferir a via original do documento, a titularidade da despesa e a "
            "data de cada reembolso. O mesmo número de nota em dois gabinetes é "
            "indício de duplicidade, não conclusão de irregularidade."
        ),
    ),
    "duplicidade_mesmo_dia": RegraInfo(
        id="duplicidade_mesmo_dia",
        titulo="Duas notas iguais no mesmo dia",
        descricao=(
            "Mesmo parlamentar, fornecedor, data e valor, mas com números de "
            "documento diferentes. Pode indicar fracionamento ou duplicidade."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa por parlamentar + CNPJ + data + valor e exige ao menos dois "
            "números de documento distintos."
        ),
    ),
    "documento_valor_divergente": RegraInfo(
        id="documento_valor_divergente",
        titulo="Mesmo documento com valores diferentes",
        descricao=(
            "O mesmo número de documento, do mesmo fornecedor e na mesma data, "
            "aparece com valores diferentes. Pode indicar nota reapresentada com "
            "valor alterado, erro de digitação ou reembolso em duplicidade."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa por documento + CNPJ + data e compara os valores. Dispara "
            "quando há mais de um valor distinto; é grave quando atinge "
            "parlamentares diferentes."
        ),
        base_legal=(
            "Conferir a via original do documento fiscal e a regra de comprovação "
            "da CEAP/CEAPS. A divergência de valor no mesmo documento é indício "
            "de erro ou duplicidade, não conclusão de irregularidade."
        ),
    ),
    "duplicidade_semelhante": RegraInfo(
        id="duplicidade_semelhante",
        titulo="Notas quase idênticas no mesmo dia",
        descricao=(
            "Mesmo parlamentar e mesmo fornecedor com duas ou mais notas no mesmo "
            "dia e valores muito próximos, mas não exatamente iguais. Pode ser "
            "duplicidade com pequena alteração de centavos ou digitação."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa por parlamentar + CNPJ + data e verifica se a diferença entre "
            f"o maior e o menor valor é de até {DUPLICIDADE_SEMELHANTE_TOLERANCIA:.0%}, "
            f"com valor mínimo de {brl(DUPLICIDADE_SEMELHANTE_VALOR_MINIMO)} e ao "
            "menos dois valores distintos."
        ),
        base_legal=(
            "Conferir se as notas quase idênticas representam serviços distintos "
            "ou reembolso repetido, à luz das regras de comprovação da CEAP/CEAPS. "
            "Indício automatizado, não prova de duplicidade."
        ),
    ),
    "fracionamento_suspeito": RegraInfo(
        id="fracionamento_suspeito",
        titulo="Várias notas no mesmo dia para o mesmo fornecedor",
        descricao=(
            "Três ou mais notas do mesmo parlamentar para o mesmo fornecedor no "
            "mesmo dia, com documentos distintos e soma relevante. Pode indicar "
            "fracionamento de despesa ou apenas vários serviços no mesmo dia."
        ),
        severidade="media",
        como_calcula=(
            f"Agrupa por parlamentar + CNPJ + data e exige ao menos "
            f"{FRACIONAMENTO_MIN_NOTAS} notas com documentos distintos, total de "
            f"{brl(FRACIONAMENTO_VALOR_MINIMO)} ou mais."
        ),
        base_legal=(
            "Verificar se as notas correspondem a serviços efetivamente distintos "
            "e se observam as regras e limites da CEAP/CEAPS. A análise não afirma "
            "fracionamento ilegal; aponta padrão que merece conferência."
        ),
    ),
    "deslocamento_incompativel": RegraInfo(
        id="deslocamento_incompativel",
        titulo="Fornecedores em locais diferentes no mesmo dia",
        descricao=(
            "O mesmo parlamentar tem notas, no mesmo dia, para fornecedores com "
            "sedes cadastradas em UFs diferentes. A base oficial não informa hora "
            "nem local da prestação; a UF da sede é apenas um indício a conferir."
        ),
        severidade="media",
        como_calcula=(
            "Usa a UF do fornecedor enriquecida por CNPJ (BrasilAPI). Agrupa por "
            "parlamentar + data e exige ao menos duas UFs distintas, duas notas e "
            f"{brl(DESLOCAMENTO_VALOR_MINIMO)} de valor mínimo."
        ),
        base_legal=(
            "Conferir a documentação de deslocamento e a compatibilidade entre as "
            "despesas e a agenda parlamentar. A sede do fornecedor não prova onde "
            "o serviço foi prestado; o resultado é apenas um alerta de conferência."
        ),
    ),
    "fornecedor_recem_aberto": RegraInfo(
        id="fornecedor_recem_aberto",
        titulo="Fornecedor aberto há pouco tempo",
        descricao=(
            "Nota relevante para empresa cuja atividade foi iniciada há menos de "
            "seis meses. Empresas novas são legais; o alerta serve para conferir "
            "idoneidade, vínculos e capacidade de prestar o serviço."
        ),
        severidade="media",
        como_calcula=(
            "Cruza a data da nota com a data de abertura do CNPJ (BrasilAPI). "
            f"Dispara com até {RECEM_ABERTO_DIAS} dias de abertura e valor igual "
            f"ou superior a {brl(RECEM_ABERTO_VALOR_MINIMO)}."
        ),
        base_legal=(
            "Verificar a regularidade cadastral, a capacidade operacional e os "
            "vínculos do fornecedor, conforme as regras de contratação e "
            "comprovação da CEAP/CEAPS. Empresa recém-aberta não é irregularidade."
        ),
    ),
    "fornecedor_situacao_irregular": RegraInfo(
        id="fornecedor_situacao_irregular",
        titulo="Fornecedor com situação cadastral irregular",
        descricao=(
            "O CNPJ do fornecedor está baixado, inapto, suspenso ou nulo no "
            "cadastro público. A situação é a do momento da consulta e pode ter "
            "mudado depois das notas; o alerta pede a conferência da data e do "
            "motivo, não conclui irregularidade."
        ),
        severidade="media",
        como_calcula=(
            "Cruza o CNPJ da nota com a situação cadastral enriquecida pela "
            "BrasilAPI. Dispara para BAIXADA, INAPTA, SUSPENSA ou NULA, com um "
            "indício por parlamentar e fornecedor."
        ),
        base_legal=(
            "Conferir a situação do CNPJ na Receita Federal e a data da baixa, "
            "inaptidão ou suspensão em relação às notas. Uma empresa pode ter "
            "sido baixada depois de prestar o serviço regularmente."
        ),
    ),
    "valor_atipico": RegraInfo(
        id="valor_atipico",
        titulo="Valor fora do padrão da categoria",
        descricao=(
            "Nota muito acima do padrão histórico da categoria, comparada com "
            "todas as notas do mesmo recorte."
        ),
        severidade="media",
        como_calcula=(
            f"Valor acima da média da categoria + {DESVIOS_OUTLIER:g} desvios-padrão, "
            f"com amostra mínima de {MIN_AMOSTRA_OUTLIER} notas."
        ),
    ),
    "concentracao_fornecedor": RegraInfo(
        id="concentracao_fornecedor",
        titulo="Concentração em um fornecedor",
        descricao=(
            "Um único fornecedor concentra parcela relevante dos gastos do "
            "parlamentar no período."
        ),
        severidade="media",
        como_calcula=(
            f"Participação de {CONCENTRACAO_MIN_PARTICIPACAO:.0%} ou mais, com ao "
            f"menos {CONCENTRACAO_MIN_NOTAS} notas e "
            f"{brl(CONCENTRACAO_MIN_VALOR)} no fornecedor."
        ),
    ),
    "recorrencia_mensal": RegraInfo(
        id="recorrencia_mensal",
        titulo="Recorrência mensal do mesmo valor",
        descricao=(
            "Mesmo valor exato para o mesmo fornecedor em vários meses distintos, "
            "padrão típico de contratação continuada sem variação."
        ),
        severidade="baixa",
        como_calcula=(
            f"Mesmo parlamentar + CNPJ + valor exato em "
            f"{RECORRENCIA_MIN_MESES} ou mais meses distintos."
        ),
    ),
    "documentacao_ausente": RegraInfo(
        id="documentacao_ausente",
        titulo="Alto valor sem número de documento",
        descricao=(
            "Nota de valor elevado sem o número do documento fiscal, o que "
            "dificulta a conferência na fonte oficial."
        ),
        severidade="media",
        como_calcula=(
            f"Valor igual ou superior a {brl(DOCUMENTACAO_VALOR_MINIMO)} com o "
            "campo de documento vazio."
        ),
    ),
    "fornecedor_nao_identificado": RegraInfo(
        id="fornecedor_nao_identificado",
        titulo="Fornecedor sem CNPJ/CPF",
        descricao=(
            "Nota relevante sem CNPJ/CPF do fornecedor, impedindo o cruzamento "
            "com outros parlamentares e com bases públicas."
        ),
        severidade="baixa",
        como_calcula=(
            f"Valor igual ou superior a {brl(SEM_CNPJ_VALOR_MINIMO)} sem "
            "CNPJ/CPF informado."
        ),
    ),
    "glosa_elevada": RegraInfo(
        id="glosa_elevada",
        titulo="Glosa elevada na nota",
        descricao=(
            "A Câmara glosou parte relevante do valor de face: o valor "
            "efetivamente restituído ficou bem abaixo do valor da nota. Glosa é "
            "o trecho não aceito na conferência; o alerta pede o motivo e o "
            "documento, não conclui irregularidade."
        ),
        severidade="media",
        como_calcula=(
            "Compara valor de face, valor glosado e valor restituído. Dispara "
            f"quando a glosa é de {brl(GLOSA_VALOR_MINIMO)} ou mais e representa "
            f"{GLOSA_PERCENTUAL_MINIMO:.0%} ou mais da nota; nota integralmente "
            f"glosada também entra a partir de {brl(GLOSA_TOTAL_VALOR_MINIMO)}. "
            "O Senado não publica glosa, então a regra só alcança notas da Câmara."
        ),
        base_legal=(
            "Conferir o motivo da glosa registrado pela casa legislativa e a regra "
            "de comprovação da CEAP. Nem toda glosa é irregularidade: pode ser "
            "ajuste de valor, falta de comprovante ou despesa não enquadrada. "
            "Indício automatizado, não prova."
        ),
    ),
    "concentracao_grupo_economico": RegraInfo(
        id="concentracao_grupo_economico",
        titulo="Concentração em grupo econômico",
        descricao=(
            "CNPJs diferentes com a mesma raiz (matriz e filiais, ou empresas do "
            "mesmo grupo) concentram parcela relevante dos gastos do parlamentar. "
            "Separar as notas por CNPJ pode diluir a concentração; o alerta olha "
            "o grupo inteiro."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa pela raiz do CNPJ (8 primeiros dígitos) e exige ao menos "
            f"{GRUPO_MIN_CNPJS} CNPJs distintos, {GRUPO_MIN_NOTAS} notas, "
            f"{brl(GRUPO_MIN_VALOR)} e participação de "
            f"{GRUPO_MIN_PARTICIPACAO:.0%} ou mais dos gastos do parlamentar. "
            "O CNPJ raiz é derivado apenas quando o documento tem 14 dígitos."
        ),
        base_legal=(
            "Conferir se os CNPJs pertencem de fato ao mesmo grupo econômico e se "
            "a concentração observa as regras da CEAP/CEAPS. Grupo econômico é "
            "comum e legal; o dado serve para não fragmentar a análise."
        ),
    ),
    "documento_reapresentado": RegraInfo(
        id="documento_reapresentado",
        titulo="Documento reapresentado em outra data",
        descricao=(
            "O mesmo documento fiscal, do mesmo fornecedor e com o mesmo valor "
            "aparece em datas diferentes. Pode ser nota reapresentada em outro mês "
            "ou exercício, reembolso repetido ou simples erro de data."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa por documento + CNPJ + valor, sem a data, e exige ao menos "
            "duas datas distintas. É grave quando as datas caem em anos "
            "diferentes ou quando mais de um parlamentar usa o mesmo documento."
        ),
        base_legal=(
            "Conferir a via original do documento, a data de emissão e a regra de "
            "comprovação da CEAP/CEAPS. A reapresentação pode ser erro de "
            "lançamento; indício automatizado, não prova de duplicidade."
        ),
    ),
    "cnae_incompativel": RegraInfo(
        id="cnae_incompativel",
        titulo="CNAE do fornecedor incompatível com a categoria",
        descricao=(
            "A atividade principal cadastrada do fornecedor (CNAE) não corresponde "
            "à categoria da despesa. Pode ser erro de classificação, empresa usada "
            "fora do objeto social ou serviço prestado por atividade secundária "
            "não cadastrada."
        ),
        severidade="baixa",
        como_calcula=(
            "Compara o CNAE principal (BrasilAPI) com as atividades esperadas para "
            "a categoria. CNAEs genéricos de serviços (divisões 74 e 82) e "
            "fornecedores sem CNAE não entram. Exige "
            f"{brl(CNAE_VALOR_MINIMO)} em notas; fica média a partir de "
            f"{brl(CNAE_VALOR_ALTO)}."
        ),
        base_legal=(
            "Conferir o objeto social, as atividades secundárias do CNPJ e o "
            "documento fiscal. O CNAE principal é indicativo: a empresa pode "
            "prestar o serviço por atividade secundária registrada."
        ),
    ),
    "deslocamento_voo": RegraInfo(
        id="deslocamento_voo",
        titulo="Nota em UF diferente do trecho do voo",
        descricao=(
            "No dia de um voo registrado, o parlamentar tem nota para fornecedor "
            "com sede em UF que não é a de origem nem a de destino do trecho. A UF "
            "é a da sede do fornecedor, não o local da prestação: pode ser "
            "deslocamento terrestre, serviço remoto ou erro cadastral."
        ),
        severidade="media",
        como_calcula=(
            "Cruza a data de embarque e os aeroportos do trecho com as notas do "
            "mesmo parlamentar na mesma data. Exclui as próprias passagens e a "
            "rubrica agregada de locomoção do Senado. Exige "
            f"{brl(VOO_VALOR_MINIMO)} nas notas divergentes; fica alta com duas "
            f"UFs divergentes ou {brl(VOO_VALOR_ALTO)}."
        ),
        base_legal=(
            "Conferir a agenda, os comprovantes de deslocamento e a nota fiscal. O "
            "trecho do bilhete não prova onde o parlamentar estava nem onde o "
            "serviço foi prestado; o resultado é apenas um alerta de conferência."
        ),
    ),
    "passageiro_recorrente": RegraInfo(
        id="passageiro_recorrente",
        titulo="Passageiro recorrente fora do nome do parlamentar",
        descricao=(
            "O mesmo passageiro, com nome diferente do parlamentar, aparece em "
            "várias passagens pagas pelo gabinete. Pode ser assessor, convidado ou "
            "servidor em deslocamento autorizado; o alerta pede a justificativa e "
            "a autorização, não conclui uso indevido."
        ),
        severidade="media",
        como_calcula=(
            "Compara o nome do passageiro com o nome do parlamentar de forma "
            f"tolerante (nomes do meio, títulos e pequenas grafias). Nomes com "
            "duas ou mais iniciais soltas são tratados como abreviação do nome "
            "civil e ficam fora do alerta, porque o cadastro não guarda esse "
            f"nome. Dispara com {PASSAGEIRO_MIN_NOTAS} ou mais notas e "
            f"{brl(PASSAGEIRO_VALOR_MINIMO)} no conjunto; fica alta quando o mesmo "
            "nome aparece em mais de um parlamentar ou em volume muito elevado. "
            "A identidade não é confirmada: só o nome foi comparado."
        ),
        base_legal=(
            "Conferir a norma de uso de passagens da Câmara/Senado, a autorização "
            "do deslocamento e a vinculação do passageiro ao gabinete. Nome "
            "parecido ou abreviado não confirma a mesma pessoa."
        ),
    ),
    "glosa_recorrente": RegraInfo(
        id="glosa_recorrente",
        titulo="Glosa recorrente no mesmo fornecedor",
        descricao=(
            "O mesmo fornecedor, na mesma categoria, tem várias notas com glosa "
            "acima do padrão da categoria. A recorrência sugere problema "
            "sistemático de comprovação ou de enquadramento, não apenas uma nota "
            "isolada."
        ),
        severidade="media",
        como_calcula=(
            "Compara a taxa de glosa do fornecedor (glosado / valor de face) com a "
            f"taxa da categoria. Exige ao menos {GLOSA_RECORRENTE_MIN_NOTAS} notas, "
            f"{GLOSA_RECORRENTE_MIN_GLOSADAS} com glosa, taxa de "
            f"{GLOSA_RECORRENTE_TAXA_MINIMA:.0%} ou mais, "
            f"{GLOSA_RECORRENTE_DIFERENCA:.0%} acima da categoria e "
            f"{brl(GLOSA_RECORRENTE_VALOR_MINIMO)} glosados. Só alcança a Câmara, "
            "que publica a glosa."
        ),
        base_legal=(
            "Conferir os motivos das glosas registrados pela Câmara, os "
            "comprovantes exigidos e o enquadramento da despesa na CEAP. Glosa "
            "recorrente não é sinônimo de irregularidade."
        ),
    ),
    "salto_de_gasto": RegraInfo(
        id="salto_de_gasto",
        titulo="Salto de gasto em relação ao padrão",
        descricao=(
            "O gasto do parlamentar em uma categoria, em um mês, salta para o "
            "dobro ou mais da média dos meses anteriores. Pode ser sazonalidade, "
            "evento, erro de lançamento ou concentração de despesas no período."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa por parlamentar, categoria e mês; compara o total do mês com "
            f"a média dos {SALTO_MESES_MINIMOS} a 3 meses anteriores. Exige fator "
            f"de {SALTO_FATOR:.0f}x ou mais, pelo menos "
            f"{SALTO_MESES_MINIMOS} meses anteriores com nota e "
            f"{brl(SALTO_VALOR_MINIMO)} no mês. Fica alta com fator de "
            f"{SALTO_SEVERIDADE_ALTA_FATOR:.0f}x ou {brl(SALTO_SEVERIDADE_ALTA_VALOR)}."
        ),
        base_legal=(
            "Conferir a agenda, os comprovantes e a regra de comprovação da "
            "CEAP/CEAPS. Sazonalidade e eventos justificam saltos; o dado serve "
            "para priorizar a conferência. Indício automatizado, não prova."
        ),
    ),
    "socio_parlamentar": RegraInfo(
        id="socio_parlamentar",
        titulo="Sócio do fornecedor com nome de parlamentar",
        descricao=(
            "Um sócio do fornecedor tem nome igual ou muito semelhante ao de um "
            "parlamentar. Pode ser coincidência de nomes (homônimo) ou vínculo "
            "não declarado; exige conferência de CPF e do vínculo."
        ),
        severidade="alta",
        como_calcula=(
            "Compara o quadro de sócios (QSA) do CNPJ com a lista de "
            "parlamentares. Conta como parecido apenas o nome completo igual "
            "(sem partículas) ou o nome menor inteiro, em sequência, no maior, "
            "com ao menos dois tokens. Para o próprio parlamentar da nota, "
            "qualquer nome parecido vale; para os demais compradores do mesmo "
            "fornecedor, só nomes com três ou mais tokens, para não inundar a "
            "lista com homônimos de duas palavras. O alerta pede conferência de "
            "CPF e de vínculo, sem concluir nada."
        ),
        base_legal=(
            "Conferir o QSA, o CPF do sócio e o vínculo com o parlamentar. "
            "Coincidência de nomes não é prova de vínculo nem de irregularidade."
        ),
    ),
    "socio_sancionado": RegraInfo(
        id="socio_sancionado",
        titulo="Sócio de fornecedor com sanção pública",
        descricao=(
            "Um sócio do fornecedor tem nome completo igual ao de pessoa "
            "física sancionada no CEIS/CNEP. O CPF não é comparado, então "
            "homônimo é comum: o alerta pede conferência de identidade e "
            "vínculo, sem concluir irregularidade."
        ),
        severidade="media",
        como_calcula=(
            "Cruza o quadro de sócios (QSA) com as pessoas físicas das "
            "planilhas públicas CEIS/CNEP, exigindo o nome completo igual, "
            "sem partículas e com ao menos dois tokens. Como o CPF do sócio "
            "não é usado (o CPF da pessoa sancionada não é armazenado), a "
            "severidade é sempre média e o indício recebe o selo "
            "“Só o nome foi comparado”. Sanções com vigência no período das "
            "notas são citadas antes das históricas; sanção posterior às "
            "notas não gera indício."
        ),
        base_legal=(
            "Conferir CPF, identidade e vínculo do sócio com a pessoa "
            "sancionada, além da vigência e do alcance da sanção. "
            "Coincidência de nomes não é prova de irregularidade."
        ),
    ),
    "fornecedor_sancionado": RegraInfo(
        id="fornecedor_sancionado",
        titulo="Fornecedor com sanção pública",
        descricao=(
            "O fornecedor tem sanção registrada no CEIS/CNEP. A nota pode ter "
            "sido paga durante a vigência da sanção ou depois dela; em ambos os "
            "casos, a conferência do enquadramento e da vigência é necessária."
        ),
        severidade="alta",
        como_calcula=(
            "Cruza o CNPJ do fornecedor com as sanções importadas das planilhas "
            "públicas CEIS/CNEP. A severidade é alta quando a vigência alcança "
            "o período das notas e média quando a sanção terminou antes delas; "
            "sanção posterior às notas não gera indício. A regra também aceita "
            "sanções consultadas pela API com chave."
        ),
        base_legal=(
            "Conferir a sanção, seu período de vigência, o alcance e o "
            "enquadramento da despesa. Sanção pública não é sinônimo de "
            "pagamento irregular nem de crime."
        ),
    ),
    "socio_compartilhado": RegraInfo(
        id="socio_compartilhado",
        titulo="Sócio compartilhado entre fornecedores",
        descricao=(
            "O mesmo sócio aparece no quadro societário de dois ou mais "
            "fornecedores que receberam do mesmo parlamentar (ou do mesmo "
            "recorte). Pode ser coincidência de nomes ou indício de "
            "fragmentação de fornecedor."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa sócios (QSA) por nome normalizado e exige ao menos "
            f"{VINCULO_MIN_FORNECEDORES} CNPJs distintos no recorte. É grave "
            f"quando {VINCULO_MIN_PARLAMENTARES} ou mais parlamentares estão "
            "envolvidos."
        ),
        base_legal=(
            "Conferir o QSA e o CPF dos sócios. Homônimo é comum; o alerta "
            "pede verificação de vínculo, não conclui irregularidade."
        ),
    ),
    "endereco_compartilhado": RegraInfo(
        id="endereco_compartilhado",
        titulo="Endereço compartilhado entre fornecedores",
        descricao=(
            "Dois ou mais CNPJs distintos com o mesmo endereço (logradouro, "
            "número e CEP) receberam do mesmo parlamentar. Pode ser coincidência "
            "ou indício de empresas de fachada."
        ),
        severidade="media",
        como_calcula=(
            "Agrupa fornecedores pelo endereço normalizado e exige ao menos "
            f"{VINCULO_MIN_FORNECEDORES} CNPJs distintos no recorte."
        ),
        base_legal=(
            "Conferir o endereço cadastrado e a capacidade operacional de cada "
            "CNPJ. Coincidência de endereço é comum em condomínios comerciais."
        ),
    ),
    "sobrepreco": RegraInfo(
        id="sobrepreco",
        titulo="Sobrepreço em relação à mediana da categoria/UF",
        descricao=(
            "O valor da nota está muito acima da mediana dos gastos da mesma "
            "categoria na mesma UF. Pode ser serviço premium, erro de lançamento, "
            "falta de cotação ou sobrepreço."
        ),
        severidade="media",
        como_calcula=(
            "Compara o valor da nota com a mediana dos valores da mesma "
            "categoria e UF no recorte. Exige ao menos "
            f"{SOBREPRECO_AMOSTRA_MINIMA} notas na referência. Fica média a "
            f"partir de {SOBREPRECO_FATOR_MEDIO:.0f}x a mediana e alta a partir "
            f"de {SOBREPRECO_FATOR_ALTO:.0f}x."
        ),
        base_legal=(
            "Conferir a cotação, o mercado e a regra de comprovação da "
            "CEAP/CEAPS. Valor acima da mediana não é irregularidade; pode ser "
            "serviço diferenciado. Indício automatizado, não prova."
        ),
    ),
    "telefone_compartilhado": RegraInfo(
        id="telefone_compartilhado",
        titulo="Telefone compartilhado entre fornecedores",
        descricao=(
            "Dois ou mais CNPJs distintos com o mesmo telefone receberam do "
            "mesmo parlamentar. Pode ser coincidência ou indício de empresas "
            "vinculadas."
        ),
        severidade="baixa",
        como_calcula=(
            "Agrupa fornecedores pelo telefone normalizado e exige ao menos "
            f"{VINCULO_MIN_FORNECEDORES} CNPJs distintos no recorte."
        ),
        base_legal=BASE_LEGAL_GENERICA,
    ),
    "email_compartilhado": RegraInfo(
        id="email_compartilhado",
        titulo="E-mail compartilhado entre fornecedores",
        descricao=(
            "Dois ou mais CNPJs distintos com o mesmo e-mail receberam do "
            "mesmo parlamentar. Pode ser coincidência ou indício de empresas "
            "vinculadas."
        ),
        severidade="baixa",
        como_calcula=(
            "Agrupa fornecedores pelo e-mail normalizado e exige ao menos "
            f"{VINCULO_MIN_FORNECEDORES} CNPJs distintos no recorte."
        ),
        base_legal=BASE_LEGAL_GENERICA,
    ),
    "capital_baixo_volume_alto": RegraInfo(
        id="capital_baixo_volume_alto",
        titulo="Capital social baixo frente ao volume recebido",
        descricao=(
            "Fornecedor com capital social inferior a R$ 10.000 que recebeu "
            "R$ 100.000 ou mais em notas no recorte. Capital baixo não é "
            "irregularidade, mas pede conferência de capacidade operacional."
        ),
        severidade="baixa",
        como_calcula=(
            f"Compara o capital social (BrasilAPI) com o total recebido no "
            f"recorte. Exige capital < {brl(CAPITAL_BAIXO_LIMITE)} e volume ≥ "
            f"{brl(CAPITAL_BAIXO_VOLUME_MINIMO)}."
        ),
        base_legal=BASE_LEGAL_GENERICA,
    ),
}

# Ordem de exibição na interface (mais grave primeiro).
ORDEM_REGRAS = tuple(REGRAS)

# Regras que compõem a aba "Cruzamentos": dependem de cruzar notas, datas,
# documentos ou dados cadastrais do fornecedor.
CROSSAMENTOS = (
    "documento_valor_divergente",
    "duplicidade_semelhante",
    "fracionamento_suspeito",
    "deslocamento_incompativel",
    "fornecedor_recem_aberto",
    "fornecedor_situacao_irregular",
    "concentracao_grupo_economico",
    "documento_reapresentado",
    "documento_entre_parlamentares",
    "cnae_incompativel",
    "deslocamento_voo",
    "passageiro_recorrente",
    "glosa_recorrente",
    "socio_parlamentar",
    "socio_sancionado",
    "fornecedor_sancionado",
)


def regra_info(regra: str) -> RegraInfo:
    return REGRAS.get(regra) or RegraInfo(regra, regra, "", "baixa", "")


def severidade_rank(severidade: str | None) -> int:
    return ORDEM_SEVERIDADE.get((severidade or "").lower(), 9)


def nivel_prioridade(score: int) -> tuple[str, str]:
    """Devolve (rótulo, cor) do nível a partir da pontuação 0–100."""
    if score >= 60:
        return "Crítico", "#FF6B6B"
    if score >= 30:
        return "Alto", "#F5B546"
    if score >= 10:
        return "Atenção", "#4C8DFF"
    return "Baixo", "#8FA0B5"


def data_br(valor: Any) -> str:
    if isinstance(valor, (dt.date, dt.datetime)):
        return valor.strftime("%d/%m/%Y")
    texto = str(valor or "").strip()
    if not texto:
        return "—"
    try:
        return dt.date.fromisoformat(texto[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return texto


def _valor_ou_none(valor: Any) -> float | None:
    if valor is None or valor == "":
        return None
    try:
        return round(float(valor), 2)
    except (TypeError, ValueError):
        return None


def criar_indicio(
    *,
    regra: str,
    severidade: str | None = None,
    parlamentar_id: int | None = None,
    parlamentar: str = "—",
    partido: str | None = None,
    uf: str | None = None,
    cargo: str | None = None,
    categoria: str | None = None,
    fornecedor: str | None = None,
    cnpj: str | None = None,
    fornecedor_uf: str | None = None,
    fornecedor_municipio: str | None = None,
    fornecedor_abertura: Any = None,
    fornecedor_cnae: str | None = None,
    fornecedor_cnae_descricao: str | None = None,
    fornecedor_situacao: str | None = None,
    fornecedor_capital_social: float | None = None,
    cnpj_raiz: str | None = None,
    documento: str | None = None,
    data_documento: Any = None,
    valor: float = 0.0,
    valor_documento: float | None = None,
    valor_glosa: float | None = None,
    valor_restituido: float | None = None,
    ano: int | None = None,
    mes: int | None = None,
    fonte: str | None = None,
    despesa_id: int | None = None,
    despesas_ids: Sequence[int] | None = None,
    descricao: str = "",
    evidencia: str = "",
    confianca: str | None = None,
) -> dict[str, Any]:
    """Cria um indício normalizado, pronto para tabela, exportação e IA.

    ``confianca`` documenta a força da identificação quando a regra não tem
    como confirmar a identidade (ex.: ``"nome"`` para sócio x sanção, em que o
    CPF não é comparado). Fica ``None`` nas regras que só usam dados da nota.
    """
    info = regra_info(regra)
    sev = (severidade or info.severidade).lower()
    if sev not in SEVERIDADES:
        sev = info.severidade
    uf_norm = (uf or "").strip().upper() or None
    ids: list[int] = []
    for bruto in despesas_ids or ([despesa_id] if despesa_id else []):
        try:
            identificador = int(bruto)
        except (TypeError, ValueError):
            continue
        if identificador and identificador not in ids:
            ids.append(identificador)
    face = _valor_ou_none(valor_documento)
    glosado = _valor_ou_none(valor_glosa)
    percentual = None
    if face and glosado is not None:
        percentual = round(float(glosado) / float(face), 4)
    return {
        "regra": regra,
        "regra_titulo": info.titulo,
        "severidade": sev,
        "severidade_rotulo": ROTULO_SEVERIDADE[sev],
        "severidade_cor": COR_SEVERIDADE[sev],
        "parlamentar_id": int(parlamentar_id) if parlamentar_id else None,
        "parlamentar": parlamentar or "—",
        "partido": (partido or "").strip() or None,
        "uf": uf_norm,
        "cargo": (cargo or "").strip() or None,
        "partido_uf": " / ".join(
            item for item in ((partido or "—"), (uf_norm or "—")) if item
        ),
        "categoria": categoria or "—",
        "fornecedor": fornecedor or "—",
        "cnpj_cpf_fornecedor": cnpj or None,
        "cnpj_fmt": cnpj_cpf(cnpj) if cnpj else "—",
        "fornecedor_uf": (fornecedor_uf or "").strip().upper() or None,
        "fornecedor_municipio": (fornecedor_municipio or "").strip() or None,
        "fornecedor_abertura": fornecedor_abertura,
        "fornecedor_abertura_fmt": data_br(fornecedor_abertura),
        "fornecedor_cnae": (fornecedor_cnae or "").strip() or None,
        "fornecedor_cnae_descricao": (fornecedor_cnae_descricao or "").strip() or None,
        "fornecedor_situacao": (fornecedor_situacao or "").strip().upper() or None,
        "fornecedor_capital_social": _valor_ou_none(fornecedor_capital_social),
        "cnpj_raiz": (cnpj_raiz or "").strip() or None,
        "documento": documento or "—",
        "data_documento": data_documento,
        "data_fmt": data_br(data_documento),
        "valor": round(float(valor or 0.0), 2),
        "valor_documento": face,
        "valor_glosa": glosado,
        "valor_restituido": _valor_ou_none(valor_restituido),
        "percentual_glosa": percentual,
        "ano": int(ano) if ano else None,
        "mes": int(mes) if mes else None,
        "fonte": (fonte or "").strip() or None,
        "despesa_id": int(despesa_id) if despesa_id else None,
        "despesas_ids": ids,
        "descricao": descricao or info.descricao,
        "base_legal": info.base_legal,
        "evidencia": evidencia,
        "confianca": confianca,
        "confianca_rotulo": ROTULO_CONFIANCA.get(confianca or ""),
    }


def resumo_por_regra(indicios: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Agrupa os indícios por regra, da mais acionada para a menos acionada."""
    agregado: dict[str, dict[str, Any]] = {}
    for item in indicios:
        regra = item.get("regra") or "?"
        linha = agregado.setdefault(
            regra,
            {
                "regra": regra,
                "regra_titulo": item.get("regra_titulo") or regra,
                "total": 0,
                "valor": 0.0,
                "alta": 0,
                "media": 0,
                "baixa": 0,
            },
        )
        linha["total"] += 1
        linha["valor"] += float(item.get("valor") or 0)
        sev = item.get("severidade")
        if sev in ("alta", "media", "baixa"):
            linha[sev] += 1
    linhas = list(agregado.values())
    linhas.sort(key=lambda r: (-r["total"], -r["valor"]))
    return linhas


def consolidar_prioridades(indicios: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Calcula a pontuação transparente por parlamentar.

    Cada indício vale 20 (alta), 10 (média) ou 4 (baixa) pontos. A pontuação
    final é a soma, limitada a 100. O valor envolvido soma os valores citados
    nos indícios e pode haver sobreposição entre regras.
    """
    grupos: dict[int | str, dict[str, Any]] = {}
    for item in indicios:
        chave: int | str = item.get("parlamentar_id") or item.get("parlamentar") or "?"
        grupo = grupos.setdefault(
            chave,
            {
                "parlamentar_id": item.get("parlamentar_id"),
                "parlamentar": item.get("parlamentar") or "—",
                "partido_uf": item.get("partido_uf") or "—",
                "partido": item.get("partido"),
                "uf": item.get("uf"),
                "cargo": item.get("cargo"),
                "indicios": 0,
                "altos": 0,
                "medios": 0,
                "baixos": 0,
                "valor": 0.0,
                "pontos": 0,
                "regras": {},
            },
        )
        grupo["indicios"] += 1
        grupo["valor"] += float(item.get("valor") or 0)
        grupo["pontos"] += PESO_SEVERIDADE.get(item.get("severidade") or "baixa", 0)
        sev = item.get("severidade")
        if sev == "alta":
            grupo["altos"] += 1
        elif sev == "media":
            grupo["medios"] += 1
        elif sev == "baixa":
            grupo["baixos"] += 1
        titulo = item.get("regra_titulo") or item.get("regra")
        grupo["regras"][titulo] = grupo["regras"].get(titulo, 0) + 1

    linhas: list[dict[str, Any]] = []
    for grupo in grupos.values():
        score = min(100, int(grupo.pop("pontos")))
        nivel, cor = nivel_prioridade(score)
        regras_ordenadas = sorted(
            grupo.pop("regras").items(), key=lambda kv: (-kv[1], kv[0])
        )
        linhas.append(
            {
                **grupo,
                "score": score,
                "nivel": nivel,
                "nivel_cor": cor,
                "regras_resumo": " · ".join(titulo for titulo, _ in regras_ordenadas[:3]),
                "regras_todas": "; ".join(
                    f"{titulo} ({qtd})" for titulo, qtd in regras_ordenadas
                ),
            }
        )
    linhas.sort(key=lambda r: (-r["score"], -r["valor"], r["parlamentar"]))
    return linhas


def filtrar_indicios(
    indicios: Iterable[dict[str, Any]],
    *,
    severidade: str | None = None,
    regra: str | None = None,
) -> list[dict[str, Any]]:
    """Filtra o resultado final por severidade e/ou regra."""
    sev = (severidade or "").strip().lower() or None
    regra_id = (regra or "").strip() or None
    saida = []
    for item in indicios:
        if sev and item.get("severidade") != sev:
            continue
        if regra_id and item.get("regra") != regra_id:
            continue
        saida.append(item)
    return saida


def ordenar_indicios(indicios: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        indicios,
        key=lambda i: (
            severidade_rank(i.get("severidade")),
            -float(i.get("valor") or 0),
            str(i.get("parlamentar") or ""),
            str(i.get("regra") or ""),
        ),
    )


def destacar_despesas(
    despesas: Sequence[dict[str, Any]],
    indicios: Sequence[dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    """Mapeia cada despesa para o resumo dos indícios que a envolvem.

    Um indício de grupo (documento repetido, concentração, recorrência) traz
    ``despesas_ids`` com todas as notas do grupo. Só entram no mapa as notas
    presentes em ``despesas`` — útil quando o perfil mostra um parlamentar e o
    indício envolve notas de mais de um.
    """
    ids_validos = {
        int(item["id"]) for item in despesas if item.get("id") is not None
    }
    mapa: dict[int, dict[str, Any]] = {}
    for indicio in indicios:
        candidatos = indicio.get("despesas_ids") or []
        if not candidatos and indicio.get("despesa_id"):
            candidatos = [indicio["despesa_id"]]
        vistos: set[int] = set()
        for bruto in candidatos:
            try:
                despesa_id = int(bruto)
            except (TypeError, ValueError):
                continue
            if despesa_id not in ids_validos or despesa_id in vistos:
                continue
            vistos.add(despesa_id)
            resumo = mapa.setdefault(
            despesa_id, {"regras": [], "severidades": [], "itens": []}
        )
            titulo = indicio.get("regra_titulo") or indicio.get("regra") or "Indício"
            if titulo not in resumo["regras"]:
                resumo["regras"].append(titulo)
            resumo["severidades"].append(
                (indicio.get("severidade") or "baixa").lower()
            )
            resumo["itens"].append(
                {
                    "regra": indicio.get("regra"),
                    "titulo": titulo,
                    "severidade": (indicio.get("severidade") or "baixa").lower(),
                    "evidencia": indicio.get("evidencia"),
                    "valor": indicio.get("valor"),
                }
            )

    for resumo in mapa.values():
        severidade = min(resumo["severidades"], key=severidade_rank)
        resumo["severidade"] = severidade
        resumo["severidade_rotulo"] = ROTULO_SEVERIDADE.get(severidade, "—")
        resumo["severidade_cor"] = COR_SEVERIDADE.get(severidade, "#8FA0B5")
        resumo["fundo"] = FUNDO_INDICIO.get(severidade, "#141A22")
        resumo["regras_texto"] = "; ".join(resumo["regras"])
        resumo["indicio_resumo"] = (
            resumo["severidade_rotulo"]
            if len(resumo["regras"]) == 1
            else f"{resumo['severidade_rotulo']} · {len(resumo['regras'])} regras"
        )
    return mapa


def consolidar(
    indicios: Sequence[dict[str, Any]],
    fornecedores: Sequence[dict[str, Any]],
    *,
    despesas_analisadas: int,
    valor_analisado: float,
    valor_glosado: float = 0.0,
    notas_com_glosa: int = 0,
    notas_glosa_informada: int = 0,
    valor_documento: float | None = None,
    filtros: dict[str, Any] | None = None,
    limite: int = LIMITE_INDICIOS,
    cobertura: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Monta o relatório final com resumo, prioridades e indícios limitados."""
    ordenados = ordenar_indicios(indicios)
    prioridades = consolidar_prioridades(ordenados)
    cruzamentos = [item for item in ordenados if item.get("regra") in CROSSAMENTOS]
    por_severidade = {
        sev: sum(1 for item in ordenados if item.get("severidade") == sev)
        for sev in SEVERIDADES
    }
    cobertura = dict(cobertura or {})
    glosado = round(float(valor_glosado or 0), 2)
    restituido = round(float(valor_analisado or 0), 2)
    face = round(
        float(valor_documento) if valor_documento is not None else restituido + glosado,
        2,
    )
    resumo = {
        "despesas_analisadas": int(despesas_analisadas),
        "valor_analisado": restituido,
        "valor_documento": face,
        "valor_glosado": glosado,
        "notas_com_glosa": int(notas_com_glosa),
        "notas_glosa_informada": int(notas_glosa_informada),
        "percentual_glosado": round(glosado / face, 4) if face else 0.0,
        "total_indicios": len(ordenados),
        "cruzamentos": len(cruzamentos),
        "por_severidade": por_severidade,
        "por_regra": resumo_por_regra(ordenados),
        "valor_envolvido": round(
            sum(float(item.get("valor") or 0) for item in ordenados), 2
        ),
        "parlamentares_sinalizados": len(prioridades),
        "fornecedores_compartilhados": len(fornecedores),
        "fornecedores_conhecidos": int(cobertura.get("conhecidos") or 0),
        "fornecedores_total": int(cobertura.get("total") or 0),
        "fornecedores_com_uf": int(cobertura.get("com_uf") or 0),
        "fornecedores_com_abertura": int(cobertura.get("com_abertura") or 0),
    }
    return {
        "gerado_em": dt.datetime.now(),
        "filtros": dict(filtros or {}),
        "resumo": resumo,
        "cobertura": cobertura,
        "indicios": ordenados[: int(limite)],
        "cruzamentos": cruzamentos[: int(limite)],
        "prioridades": prioridades,
        "fornecedores": list(fornecedores),
    }


def descrever_filtros(filtros: dict[str, Any] | None) -> dict[str, Any]:
    """Traduz os filtros brutos para um dicionário legível e um rótulo curto."""
    dados = dict(filtros or {})
    partes: list[str] = []

    ano = dados.get("ano")
    mes = dados.get("mes")
    if ano and mes:
        from src.utils.formatting import month_name

        partes.append(f"{month_name(int(mes))} de {ano}")
    elif ano:
        partes.append(f"ano de {ano}")
    elif mes:
        from src.utils.formatting import month_name

        partes.append(f"todos os anos · {month_name(int(mes))}")
    else:
        partes.append("todo o período")

    for chave, rotulo in (
        ("fonte", "fonte"),
        ("categoria", "categoria"),
        ("partido", "partido"),
        ("uf", "UF"),
    ):
        valor = dados.get(chave)
        if valor:
            partes.append(f"{rotulo}: {valor}")
    if dados.get("parlamentar_id"):
        partes.append(f"parlamentar #{dados['parlamentar_id']}")
    if dados.get("fornecedor"):
        partes.append(f"fornecedor contém “{dados['fornecedor']}”")
    if dados.get("valor_min"):
        partes.append(f"valor mínimo {brl(dados['valor_min'])}")
    if dados.get("severidade"):
        partes.append(f"severidade {ROTULO_SEVERIDADE.get(dados['severidade'], dados['severidade'])}")
    if dados.get("regra"):
        partes.append(f"regra: {regra_info(dados['regra']).titulo}")

    return {
        "rotulo": " · ".join(partes),
        "descricao": {
            chave: valor
            for chave, valor in dados.items()
            if valor not in (None, "", 0, 0.0)
        },
    }


def _tabela_severidade(resumo: dict[str, Any]) -> str:
    linhas = [
        "| Severidade | Indícios |",
        "|---|---:|",
    ]
    for sev in SEVERIDADES:
        linhas.append(
            f"| {ROTULO_SEVERIDADE[sev]} | {format_int(resumo['por_severidade'].get(sev, 0))} |"
        )
    return "\n".join(linhas)


def gerar_narrativa(relatorio: dict[str, Any], *, max_destaques: int = 6) -> str:
    """Narrativa determinística em Markdown (sempre disponível, sem IA)."""
    resumo = relatorio.get("resumo") or {}
    filtros = relatorio.get("filtros") or {}
    indicios = relatorio.get("indicios") or []
    prioridades = relatorio.get("prioridades") or []
    fornecedores = relatorio.get("fornecedores") or []
    rotulo = filtros.get("rotulo") or "todo o período"

    total = int(resumo.get("total_indicios") or 0)
    notas = int(resumo.get("despesas_analisadas") or 0)
    valor = float(resumo.get("valor_analisado") or 0)
    sinalizados = int(resumo.get("parlamentares_sinalizados") or 0)
    glosado = float(resumo.get("valor_glosado") or 0)
    face = float(resumo.get("valor_documento") or (valor + glosado))
    com_glosa = int(resumo.get("notas_com_glosa") or 0)

    partes = [
        "## Leitura automática do recorte",
        "",
        f"Recorte analisado: **{rotulo}**. Foram examinadas "
        f"**{format_int(notas)} notas fiscais**, com valor de face de "
        f"**{brl(face)}** e **{brl(valor)} efetivamente restituídos**. "
        f"A auditoria encontrou **{format_int(total)} indícios** em "
        f"**{format_int(sinalizados)} parlamentares**.",
        "",
        _tabela_severidade(resumo),
        "",
    ]

    if glosado > 0:
        percentual = float(resumo.get("percentual_glosado") or 0)
        partes.extend(
            [
                f"Do valor de face, **{brl(glosado)}** foram glosados em "
                f"**{format_int(com_glosa)} nota(s)** ({percentual:.1%} do total). "
                "Glosa é o valor não aceito na conferência da casa legislativa; "
                "o motivo registrado e o comprovante precisam ser conferidos.",
                "",
            ]
        )

    if not total:
        partes.extend(
            [
                "Nenhum indício foi disparado com os filtros atuais. Isso **não** "
                "significa que os gastos estejam corretos: as regras são "
                "heurísticas e dependem da qualidade dos campos publicados.",
                "",
            ]
        )
    else:
        partes.extend(["### Prioridades de verificação", ""])
        for posicao, item in enumerate(prioridades[:max_destaques], start=1):
            partes.append(
                f"{posicao}. **{item.get('parlamentar') or '—'}** "
                f"({item.get('partido_uf') or '—'}) — score **{item.get('score')}** "
                f"({item.get('nivel')}), {item.get('indicios')} indício(s), "
                f"{brl(item.get('valor'))} citados. "
                f"Regras: {item.get('regras_resumo') or '—'}."
            )
        partes.append("")

        partes.extend(["### Indícios mais relevantes", ""])
        for item in indicios[:max_destaques]:
            evidencia = item.get("evidencia") or item.get("descricao") or ""
            partes.append(
                f"- **{item.get('regra_titulo')}** · {item.get('parlamentar')} · "
                f"{item.get('categoria')} · {brl(item.get('valor'))}. {evidencia}"
            )
        partes.append("")

        cruzamentos = relatorio.get("cruzamentos") or []
        if cruzamentos:
            partes.extend(["### Cruzamentos que exigem conferência", ""])
            for item in cruzamentos[:max_destaques]:
                partes.append(
                    f"- **{item.get('regra_titulo')}** · "
                    f"{item.get('parlamentar')} · {item.get('data_fmt')} · "
                    f"{brl(item.get('valor'))}. "
                    f"{item.get('evidencia') or item.get('descricao') or ''}"
                )
            partes.append("")

        por_regra = resumo.get("por_regra") or []
        if por_regra:
            partes.extend(["### Regras mais acionadas", ""])
            for linha in por_regra:
                partes.append(
                    f"- {linha['regra_titulo']}: **{format_int(linha['total'])}** "
                    f"indício(s), {brl(linha['valor'])} citados."
                )
            partes.append("")

    if fornecedores:
        partes.extend(["### Fornecedores compartilhados", ""])
        for linha in fornecedores[:6]:
            partes.append(
                f"- **{linha.get('fornecedor')}** "
                f"({linha.get('cnpj_fmt') or 'sem CNPJ'}) — "
                f"{format_int(linha.get('parlamentares'))} parlamentares, "
                f"{format_int(linha.get('notas'))} notas, "
                f"{brl(linha.get('total'))}. "
                f"Fontes: {linha.get('fontes') or '—'}."
            )
        partes.append("")

    partes.extend(
        [
            "## Limites desta análise",
            "",
            "- **Indício não é prova.** As regras apontam padrões que merecem "
            "conferência documental; não afirmam irregularidade nem autoria.",
            "- O aplicativo usa exclusivamente os dados publicados pela Câmara "
            "e pelo Senado. Campos ausentes ou divergentes na origem afetam o resultado.",
            "- Não há ingestão das regras oficiais completas da CEAP/CEAPS nem "
            "de tabelas de preços de referência. A expressão “fora do permitido” "
            "só pode ser afirmada após confronto com a norma vigente e o documento fiscal.",
            "- Antes de qualquer cobrança pública, confirme cada nota no portal "
            "oficial, ouça o parlamentar e verifique o contexto da despesa.",
            "",
        ]
    )
    return "\n".join(partes)


def metodologia_markdown() -> str:
    """Texto da caixa “Metodologia” da tela de auditoria."""
    partes = [
        "# Metodologia da auditoria automática",
        "",
        "A tela cruza as notas fiscais já sincronizadas e sinaliza padrões que "
        "fogem do comportamento observado. O objetivo é **priorizar a "
        "fiscalização**, não substituir a análise documental.",
        "",
        "## Regras e limiares",
        "",
    ]
    for regra in REGRAS.values():
        partes.append(f"### {regra.titulo} — severidade {ROTULO_SEVERIDADE[regra.severidade]}")
        partes.append("")
        partes.append(regra.descricao)
        partes.append("")
        partes.append(f"**Como é calculado:** {regra.como_calcula}")
        partes.append("")
        partes.append(f"**O que conferir (base legal genérica):** {regra.base_legal}")
        partes.append("")

    partes.extend(
        [
            "## Valores: nota, glosa e restituído",
            "",
            "Cada despesa guarda três valores:",
            "",
            "- **Valor de face** — total do documento fiscal.",
            "- **Glosa** — parte que a casa não aceitou na conferência e, "
            "portanto, não restituiu.",
            "- **Restituído (líquido)** — o que efetivamente foi pago ao "
            "parlamentar.",
            "",
            "A Câmara publica os três. Quando o campo de glosa não vem na "
            "resposta, o aplicativo usa a diferença entre face e restituído. O "
            "Senado publica apenas o valor reembolsado: nesse caso a glosa fica "
            "**não informada** (NULL), e não zero. Rankings, totais e limites de "
            "valor usam o **restituído**; a glosa aparece como informação "
            "complementar e na regra de glosa elevada.",
            "",
        ]
    )

    partes.extend(
        [
            "## Aba Cruzamentos",
            "",
            "A aba **Cruzamentos** reúne as dez regras que dependem de cruzar "
            "documentos, datas, valores, trechos de voo ou o cadastro do fornecedor:",
            "",
            "- **Mesmo documento com valores diferentes** — compara o mesmo número "
            "de documento na mesma data e fornecedor.",
            "- **Notas quase idênticas no mesmo dia** — valores com diferença de até "
            f"{DUPLICIDADE_SEMELHANTE_TOLERANCIA:.0%}.",
            "- **Várias notas no mesmo dia para o mesmo fornecedor** — possível "
            "fracionamento, que exige conferência dos serviços prestados.",
            "- **Fornecedores em locais diferentes no mesmo dia** — usa a UF da sede "
            "do fornecedor como aproximação; **não** é o local da prestação.",
            "- **Fornecedor aberto há pouco tempo** — cruza a data da nota com a "
            "data de abertura do CNPJ.",
            "- **Concentração em grupo econômico** — soma matriz e filiais pela "
            "raiz do CNPJ, para que a concentração não seja diluída entre CNPJs.",
            "- **Documento reapresentado em outra data** — mesmo documento, CNPJ e "
            "valor em datas diferentes, inclusive entre exercícios.",
            "- **CNAE incompatível com a categoria** — compara a atividade "
            "principal do CNPJ com o ramo esperado para a despesa.",
            "- **Nota em UF diferente do trecho do voo** — cruza os aeroportos do "
            "bilhete com as notas do mesmo dia.",
            "- **Glosa recorrente no mesmo fornecedor** — compara a taxa de glosa "
            "do fornecedor com a da categoria (só Câmara).",
            "",
            "### Enriquecimento por CNPJ",
            "",
            "As regras de local, data de abertura e CNAE usam a base pública do "
            "cadastro de empresas (BrasilAPI). O enriquecimento é opcional e pode "
            "ser executado por `tools/enriquecer_fornecedores.py`. Sem ele, essas "
            "regras ficam limitadas aos CNPJs já consultados e a cobertura é "
            "mostrada na própria aba.",
            "",
            "A base oficial da Câmara e do Senado informa apenas a **data** da "
            "nota. Não existe hora, município da prestação nem comprovante de "
            "deslocamento nos dados abertos. Por isso, “mesmo horário em locais "
            "diferentes” só pode ser confirmado lendo os comprovantes e a agenda.",
            "",
            "## Pontuação por parlamentar",
            "",
            "Cada indício vale: **alta = 20**, **média = 10**, **baixa = 4** pontos. "
            "A pontuação é a soma, limitada a 100. Níveis:",
            "",
            "- **Crítico:** 60 ou mais pontos",
            "- **Alto:** 30 a 59 pontos",
            "- **Atenção:** 10 a 29 pontos",
            "- **Baixo:** menos de 10 pontos",
            "",
            "O valor citado soma os valores dos indícios e pode ter sobreposição "
            "quando a mesma nota aparece em mais de uma regra.",
            "",
            "## Fornecedores compartilhados",
            "",
            f"Fornecedores com o mesmo CNPJ usados por "
            f"{FORNECEDOR_COMPARTILHADO_MIN_PARLAMENTARES} ou mais parlamentares e "
            f"ao menos {FORNECEDOR_COMPARTILHADO_MIN_NOTAS} notas aparecem em aba "
            "própria. Compartilhar fornecedor é comum e legal; o dado serve para "
            "cruzar vínculos e comparar preços.",
            "",
            "## Limitações importantes",
            "",
            "- Os dados vêm das APIs/arquivos abertos da Câmara e do Senado. "
            "Não há acesso a processos, contratos ou à íntegra dos comprovantes.",
            "- “Fora do padrão” é uma comparação estatística dentro do próprio "
            "recorte, não um juízo sobre legalidade.",
            "- “Fora do permitido” exige confrontar a despesa com as normas "
            "vigentes da CEAP/CEAPS e com a documentação comprobatória.",
            "- A análise assistida por IA é opcional, depende de chave própria e "
            "produz texto sugestivo, com os mesmos limites acima.",
            "",
            "## Como usar na fiscalização",
            "",
            "1. Filtre por ano, casa, categoria ou parlamentar.",
            "2. Comece pela aba **Prioridades** e pelos indícios de severidade alta.",
            "3. Selecione um indício e use **Ver notas do indício** para abrir o "
            "perfil com as notas do grupo destacadas e a caixa **Somente notas "
            "com indício** já marcada.",
            "4. Confira a nota no documento oficial e registre a conclusão.",
            "5. Exporte CSV/Excel para anexar a pedidos de informação ou representações.",
            "6. Registre a conferência: o que foi confirmado, esclarecido ou descartado.",
            "",
        ]
    )
    return "\n".join(partes)
