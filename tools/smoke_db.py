"""Valida o schema e o repositório contra o MySQL/MariaDB real.

Cria um banco temporário, baixa as despesas de um deputado em um ano, grava,
consulta, testa idempotência e apaga o banco no final.

Uso: python tools/smoke_db.py [ano]
Requer o MySQL local em execução (python -m src.localdb start).
"""
from __future__ import annotations

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.api.camara import CamaraClient
from src.api.categorias import normalizar_categoria
from src.config import DatabaseConfig, Settings
from src.database.connection import Database
from src.database.repository import Repository

BANCO = "corrupoliticos_smoke"


def main() -> int:
    ano = int(sys.argv[1]) if len(sys.argv) > 1 else 2024
    cfg = Settings.load().db
    teste = DatabaseConfig(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        database=BANCO,
    )

    db = Database(teste, pool_size=2)
    db.connect()
    repo = Repository(db)
    print(f"Banco {BANCO} criado e schema aplicado.")

    cliente = CamaraClient(min_interval=0.2)
    deputados = cliente.listar_deputados()
    print(f"Deputados recebidos da API: {len(deputados)}")

    escolhido = None
    despesas = []
    for deputado in deputados:
        despesas = cliente.despesas_deputado(deputado.id_externo, ano)
        if despesas:
            escolhido = deputado
            break
    if escolhido is None:
        raise SystemExit("Nenhum deputado com despesas no ano informado.")

    print(f"Deputado: {escolhido.nome} ({escolhido.partido}/{escolhido.uf})")
    print(f"Despesas recebidas: {len(despesas)}")

    repo.upsert_parlamentares([escolhido])
    cat_map = repo.upsert_categorias(
        {(d.descricao_original, normalizar_categoria(d.descricao_original)) for d in despesas}
    )
    mapa = repo.carregar_mapa_parlamentares()
    pid = mapa[("camara", escolhido.id_externo)]

    registros = [
        {
            "parlamentar_id": pid,
            "categoria_id": cat_map[d.descricao_original],
            "fonte": d.fonte,
            "ano": d.ano,
            "mes": d.mes,
            "data_documento": d.data_documento,
            "documento": d.documento,
            "fornecedor": d.fornecedor,
            "cnpj_cpf_fornecedor": d.cnpj_cpf or None,
            "valor_documento": d.valor_documento,
            "valor_glosa": d.valor_glosa,
            "valor_liquido": d.valor_liquido,
            "url_documento": d.url_documento,
            "passageiro": d.passageiro,
            "trecho": d.trecho,
            "localizador": d.localizador,
            "voo": d.voo,
            "data_voo": d.data_voo,
            "detalhe_voo": d.detalhe_voo,
            "hash_unico": d.hash_unico(),
        }
        for d in despesas
    ]

    novas, atualizadas = repo.upsert_despesas(registros)
    print(f"1ª gravação: {novas} novas, {atualizadas} atualizadas")

    novas2, atualizadas2 = repo.upsert_despesas(registros)
    print(f"2ª gravação: {novas2} novas, {atualizadas2} atualizadas (idempotência)")
    unicos = len({d.hash_unico() for d in despesas})
    assert novas2 == 0 and atualizadas2 == unicos, "upsert não foi idempotente"

    resumo = repo.resumo(ano, None)
    ranking = repo.ranking(ano, None, limite=5)
    distribuicao = repo.distribuicao_categorias(ano, None)
    explorar = repo.explorar(ano=ano, limite=10)
    perfil = repo.resumo_parlamentar(pid, ano, None)
    despesas_db = repo.despesas_parlamentar(pid, ano, None)

    print("Resumo geral:", resumo)
    print("Ranking:", len(ranking), "linhas; topo:", ranking[0]["nome"])
    print("Distribuição:", len(distribuicao), "categorias")
    print("Explorar:", len(explorar), "linhas")
    print(
        "Perfil:",
        perfil.get("notas"),
        "notas, total",
        perfil.get("total"),
        "| despesas lidas:",
        len(despesas_db),
    )

    assert resumo["notas"] == unicos, "contagem do resumo divergente"
    assert despesas_db, "nenhuma despesa retornada no perfil"
    assert "passageiro" in despesas_db[0] and "detalhe_voo" in despesas_db[0], (
        "os campos de voo devem estar disponíveis na leitura do perfil"
    )
    assert all(d["valor_glosa"] is not None for d in despesas_db), (
        "a Câmara deve informar glosa (0 quando não houve)"
    )
    assert abs(
        sum(float(d["valor_glosa"] or 0) for d in despesas_db)
        - float(perfil.get("glosado") or 0)
    ) < 0.01, "soma de glosa divergente entre perfil e notas"
    assert perfil.get("valor_documento", 0) >= perfil.get("total", 0), (
        "valor de face deve ser maior ou igual ao restituído"
    )
    print(
        "Glosa no perfil:",
        perfil.get("glosado"),
        "em",
        perfil.get("notas_com_glosa"),
        "nota(s); face",
        perfil.get("valor_documento"),
    )

    db.close()
    # Remove o banco temporário.
    import mysql.connector

    conn = mysql.connector.connect(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        use_pure=True,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{BANCO}`")
        conn.commit()
    finally:
        conn.close()
    print("Banco temporário removido. Validação concluída com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
