"""Testes do enriquecimento do nome civil dos deputados (sem rede)."""
from __future__ import annotations

from src.api.http import ApiError
from src.services.nomes_civis import enriquecer_nomes_civis_camara


class FakeRepo:
    def __init__(self, pendentes):
        self.pendentes = pendentes
        self.gravados: list[tuple[str, str, str]] = []

    def parlamentares_sem_nome_civil(self, fonte):
        assert fonte == "camara"
        return list(self.pendentes)

    def atualizar_nome_civil(self, fonte, id_externo, nome_civil):
        self.gravados.append((fonte, id_externo, nome_civil))
        return 1


class FakeCamara:
    def __init__(self, nomes=None, erro=None):
        self.nomes = nomes or {}
        self.erro = erro or {}
        self.consultados: list[str] = []

    def nome_civil_deputado(self, id_externo):
        self.consultados.append(id_externo)
        if id_externo in self.erro:
            raise ApiError("indisponível", status_code=500)
        return self.nomes.get(id_externo)


def test_enriquecer_nomes_civis_grava_e_respeita_limite():
    repo = FakeRepo(
        [
            {"id": 1, "id_externo": "10", "nome": "Um"},
            {"id": 2, "id_externo": "20", "nome": "Dois"},
            {"id": 3, "id_externo": "30", "nome": "Três"},
        ]
    )
    camara = FakeCamara(
        nomes={"10": "UM CIVIL", "20": "DOIS CIVIL", "30": "TRES CIVIL"}
    )

    resumo = enriquecer_nomes_civis_camara(repo, camara, limite=2)

    assert camara.consultados == ["10", "20"]
    assert repo.gravados == [
        ("camara", "10", "UM CIVIL"),
        ("camara", "20", "DOIS CIVIL"),
    ]
    assert resumo == {"pendentes": 3, "gravados": 2, "sem_nome": 0, "erros": 0}


def test_enriquecer_nomes_civis_nao_interrompe_em_erro_ou_ausencia():
    repo = FakeRepo(
        [
            {"id": 1, "id_externo": "10", "nome": "Um"},
            {"id": 2, "id_externo": "20", "nome": "Dois"},
            {"id": 3, "id_externo": "", "nome": "Sem id"},
            {"id": 4, "id_externo": "40", "nome": "Quatro"},
        ]
    )
    camara = FakeCamara(nomes={"10": "UM CIVIL", "40": ""}, erro={"20": "falha"})

    resumo = enriquecer_nomes_civis_camara(repo, camara)

    assert camara.consultados == ["10", "20", "40"]
    assert repo.gravados == [("camara", "10", "UM CIVIL")]
    assert resumo == {"pendentes": 4, "gravados": 1, "sem_nome": 2, "erros": 1}


def test_enriquecer_nomes_civis_informa_progresso():
    repo = FakeRepo([{"id": 1, "id_externo": "10", "nome": "Um"}])
    camara = FakeCamara(nomes={"10": "UM CIVIL"})
    vistos: list[tuple[int, int, str]] = []

    enriquecer_nomes_civis_camara(
        repo, camara, progress=lambda pos, total, ident: vistos.append((pos, total, ident))
    )

    assert vistos == [(1, 1, "10")]


def test_enriquecer_nomes_civis_sem_pendentes_nao_consulta_api():
    repo = FakeRepo([])
    camara = FakeCamara()

    resumo = enriquecer_nomes_civis_camara(repo, camara)

    assert camara.consultados == []
    assert resumo == {"pendentes": 0, "gravados": 0, "sem_nome": 0, "erros": 0}
