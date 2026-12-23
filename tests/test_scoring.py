"""Testes do scoring (mediana por categoria, anomalias e limite de amostra)."""
from __future__ import annotations

import numpy as np

from src.audit import scoring as SC


def _nota(i: int, valor: float, categoria: str = "Combustíveis") -> dict:
    return {
        "id": i,
        "categoria": categoria,
        "valor_liquido": valor,
        "valor_documento": valor,
        "valor_glosa": None,
        "mes": 1,
        "data_documento": None,
    }


def test_medianas_por_categoria():
    despesas = [
        _nota(1, 10),
        _nota(2, 20),
        _nota(3, 30),
        _nota(4, 100, "Hospedagem"),
        _nota(5, 300, "Hospedagem"),
    ]
    medianas = SC.medianas_por_categoria(despesas)
    assert medianas["Combustíveis"] == 20.0
    assert medianas["Hospedagem"] == 200.0


def test_features_nota_usa_mediana_pre_calculada():
    despesas = [_nota(1, 10), _nota(2, 20), _nota(3, 30)]
    medianas = SC.medianas_por_categoria(despesas)
    com_cache = SC.features_nota(despesas[2], despesas, [], medianas)
    sem_cache = SC.features_nota(despesas[2], despesas, [])
    assert com_cache == sem_cache
    assert com_cache[1] == 1.5  # 30 / mediana 20


def test_anomalia_notas_limita_amostra_e_preserva_citadas():
    despesas = [_nota(i, float(i)) for i in range(1, 101)]
    indicios = [{"regra": "sobrepreco", "despesa_id": 1, "despesas_ids": [1]}]
    resultado = SC.anomalia_notas(despesas, indicios, limite=10)
    assert len(resultado) == 10
    assert 1 in resultado  # nota citada, mesmo com o menor valor
    assert 100 in resultado  # maior valor
    assert all(0.0 <= valor <= 100.0 for valor in resultado.values())


def test_anomalia_notas_aceita_lista_pequena_sem_limite_efetivo():
    despesas = [_nota(i, float(i * 10)) for i in range(1, 6)]
    resultado = SC.anomalia_notas(despesas, [])
    assert set(resultado) == {1, 2, 3, 4, 5}


def test_explicar_nota_com_mediana():
    despesas = [_nota(1, 10), _nota(2, 20)]
    medianas = SC.medianas_por_categoria(despesas)
    nota = _nota(3, 100)
    motivos = SC.explicar_nota(nota, despesas, [], medianas)
    assert any("acima da mediana" in m for m in motivos)


def test_isolation_forest_deterministico():
    rng = np.random.default_rng(7)
    x = rng.normal(size=(60, 4))
    a = SC.isolation_forest(x, n_trees=20, sample_size=32, seed=99)
    b = SC.isolation_forest(x, n_trees=20, sample_size=32, seed=99)
    assert a.shape == (60,)
    assert np.allclose(a, b)
    assert a.min() >= 0.0 and a.max() <= 1.0
