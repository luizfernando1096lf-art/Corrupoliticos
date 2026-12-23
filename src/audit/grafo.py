"""Grafo de vínculos entre parlamentares, fornecedores, sócios e contatos.

Constrói um grafo em memória a partir de um recorte de despesas e do cadastro
de fornecedores, e exporta uma visualização interativa em HTML (vis.js), que
pode ser aberta no navegador. O grafo é um auxílio de análise; não conclui
nada por si só.
"""
from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence
from urllib.parse import quote

from src.utils.text import normalize_key, only_digits


@dataclass
class No:
    id: str
    tipo: str  # parlamentar | fornecedor | socio | endereco | telefone | email
    label: str
    grupo: str = ""
    titulo: str = ""
    valor: float = 0.0


@dataclass
class Aresta:
    origem: str
    destino: str
    tipo: str
    peso: float = 1.0


_CORES = {
    "parlamentar": "#4C8DFF",
    "fornecedor": "#00C48C",
    "socio": "#F5B546",
    "endereco": "#A78BFA",
    "telefone": "#22D3EE",
    "email": "#FF6B6B",
}


def _id(tipo: str, valor: str) -> str:
    return f"{tipo}:{valor}"


def construir_grafo(
    despesas: Sequence[dict[str, Any]],
    fornecedores_cache: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[No], list[Aresta]]:
    cache = fornecedores_cache or {}
    nos: dict[str, No] = {}
    arestas: list[Aresta] = []
    arestas_vistas: set[tuple[str, str, str]] = set()

    def add_no(no: No) -> None:
        if no.id not in nos:
            nos[no.id] = no

    def add_aresta(a: Aresta) -> None:
        chave = (a.origem, a.destino, a.tipo)
        if chave in arestas_vistas:
            return
        arestas_vistas.add(chave)
        arestas.append(a)

    parlamentares: dict[int, str] = {}
    for d in despesas:
        pid = d.get("parlamentar_id")
        if pid is not None and pid not in parlamentares:
            parlamentares[pid] = str(d.get("parlamentar") or f"Parlamentar {pid}")

    for pid, nome in parlamentares.items():
        add_no(No(_id("parlamentar", str(pid)), "parlamentar", nome, "parlamentar", nome))

    # fornecedores + contatos + sócios
    cnpjs_vistos: set[str] = set()
    for d in despesas:
        cnpj = only_digits(str(d.get("cnpj_cpf_fornecedor") or d.get("cnpj") or ""))
        if not cnpj or cnpj in cnpjs_vistos:
            continue
        cnpjs_vistos.add(cnpj)
        fornecedor = str(d.get("fornecedor") or cnpj)
        add_no(No(_id("fornecedor", cnpj), "fornecedor", fornecedor, "fornecedor", f"{fornecedor}\n{cnpj}"))
        # contatos via cache ou despesa
        cache_row = cache.get(cnpj) or {}
        endereco = str(d.get("fornecedor_endereco") or cache_row.get("endereco") or "").strip()
        telefone = str(d.get("fornecedor_telefone") or cache_row.get("telefone") or "").strip()
        email = str(d.get("fornecedor_email") or cache_row.get("email") or "").strip()
        capital = d.get("fornecedor_capital_social") or cache_row.get("capital_social")
        if endereco:
            nid = _id("endereco", normalize_key(endereco))
            add_no(No(nid, "endereco", endereco[:40], "endereco", endereco))
            add_aresta(Aresta(_id("fornecedor", cnpj), nid, "endereco"))
        if telefone:
            nid = _id("telefone", telefone)
            add_no(No(nid, "telefone", telefone, "telefone", telefone))
            add_aresta(Aresta(_id("fornecedor", cnpj), nid, "telefone"))
        if email:
            nid = _id("email", email)
            add_no(No(nid, "email", email, "email", email))
            add_aresta(Aresta(_id("fornecedor", cnpj), nid, "email"))
        # sócios (da nota ou do cadastro complementar)
        socios = d.get("fornecedor_socios")
        if socios is None:
            socios = cache_row.get("socios")
        if isinstance(socios, str):
            try:
                socios = json.loads(socios)
            except ValueError:
                socios = None
        if isinstance(socios, list):
            for socio in socios:
                nome = str((socio or {}).get("nome") if isinstance(socio, dict) else socio or "").strip()
                if not nome:
                    continue
                sid = _id("socio", normalize_key(nome))
                add_no(No(sid, "socio", nome, "socio", nome))
                add_aresta(Aresta(_id("fornecedor", cnpj), sid, "socio"))

    # arestas parlamentar -> fornecedor (peso = total)
    totais: dict[tuple[int, str], float] = {}
    for d in despesas:
        pid = d.get("parlamentar_id")
        cnpj = only_digits(str(d.get("cnpj_cpf_fornecedor") or d.get("cnpj") or ""))
        if pid is None or not cnpj:
            continue
        totais[(int(pid), cnpj)] = totais.get((int(pid), cnpj), 0.0) + float(d.get("valor_liquido") or d.get("valor") or 0.0)

    for (pid, cnpj), total in totais.items():
        if _id("parlamentar", str(pid)) in nos and _id("fornecedor", cnpj) in nos:
            add_aresta(Aresta(_id("parlamentar", str(pid)), _id("fornecedor", cnpj), "contrato", total))

    return list(nos.values()), arestas


