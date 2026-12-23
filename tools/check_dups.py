import json, urllib.request
from collections import defaultdict
u = "https://dadosabertos.camara.leg.br/api/v2/deputados/204379/despesas?ano=2024&itens=100"
rows = []
while u:
    d = json.load(urllib.request.urlopen(u, timeout=60))
    rows += d["dados"]
    u = next((l["href"] for l in d.get("links", []) if l["rel"] == "next"), None)
print("rows", len(rows))
g = defaultdict(list)
for r in rows: g[r["codDocumento"]].append(r)
dups = {k: v for k, v in g.items() if len(v) > 1}
print("codDocumento repetidos:", len(dups))
for k, v in list(dups.items())[:3]:
    print(k)
    for r in v:
        print("  ", r["numDocumento"], r["parcela"], r["valorDocumento"], r["valorLiquido"], r["dataDocumento"], r["numRessarcimento"], r["tipoDespesa"][:25])
from src.api.camara import CamaraClient
hs = [CamaraClient._parse_despesa(r, "204379", 2024).hash_unico() for r in rows]
print("hashes unicos:", len(set(hs)), "de", len(hs))
