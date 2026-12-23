"""Análise assistida por IA (opcional).

A narrativa determinística de :mod:`src.audit.regras` funciona sempre e sem
rede. Esta camada só é usada quando o usuário configura uma chave e autoriza
explicitamente o envio de um resumo dos indícios ao provedor.

Variáveis de ambiente aceitas (no ``.env``)::

    AI_API_KEY=...          # ou OPENAI_API_KEY
    AI_BASE_URL=https://api.openai.com/v1
    AI_MODEL=gpt-4o-mini
    AI_TIMEOUT=60
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import requests

from src.utils.formatting import brl, format_int

MAX_PROMPT_CHARS = 14_000

_SISTEMA = (
    "Você é um analista de dados públicos especializado em fiscalização de "
    "gastos parlamentares no Brasil. Recebe o resultado de uma auditoria "
    "automatizada de despesas da Câmara dos Deputados e do Senado Federal. "
    "Sua tarefa é ajudar o cidadão a priorizar a verificação documental. "
    "Regras obrigatórias: (1) escreva em português do Brasil, em Markdown; "
    "(2) nunca afirme crime, ilegalidade ou má-fé — use 'indício', 'padrão que "
    "requer verificação'; (3) não invente dados, documentos, valores ou normas "
    "que não estejam no resumo; (4) deixe claro que os indícios são "
    "automatizados e não substituem a análise da documentação oficial; "
    "(5) organize a resposta em: leitura geral, prioridades de verificação, "
    "perguntas/documentos a solicitar e limitações. Seja objetivo e útil."
)

_SISTEMA_VALIDACAO = (
    "Você é um auditor de dados públicos. Recebe UM indício automatizado sobre "
    "gastos parlamentares no Brasil e deve ajudar o cidadão a conferi-lo. "
    "Regras obrigatórias: (1) responda SOMENTE com um objeto JSON válido, sem "
    "texto fora do JSON; (2) escreva em português do Brasil; (3) nunca afirme "
    "crime, ilegalidade, corrupção ou má-fé — use 'indício', 'pode indicar', "
    "'requer conferência'; (4) não invente documentos, valores, horários, locais "
    "ou números de normas; (5) se faltar dado, diga o que falta; (6) a base "
    "oficial não informa hora nem local da prestação — não presuma que o "
    "fornecedor estava no município da sede; (7) indício automatizado não é "
    "prova. Formato exato: "
    '{"parecer": "texto curto", "confianca": "alta|media|baixa", '
    '"por_que": ["..."], "verificar": ["..."], "documentos": ["..."], '
    '"base_legal": ["princípio ou norma genérica, sem inventar número"], '
    '"ressalva": "limite da análise"}.'
)


class IAError(RuntimeError):
    """Erro apresentável ao usuário na chamada de IA."""


@dataclass(frozen=True)
class ConfigIA:
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    modelo: str = "gpt-4o-mini"
    timeout: int = 60

    @property
    def disponivel(self) -> bool:
        return bool(self.api_key.strip())

    @property
    def provedor(self) -> str:
        host = urlparse(self.base_url).hostname or self.base_url
        return host

    @property
    def descricao(self) -> str:
        return f"{self.modelo} · {self.provedor}"


def config_ia(settings: Any = None) -> ConfigIA:
    """Lê a configuração da IA das settings (ou direto do ambiente)."""
    if settings is not None and getattr(settings, "ai_api_key", None) is not None:
        return ConfigIA(
            api_key=(getattr(settings, "ai_api_key", "") or "").strip(),
            base_url=(getattr(settings, "ai_base_url", "") or "").strip()
            or "https://api.openai.com/v1",
            modelo=(getattr(settings, "ai_model", "") or "").strip() or "gpt-4o-mini",
            timeout=max(10, int(getattr(settings, "ai_timeout", 60) or 60)),
        )
    return ConfigIA(
        api_key=(
            os.environ.get("AI_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        ).strip(),
        base_url=(os.environ.get("AI_BASE_URL") or "https://api.openai.com/v1").strip(),
        modelo=(os.environ.get("AI_MODEL") or "gpt-4o-mini").strip(),
        timeout=max(10, int(os.environ.get("AI_TIMEOUT") or 60)),
    )


def _resumir(relatorio: dict[str, Any]) -> str:
    """Resumo enxuto do relatório para caber no prompt."""
    resumo = relatorio.get("resumo") or {}
    filtros = relatorio.get("filtros") or {}
    prioridades = relatorio.get("prioridades") or []
    indicios = relatorio.get("indicios") or []
    fornecedores = relatorio.get("fornecedores") or []

    linhas = [
        f"Recorte: {filtros.get('rotulo') or 'todo o período'}",
        (
            f"Notas analisadas: {format_int(resumo.get('despesas_analisadas'))} | "
            f"Valor de face: {brl(resumo.get('valor_documento'))} | "
            f"Restituído: {brl(resumo.get('valor_analisado'))} | "
            f"Glosado: {brl(resumo.get('valor_glosado'))} em "
            f"{format_int(resumo.get('notas_com_glosa'))} nota(s) | "
            f"Indícios: {format_int(resumo.get('total_indicios'))} | "
            f"Parlamentares sinalizados: {format_int(resumo.get('parlamentares_sinalizados'))}"
        ),
        "Severidades: "
        + ", ".join(
            f"{sev}={format_int((resumo.get('por_severidade') or {}).get(sev, 0))}"
            for sev in ("alta", "media", "baixa")
        ),
        (
            "Cruzamentos: "
            f"{format_int(resumo.get('cruzamentos'))} | "
            f"Fornecedores com UF: {format_int(resumo.get('fornecedores_com_uf'))} de "
            f"{format_int(resumo.get('fornecedores_total'))}"
        ),
        "",
        "Prioridades (score 0-100):",
    ]
    for item in prioridades[:15]:
        linhas.append(
            f"- {item.get('parlamentar')} ({item.get('partido_uf')}), "
            f"score {item.get('score')} ({item.get('nivel')}), "
            f"{item.get('indicios')} indícios, {brl(item.get('valor'))} citados; "
            f"regras: {item.get('regras_resumo')}"
        )

    linhas.extend(["", "Indícios mais relevantes:"])
    for item in indicios[:25]:
        linhas.append(
            f"- [{item.get('severidade')}] {item.get('regra_titulo')} | "
            f"{item.get('parlamentar')} ({item.get('partido_uf')}) | "
            f"categoria: {item.get('categoria')} | fornecedor: {item.get('fornecedor')} | "
            f"valor: {brl(item.get('valor'))} | evidência: {item.get('evidencia')}"
        )

    cruzamentos = relatorio.get("cruzamentos") or []
    if cruzamentos:
        linhas.extend(
            ["", "Cruzamentos (documento, data, voo, valor ou cadastro):"]
        )
        for item in cruzamentos[:15]:
            linhas.append(
                f"- [{item.get('severidade')}] {item.get('regra_titulo')} | "
                f"{item.get('parlamentar')} | data: {item.get('data_fmt')} | "
                f"fornecedor: {item.get('fornecedor')} | "
                f"valor: {brl(item.get('valor'))} | {item.get('evidencia')}"
            )

    if fornecedores:
        linhas.extend(["", "Fornecedores compartilhados:"])
        for item in fornecedores[:10]:
            linhas.append(
                f"- {item.get('fornecedor')} ({item.get('cnpj_fmt')}): "
                f"{item.get('parlamentares')} parlamentares, "
                f"{item.get('notas')} notas, {brl(item.get('total'))}; "
                f"fontes: {item.get('fontes')}"
            )

    texto = "\n".join(linhas)
    if len(texto) > MAX_PROMPT_CHARS:
        texto = texto[:MAX_PROMPT_CHARS] + "\n[... resumo truncado ...]"
    return texto


def _chamar_ia(
    config: ConfigIA,
    sistema: str,
    prompt: str,
    *,
    timeout: int | None = None,
    json_mode: bool = False,
) -> str:
    """POST em /chat/completions com tratamento de erro comum."""
    if not config.disponivel:
        raise IAError(
            "IA não configurada. Defina AI_API_KEY (ou OPENAI_API_KEY) no .env."
        )
    url = config.base_url.rstrip("/") + "/chat/completions"
    payload: dict[str, Any] = {
        "model": config.modelo,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": sistema},
            {"role": "user", "content": prompt},
        ],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    resposta = None
    for tentativa in (0, 1):
        try:
            resposta = requests.post(
                url,
                headers={
                    "Authorization": f"Bearer {config.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=max(10, int(timeout or config.timeout)),
            )
        except requests.RequestException as exc:
            raise IAError(f"Falha de rede ao chamar o provedor de IA: {exc}") from exc

        # Alguns provedores compatíveis não aceitam response_format. Repetimos
        # sem o parâmetro e validamos o JSON no texto devolvido.
        if resposta.status_code in (400, 422) and json_mode and tentativa == 0:
            payload.pop("response_format", None)
            continue
        break

    assert resposta is not None
    if resposta.status_code == 401:
        raise IAError("Chave de IA inválida ou sem permissão (HTTP 401).")
    if resposta.status_code == 429:
        raise IAError("Limite de uso do provedor de IA atingido (HTTP 429).")
    if resposta.status_code >= 400:
        detalhe = (resposta.text or "").strip()[:300]
        raise IAError(
            f"O provedor de IA retornou HTTP {resposta.status_code}: {detalhe}"
        )

    try:
        dados = resposta.json()
        conteudo = dados["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise IAError("Resposta do provedor de IA em formato inesperado.") from exc

    texto = str(conteudo or "").strip()
    if not texto:
        raise IAError("O provedor de IA devolveu uma resposta vazia.")
    return texto


def gerar_analise(
    relatorio: dict[str, Any],
    config: ConfigIA,
    *,
    timeout: int | None = None,
) -> str:
    """Chama o provedor configurado e devolve o texto em Markdown."""
    if not config.disponivel:
        raise IAError(
            "IA não configurada. Defina AI_API_KEY (ou OPENAI_API_KEY) no .env."
        )
    if (
        not relatorio.get("indicios")
        and not relatorio.get("fornecedores")
        and not relatorio.get("cruzamentos")
    ):
        raise IAError("Não há indícios no recorte atual para analisar.")

    prompt = (
        "Analise o resumo de auditoria abaixo e produza a devolutiva pedida. "
        "Não repita a tabela inteira; interprete os padrões e indique o que "
        "verificar primeiro.\n\n"
        + _resumir(relatorio)
    )
    return _chamar_ia(config, _SISTEMA, prompt, timeout=timeout)


def _resumo_indicio(indicio: dict[str, Any]) -> str:
    linhas = [
        f"Regra: {indicio.get('regra_titulo') or indicio.get('regra')}",
        f"Descrição da regra: {indicio.get('descricao') or '—'}",
        f"Severidade: {indicio.get('severidade_rotulo') or indicio.get('severidade')}",
        f"Parlamentar: {indicio.get('parlamentar') or '—'} "
        f"({indicio.get('partido_uf') or '—'})",
        f"Categoria: {indicio.get('categoria') or '—'}",
        f"Fornecedor: {indicio.get('fornecedor') or '—'} "
        f"({indicio.get('cnpj_fmt') or 'sem CNPJ'})",
        f"Raiz do CNPJ (grupo econômico): {indicio.get('cnpj_raiz') or '—'}",
        f"UF/município do fornecedor (cadastro): "
        f"{indicio.get('fornecedor_uf') or '—'} / "
        f"{indicio.get('fornecedor_municipio') or '—'}",
        f"Data de abertura do fornecedor: "
        f"{indicio.get('fornecedor_abertura_fmt') or '—'}",
        f"CNAE principal do fornecedor: {indicio.get('fornecedor_cnae') or '—'}"
        + (
            f" ({indicio.get('fornecedor_cnae_descricao')})"
            if indicio.get("fornecedor_cnae_descricao")
            else ""
        ),
        f"Data da nota: {indicio.get('data_fmt') or '—'}",
        f"Documento: {indicio.get('documento') or '—'}",
        f"Valor de face: {brl(indicio.get('valor_documento'))}",
        f"Glosa (não restituído): "
        f"{brl(indicio['valor_glosa']) if indicio.get('valor_glosa') is not None else 'não informada pela fonte'}",
        f"Valor restituído: "
        f"{brl(indicio['valor_restituido']) if indicio.get('valor_restituido') is not None else 'ver notas'}",
        f"Valor citado: {brl(indicio.get('valor'))}",
        f"Evidência: {indicio.get('evidencia') or '—'}",
        f"IDs das notas: {indicio.get('despesas_ids') or []}",
        f"Base legal determinística: {indicio.get('base_legal') or '—'}",
        "",
        "Lembre-se: os dados oficiais não informam hora nem local da prestação. "
        "A UF acima é a sede cadastrada do fornecedor, não o local do serviço. "
        "Glosa é o valor não aceito na conferência da casa, não um reembolso e "
        "não uma conclusão de irregularidade.",
    ]
    texto = "\n".join(linhas)
    if len(texto) > MAX_PROMPT_CHARS:
        texto = texto[:MAX_PROMPT_CHARS] + "\n[... truncado ...]"
    return texto


def _lista_texto(valor: Any) -> list[str]:
    if isinstance(valor, str):
        return [valor.strip()] if valor.strip() else []
    if isinstance(valor, (list, tuple)):
        saida = []
        for item in valor:
            texto = str(item or "").strip()
            if texto:
                saida.append(texto)
        return saida
    return []


def _extrair_json(texto: str) -> tuple[dict[str, Any], bool]:
    """Extrai o objeto JSON; devolve (dados, formato_estruturado)."""
    limpo = texto.strip()
    if limpo.startswith("```"):
        limpo = limpo.strip("`")
        if limpo.lower().startswith("json"):
            limpo = limpo[4:]
        limpo = limpo.strip()
    inicio = limpo.find("{")
    fim = limpo.rfind("}")
    if inicio >= 0 and fim > inicio:
        try:
            dados = json.loads(limpo[inicio : fim + 1])
        except ValueError:
            dados = None
        if isinstance(dados, dict):
            return dados, True
    return {"parecer": texto.strip()}, False


def validar_indicio(
    indicio: dict[str, Any],
    config: ConfigIA,
    *,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Pede à IA um parecer estruturado sobre um único indício.

    O retorno é normalizado e seguro para exibição: nunca contém conclusão de
    crime ou ilegalidade, apenas o que conferir e os limites da análise.
    """
    if not config.disponivel:
        raise IAError(
            "IA não configurada. Defina AI_API_KEY (ou OPENAI_API_KEY) no .env."
        )
    if not indicio:
        raise IAError("Selecione um indício para validar.")

    prompt = (
        "Analise o indício abaixo e responda no JSON pedido. Seja específico "
        "sobre quais documentos e perguntas ajudam a confirmar ou descartar o "
        "padrão. Não presuma horário, local da prestação, dolo ou ilegalidade.\n\n"
        + _resumo_indicio(indicio)
    )
    texto = _chamar_ia(
        config,
        _SISTEMA_VALIDACAO,
        prompt,
        timeout=timeout,
        json_mode=True,
    )
    dados, estruturado = _extrair_json(texto)
    confianca = str(dados.get("confianca") or "").strip().lower()
    if confianca not in ("alta", "media", "baixa"):
        confianca = "baixa"
    parecer = str(dados.get("parecer") or "").strip()
    if not parecer:
        parecer = texto.strip()
    ressalva = str(dados.get("ressalva") or "").strip() or (
        "Indício automatizado. Não é prova e não conclui sobre legalidade; "
        "confirme na documentação oficial."
    )
    return {
        "regra": indicio.get("regra"),
        "regra_titulo": indicio.get("regra_titulo"),
        "parecer": parecer,
        "confianca": confianca,
        "confianca_rotulo": {"alta": "Alta", "media": "Média", "baixa": "Baixa"}[
            confianca
        ],
        "por_que": _lista_texto(dados.get("por_que")),
        "verificar": _lista_texto(dados.get("verificar")),
        "documentos": _lista_texto(dados.get("documentos")),
        "base_legal": _lista_texto(dados.get("base_legal")),
        "ressalva": ressalva,
        "formato_estruturado": estruturado,
        "modelo": config.descricao,
    }


def validar_indicios(
    indicios: Any,
    config: ConfigIA,
    *,
    limite: int = 10,
    timeout: int | None = None,
) -> list[dict[str, Any]]:
    """Valida vários indícios em sequência, sem interromper no primeiro erro."""
    resultados: list[dict[str, Any]] = []
    for posicao, indicio in enumerate(list(indicios)[: max(0, int(limite))], start=1):
        try:
            parecer = validar_indicio(indicio, config, timeout=timeout)
        except IAError as exc:
            parecer = {
                "regra": (indicio or {}).get("regra"),
                "indice": posicao,
                "erro": str(exc),
            }
        else:
            parecer["indice"] = posicao
        resultados.append(parecer)
    return resultados


def resumo_para_exportacao(relatorio: dict[str, Any]) -> str:
    """Representação JSON usada em exportações e depuração."""
    return json.dumps(relatorio, ensure_ascii=False, indent=2, default=str)
