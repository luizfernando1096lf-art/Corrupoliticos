"""Testes da paginação do cliente HTTP (sem rede)."""
from __future__ import annotations

from src.api.http import HttpClient


def _cliente_com_respostas(respostas):
    cliente = HttpClient("https://exemplo.test/api/v2", min_interval=0, max_retries=1)
    chamadas: list[tuple[str, dict | None]] = []

    def fake_get_json(url, *, params=None):
        chamadas.append((url, params))
        return respostas.pop(0)

    cliente.get_json = fake_get_json  # type: ignore[method-assign]
    return cliente, chamadas


def test_paginate_segue_links_next() -> None:
    respostas = [
        {
            "dados": [{"id": 1}, {"id": 2}],
            "links": [
                {"rel": "self", "href": "https://exemplo.test/api/v2/deputados?pagina=1"},
                {
                    "rel": "next",
                    "href": "https://exemplo.test/api/v2/deputados?pagina=2",
                },
            ],
        },
        {
            "dados": [{"id": 3}],
            "links": [{"rel": "self", "href": "https://exemplo.test/api/v2/deputados?pagina=2"}],
        },
    ]
    cliente, chamadas = _cliente_com_respostas(respostas)
    paginas: list[tuple[int, int]] = []

    linhas = cliente.paginate(
        "/deputados",
        params={"itens": 2},
        page_size=2,
        on_page=lambda pagina, total: paginas.append((pagina, total)),
    )

    assert [linha["id"] for linha in linhas] == [1, 2, 3]
    assert chamadas[0] == ("https://exemplo.test/api/v2/deputados", {"itens": 2})
    # A URL de 'next' já vem completa e não recebe os parâmetros de novo.
    assert chamadas[1] == ("https://exemplo.test/api/v2/deputados?pagina=2", None)
    assert paginas == [(1, 2), (2, 3)]


def test_paginate_sem_link_next_incrementa_pagina() -> None:
    respostas = [
        {"dados": [{"id": 1}, {"id": 2}]},
        {"dados": [{"id": 3}]},
    ]
    cliente, chamadas = _cliente_com_respostas(respostas)

    linhas = cliente.paginate("/deputados", params={"itens": 2}, page_size=2)

    assert [linha["id"] for linha in linhas] == [1, 2, 3]
    assert chamadas[0] == ("https://exemplo.test/api/v2/deputados", {"itens": 2})
    assert chamadas[1] == (
        "https://exemplo.test/api/v2/deputados",
        {"itens": 2, "pagina": 2},
    )


def test_paginate_para_em_pagina_vazia() -> None:
    respostas = [
        {"dados": [{"id": 1}, {"id": 2}]},
        {"dados": []},
    ]
    cliente, chamadas = _cliente_com_respostas(respostas)

    linhas = cliente.paginate("/deputados", params={"itens": 2}, page_size=2)

    assert [linha["id"] for linha in linhas] == [1, 2]
    assert len(chamadas) == 2


def test_paginate_aceita_lista_direta() -> None:
    cliente, _ = _cliente_com_respostas([[{"id": 1}, "ignorar", {"id": 2}]])
    linhas = cliente.paginate("/deputados")
    assert linhas == [{"id": 1}, {"id": 2}]
