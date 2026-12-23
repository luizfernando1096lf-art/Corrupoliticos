"""Pontuação de risco e detecção de anomalias (Isolation Forest) para a auditoria.

O módulo é puro (sem scikit-learn) e usa apenas numpy, para não exigir
dependências externas. A pontuação é **explicável por construção**: cada
componente é normalizado e ponderado, e a lista de fatores é devolvida junto.

Nenhum número aqui é uma acusação: é um roteiro de priorização.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import numpy as np

from src.audit import regras as R


# ------------------------------------------------------------------ pesos
PESOS_PARLAMENTAR = {
    "indicios": 0.30,
    "peso_regras": 0.20,
    "valor": 0.15,
    "diversidade": 0.10,
    "glosa": 0.10,
    "concentracao": 0.10,
    "fornecedores_novos": 0.05,
}
# A anomalia do Isolation Forest entra como bônus (até 15 pontos).
BONUS_ANOMALIA = 15.0


@dataclass
class ScoreParlamentar:
    parlamentar_id: Any
    nome: str
    score: float  # 0..100
    nivel: str
    componentes: dict[str, float] = field(default_factory=dict)
    explicacao: list[str] = field(default_factory=list)


def _normalizar(valor: float, teto: float) -> float:
    if teto <= 0:
        return 0.0
    return min(1.0, max(0.0, valor / teto))


def _nivel(score: float) -> str:
    if score >= 60:
        return "Crítico"
    if score >= 30:
        return "Alto"
    if score >= 10:
        return "Atenção"
    return "Baixo"


# ------------------------------------------------- features parlamentar
def features_parlamentar(
    indicios: Sequence[dict[str, Any]],
    despesas: Sequence[dict[str, Any]] | None = None,
    agregados: dict[str, Any] | None = None,
) -> dict[str, float]:
    """Extrai features numéricas de um parlamentar a partir dos indícios/notas.

    Aceita ``despesas`` (lista de notas) ou ``agregados`` (dict com totais
    pré-calculados), para uso em ambientes sem a lista completa.
    """
    if agregados:
        total = float(agregados.get("total") or 0)
        notas = int(agregados.get("notas") or 0)
        glosado = float(agregados.get("glosado") or 0)
        face = float(agregados.get("face") or (total + glosado))
        fornecedores_distintos = int(agregados.get("fornecedores_distintos") or 0)
        max_share = float(agregados.get("max_share") or 0)
    else:
        despesas = despesas or []
        total = sum(float(d.get("valor_liquido") or d.get("valor") or 0) for d in despesas)
        notas = len(despesas)
        glosado = sum(float(d.get("valor_glosa") or 0) for d in despesas)
        face = sum(
            float(d.get("valor_documento") or (float(d.get("valor_liquido") or 0) + float(d.get("valor_glosa") or 0)))
            for d in despesas
        )
        fornecedores: dict[str, float] = {}
        for d in despesas:
            cnpj = str(d.get("cnpj_cpf_fornecedor") or d.get("cnpj") or "")
            fornecedores[cnpj] = fornecedores.get(cnpj, 0.0) + float(d.get("valor_liquido") or d.get("valor") or 0)
        max_share = (max(fornecedores.values()) / total) if (total > 0 and fornecedores) else 0.0
        fornecedores_distintos = len(fornecedores)

    regras = {str(i.get("regra")) for i in indicios if i.get("regra")}
    peso = sum(R.PESO_SEVERIDADE.get(str(i.get("severidade")), 0) for i in indicios)
    novos = sum(1 for i in indicios if i.get("regra") == "fornecedor_recem_aberto")

    return {
        "indicios": float(len(indicios)),
        "peso_regras": float(peso),
        "valor": total,
        "diversidade": float(len(regras)),
        "glosa": (glosado / face) if face > 0 else 0.0,
        "concentracao": max_share,
        "fornecedores_novos": float(novos),
        "notas": float(notas),
        "fornecedores_distintos": float(fornecedores_distintos),
    }


def score_parlamentar(
    features: dict[str, float],
    anomalia: float = 0.5,
) -> tuple[float, dict[str, float], list[str]]:
    """Devolve (score 0..100, componentes 0..1, explicação)."""
    comp = {
        "indicios": _normalizar(features.get("indicios", 0), 10),
        "peso_regras": _normalizar(features.get("peso_regras", 0), 100),
        "valor": _normalizar(features.get("valor", 0), 100_000),
        "diversidade": _normalizar(features.get("diversidade", 0), 8),
        "glosa": min(1.0, max(0.0, features.get("glosa", 0))),
        "concentracao": min(1.0, max(0.0, features.get("concentracao", 0))),
        "fornecedores_novos": _normalizar(features.get("fornecedores_novos", 0), 5),
    }
    base = 0.0
    for chave, peso in PESOS_PARLAMENTAR.items():
        base += peso * comp.get(chave, 0.0)
    # bônus de anomalia (0..1 -> 0..15 pontos)
    bonus = BONUS_ANOMALIA * min(1.0, max(0.0, anomalia))
    score = round((base * 85.0) + bonus, 1)
    score = min(100.0, max(0.0, score))

    explicacao: list[str] = []
    if comp["indicios"] >= 0.3:
        explicacao.append(f"{int(features.get('indicios', 0))} indício(s) automatizado(s).")
    if comp["peso_regras"] >= 0.2:
        explicacao.append(f"Peso de severidade {int(features.get('peso_regras', 0))}.")
    if comp["valor"] >= 0.3:
        explicacao.append(f"Valor citado {R.brl(features.get('valor', 0))}.")
    if comp["diversidade"] >= 0.25:
        explicacao.append(f"{int(features.get('diversidade', 0))} regra(s) distintas.")
    if comp["glosa"] >= 0.25:
        explicacao.append(f"Glosa de {comp['glosa']:.0%}.")
    if comp["concentracao"] >= 0.5:
        explicacao.append(f"Concentração de {comp['concentracao']:.0%} em um fornecedor.")
    if comp["fornecedores_novos"] > 0:
        explicacao.append(f"{int(features.get('fornecedores_novos', 0))} fornecedor(es) recém-aberto(s).")
    if anomalia >= 0.6:
        explicacao.append(f"Anomalia estatística elevada ({anomalia:.2f}).")
    if not explicacao:
        explicacao.append("Sem fatores de risco relevantes no recorte.")
    return score, comp, explicacao


# ------------------------------------------------- Isolation Forest
def _harmonic(n: int) -> float:
    if n <= 1:
        return 0.0
    return math.log(n) + 0.5772156649  # Euler-Mascheroni


def _c_factor(n: int) -> float:
    if n <= 1:
        return 1.0
    return 2.0 * _harmonic(n - 1) - (2.0 * (n - 1) / n)


class _IsoTree:
    def __init__(self, max_depth: int, rng: random.Random):
        self.max_depth = max_depth
        self.rng = rng
        self.root: Any = None

    def fit(self, X: np.ndarray) -> None:
        self.root = self._build(X, 0)

    def _build(self, X: np.ndarray, depth: int) -> Any:
        n, m = X.shape
        if depth >= self.max_depth or n <= 1:
            return ("leaf", n)
        feature = self.rng.randrange(m)
        col = X[:, feature]
        lo, hi = float(col.min()), float(col.max())
        if lo == hi:
            return ("leaf", n)
        split = self.rng.uniform(lo, hi)
        left_mask = col < split
        right_mask = ~left_mask
        if left_mask.sum() == 0 or right_mask.sum() == 0:
            return ("leaf", n)
        return (
            "node",
            feature,
            split,
            self._build(X[left_mask], depth + 1),
            self._build(X[right_mask], depth + 1),
        )

    def path_length(self, x: np.ndarray) -> float:
        node = self.root
        depth = 0
        while isinstance(node, tuple) and node[0] == "node":
            _, feature, split, left, right = node
            if x[feature] < split:
                node = left
            else:
                node = right
            depth += 1
        size = node[1] if isinstance(node, tuple) else 1
        return depth + _c_factor(size)


def isolation_forest(
    X: np.ndarray,
    n_trees: int = 100,
    sample_size: int = 256,
    seed: int = 42,
) -> np.ndarray:
    """Devolve um score de anomalia por linha (0..1, maior = mais anômalo)."""
    X = np.asarray(X, dtype=float)
    if X.ndim != 2 or X.shape[0] == 0:
        return np.zeros(X.shape[0] if X.ndim >= 1 else 0)
    n = X.shape[0]
    if n == 1:
        return np.array([0.5])
    # normaliza colunas (z-score robusto) para evitar escala dominar
    med = np.median(X, axis=0)
    mad = np.median(np.abs(X - med), axis=0)
    mad = np.where(mad == 0, 1.0, mad)
    Xn = (X - med) / (1.4826 * mad)
    sample = min(sample_size, n)
    max_depth = int(math.ceil(math.log2(sample))) if sample > 1 else 1
    rng = random.Random(seed)
    trees: list[_IsoTree] = []
    for _ in range(n_trees):
        idx = rng.sample(range(n), sample)
        tree = _IsoTree(max_depth, random.Random(rng.randrange(10**9)))
        tree.fit(Xn[idx])
        trees.append(tree)
    c = _c_factor(n)
    scores = np.zeros(n)
    for i in range(n):
        h = float(np.mean([t.path_length(Xn[i]) for t in trees]))
        scores[i] = 2.0 ** (-h / c) if c > 0 else 0.5
    # normaliza para 0..1 (já está, mas garante)
    mn, mx = scores.min(), scores.max()
    if mx - mn > 0:
        scores = (scores - mn) / (mx - mn)
    return scores


# ------------------------------------------------- anomalia por nota
def medianas_por_categoria(despesas: Sequence[dict[str, Any]]) -> dict[str, float]:
    """Mediana de valor liquido por categoria, calculada uma unica vez."""
    por_categoria: dict[str, list[float]] = {}
    for despesa in despesas:
        categoria = str(despesa.get("categoria") or "")
        valor = float(despesa.get("valor_liquido") or despesa.get("valor") or 0.0)
        por_categoria.setdefault(categoria, []).append(valor)
    return {
        categoria: float(np.median(valores))
        for categoria, valores in por_categoria.items()
        if valores
    }


def features_nota(
    nota: dict[str, Any],
    despesas_parlamentar: Sequence[dict[str, Any]],
    indicios_da_nota: Sequence[dict[str, Any]],
    medianas: dict[str, float] | None = None,
) -> list[float]:
    valor = float(nota.get("valor_liquido") or nota.get("valor") or 0.0)
    if medianas is not None:
        mediana = float(medianas.get(str(nota.get("categoria") or ""), valor))
    else:
        valores_cat = [
            float(d.get("valor_liquido") or d.get("valor") or 0)
            for d in despesas_parlamentar
            if d.get("categoria") == nota.get("categoria")
        ]
        mediana = float(np.median(valores_cat)) if valores_cat else valor
    razao = (valor / mediana) if mediana > 0 else 1.0
    glosa = nota.get("valor_glosa")
    face = nota.get("valor_documento")
    pct_glosa = 0.0
    if glosa not in (None, "") and face and float(face) > 0:
        pct_glosa = float(glosa) / float(face)
    recem = 1.0 if any(i.get("regra") == "fornecedor_recem_aberto" for i in indicios_da_nota) else 0.0
    dia = 0.0
    data = nota.get("data_documento")
    try:
        dia = float(data.weekday()) if hasattr(data, "weekday") else 0.0
    except Exception:  # noqa: BLE001
        dia = 0.0
    mes = float(nota.get("mes") or (data.month if hasattr(data, "month") else 0))
    return [valor, razao, pct_glosa, recem, math.log1p(valor), dia, mes]


def anomalia_notas(
    despesas: Sequence[dict[str, Any]],
    indicios: Sequence[dict[str, Any]],
    *,
    limite: int | None = 5000,
) -> dict[Any, float]:
    """Devolve {despesa_id: score 0..100} para as notas do recorte.

    Em recortes grandes, avalia no máximo ``limite`` notas: todas as citadas
    em indícios e as de maior valor. Isso mantém o custo previsível sem
    esconder as notas que já chamaram atenção.
    """
    if not despesas:
        return {}
    # mapa despesa -> indícios que a citam
    por_nota: dict[Any, list[dict[str, Any]]] = {}
    for ind in indicios:
        for bruto in (ind.get("despesas_ids") or [ind.get("despesa_id")]):
            if bruto is None:
                continue
            por_nota.setdefault(bruto, []).append(ind)

    def _id(despesa: dict[str, Any]) -> Any:
        chave = despesa.get("id")
        return chave if chave is not None else despesa.get("despesa_id")

    selecionadas: Sequence[dict[str, Any]] = despesas
    if limite and len(despesas) > limite:
        citadas = [d for d in despesas if _id(d) in por_nota]
        restante = max(0, int(limite) - len(citadas))
        if restante:
            ids_citados = {_id(d) for d in citadas}
            maiores = sorted(
                (d for d in despesas if _id(d) not in ids_citados),
                key=lambda d: float(d.get("valor_liquido") or d.get("valor") or 0.0),
                reverse=True,
            )[:restante]
            selecionadas = [*citadas, *maiores]
        else:
            selecionadas = sorted(
                citadas,
                key=lambda d: float(d.get("valor_liquido") or d.get("valor") or 0.0),
                reverse=True,
            )[: int(limite)]
    medianas = medianas_por_categoria(selecionadas)
    X = np.array(
        [
            features_nota(d, selecionadas, por_nota.get(_id(d), []), medianas)
            for d in selecionadas
        ],
        dtype=float,
    )
    scores = isolation_forest(X)
    resultado: dict[Any, float] = {}
    for d, s in zip(selecionadas, scores):
        resultado[_id(d)] = round(float(s) * 100.0, 1)
    return resultado


def explicar_nota(
    nota: dict[str, Any],
    despesas_parlamentar: Sequence[dict[str, Any]],
    indicios_da_nota: Sequence[dict[str, Any]],
    medianas: dict[str, float] | None = None,
) -> list[str]:
    """Lista curta de motivos para o score de anomalia de uma nota."""
    motivos: list[str] = []
    valor = float(nota.get("valor_liquido") or nota.get("valor") or 0.0)
    if medianas is not None:
        mediana = float(medianas.get(str(nota.get("categoria") or ""), 0.0))
    else:
        valores_cat = [
            float(d.get("valor_liquido") or d.get("valor") or 0)
            for d in despesas_parlamentar
            if d.get("categoria") == nota.get("categoria")
        ]
        mediana = float(np.median(valores_cat)) if valores_cat else 0.0
    if mediana > 0 and valor >= 2 * mediana:
        motivos.append(f"Valor {valor / mediana:.1f}x acima da mediana da categoria.")
    glosa = nota.get("valor_glosa")
    face = nota.get("valor_documento")
    if glosa not in (None, "") and face and float(face) > 0 and float(glosa) / float(face) >= 0.25:
        motivos.append(f"Glosa de {float(glosa) / float(face):.0%}.")
    if any(i.get("regra") == "fornecedor_recem_aberto" for i in indicios_da_nota):
        motivos.append("Fornecedor aberto recentemente.")
    regras = [str(i.get("regra_titulo") or i.get("regra")) for i in indicios_da_nota]
    if regras:
        motivos.append("Indícios: " + ", ".join(dict.fromkeys(regras)) + ".")
    if not motivos:
        motivos.append("Sem fatores de anomalia relevantes.")
    return motivos


# --------------------------------------------- scores de parlamentares
def calcular_scores_parlamentares(
    relatorio: dict[str, Any],
    despesas_por_parlamentar: dict[Any, Sequence[dict[str, Any]]] | None = None,
    agregados_por_parlamentar: dict[Any, dict[str, Any]] | None = None,
    anomalias: dict[Any, float] | None = None,
) -> list[dict[str, Any]]:
    """Calcula score ML para cada parlamentar do relatório."""
    indicios = relatorio.get("indicios") or []
    por_parl: dict[Any, list[dict[str, Any]]] = {}
    for item in indicios:
        por_parl.setdefault(item.get("parlamentar_id"), []).append(item)

    despesas_por_parlamentar = despesas_por_parlamentar or {}
    agregados_por_parlamentar = agregados_por_parlamentar or {}

    # pids = union of indicios and agregados
    pids = list(dict.fromkeys(list(despesas_por_parlamentar.keys()) + list(agregados_por_parlamentar.keys())))
    # if empty, use prioridades
    if not pids:
        pids = [p.get("parlamentar_id") for p in (relatorio.get("prioridades") or []) if p.get("parlamentar_id")]

    X = np.array(
        [
            list(features_parlamentar(
                por_parl.get(pid, []),
                despesas_por_parlamentar.get(pid),
                agregados_por_parlamentar.get(pid),
            ).values())
            for pid in pids
        ],
        dtype=float,
    ) if pids else np.zeros((0, 7))
    anomalias_parl = isolation_forest(X) if len(pids) > 1 else np.array([0.5] * len(pids))

    saida: list[dict[str, Any]] = []
    for idx, pid in enumerate(pids):
        despesas = despesas_por_parlamentar.get(pid, [])
        agregados = agregados_por_parlamentar.get(pid)
        ind = por_parl.get(pid, [])
        feats = features_parlamentar(ind, despesas, agregados)
        anomalia = float(anomalias_parl[idx]) if idx < len(anomalias_parl) else 0.5
        score, comp, explicacao = score_parlamentar(feats, anomalia)
        nome = ""
        if despesas:
            nome = str(despesas[0].get("parlamentar") or "")
        if not nome and ind:
            nome = str(ind[0].get("parlamentar") or "")
        if not nome:
            for p in (relatorio.get("prioridades") or []):
                if p.get("parlamentar_id") == pid:
                    nome = str(p.get("parlamentar") or "")
                    break
        saida.append(
            {
                "parlamentar_id": pid,
                "parlamentar": nome or f"Parlamentar {pid}",
                "score": score,
                "nivel": _nivel(score),
                "componentes": comp,
                "explicacao": explicacao,
                "anomalia": round(anomalia * 100, 1),
                "indicios": len(ind),
            }
        )
    saida.sort(key=lambda item: -item["score"])
    for pos, item in enumerate(saida, start=1):
        item["posicao"] = pos
    return saida
