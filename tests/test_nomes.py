"""Testes da comparação de nomes usada pela regra de sócio de parlamentar."""
from __future__ import annotations

from src.audit.regras import nomes_parecidos, tokens_nome, tokens_parecidos


def test_nome_igual_ignora_particulas_acentos_e_caixa():
    assert nomes_parecidos("José da Silva", "JOSE SILVA")
    assert nomes_parecidos("MARIA DO ROSÁRIO", "Maria do Rosario")


def test_nome_menor_contido_inteiro_e_em_sequencia():
    assert nomes_parecidos(
        "MARIA DO ROSARIO ROMEIRA MATOS BARBOSA", "Maria do Rosário"
    )
    assert nomes_parecidos("JULIO CESAR PUNGAN", "Júlio Cesar")
    assert nomes_parecidos("SILVIA CRISTINA MIRANDA", "Silvia Cristina")


def test_nao_casa_apenas_um_primeiro_nome_ou_sobrenome():
    # Casos reais que geravam centenas de falsos positivos na regra antiga.
    assert not nomes_parecidos("HOLDING SAO JOAO PAULO II", "Paulo Azi")
    assert not nomes_parecidos("JIBISON DA SILVA CAVALCANTE", "Zé Silva")
    assert not nomes_parecidos("MARCIA DIAS YOSHIZAKI SILVA", "Zé Silva")
    assert not nomes_parecidos("Paulo", "Paulo Azi")
    assert not nomes_parecidos("", "Paulo Azi")


def test_primeiro_e_ultimo_iguais_sem_o_nome_do_meio_nao_basta():
    assert not nomes_parecidos("PAULO JOSE REZENDE MAIA COSTA", "Paulo Freire Costa")


def test_tokens_tambem_podem_ser_comparados_direto():
    assert tokens_parecidos(
        tokens_nome("JOSE DA SILVA"), tokens_nome("JOSE SILVA")
    )