def componentes_conexas(nos: list[No], arestas: list[Aresta]) -> list[list[str]]:
    parent: dict[str, str] = {n.id: n.id for n in nos}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for a in arestas:
        if a.origem in parent and a.destino in parent:
            union(a.origem, a.destino)

    grupos: dict[str, list[str]] = {}
    for n in nos:
        grupos.setdefault(find(n.id), []).append(n.id)
    return list(grupos.values())


def exportar_html(caminho: str | Path, nos: list[No], arestas: list[Aresta], titulo: str = "Rede de vínculos") -> Path:
    destino = Path(caminho)
    nodes_json = json.dumps(
        [
            {
                "id": n.id,
                "label": n.label,
                "group": n.tipo,
                "title": n.titulo or n.label,
                "color": _CORES.get(n.tipo, "#8FA0B5"),
            }
            for n in nos
        ],
        ensure_ascii=False,
    )
    edges_json = json.dumps(
        [{"from": a.origem, "to": a.destino, "title": a.tipo, "value": a.peso} for a in arestas],
        ensure_ascii=False,
    )
    html_text = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>{html.escape(titulo)}</title>
<script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
<style>
  body {{ margin: 0; font-family: Segoe UI, sans-serif; background: #0B0F14; color: #E8EEF5; }}
  #rede {{ width: 100vw; height: 100vh; }}
  .legenda {{ position: fixed; top: 12px; left: 12px; background: #141B25cc; padding: 10px 14px; border-radius: 8px; font-size: 12px; }}
  .legenda span {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; vertical-align: middle; }}
</style>
</head>
<body>
<div class="legenda">
  <div><span style="background:#4C8DFF"></span>Parlamentar</div>
  <div><span style="background:#00C48C"></span>Fornecedor</div>
  <div><span style="background:#F5B546"></span>Sócio</div>
  <div><span style="background:#A78BFA"></span>Endereço</div>
  <div><span style="background:#22D3EE"></span>Telefone</div>
  <div><span style="background:#FF6B6B"></span>E-mail</div>
</div>
<div id="rede"></div>
<script>
  const nodes = new vis.DataSet({nodes_json});
  const edges = new vis.DataSet({edges_json});
  const container = document.getElementById('rede');
  const data = {{ nodes, edges }};
  const options = {{
    nodes: {{ shape: 'dot', size: 14, font: {{ color: '#E8EEF5', size: 11 }} }},
    edges: {{ color: '#3E4C5E', smooth: true }},
    physics: {{ stabilization: true }},
    groups: {{
      parlamentar: {{ color: '#4C8DFF' }},
      fornecedor: {{ color: '#00C48C' }},
      socio: {{ color: '#F5B546' }},
      endereco: {{ color: '#A78BFA' }},
      telefone: {{ color: '#22D3EE' }},
      email: {{ color: '#FF6B6B' }},
    }},
  }};
  new vis.Network(container, data, options);
</script>
</body>
</html>
"""
    destino.write_text(html_text, encoding="utf-8")
    return destino