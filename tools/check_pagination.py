from src.api.http import HttpClient
h = HttpClient("https://dadosabertos.camara.leg.br/api/v2", min_interval=0.1)
rows = h.paginate("/deputados", params={"itens": 100, "ordem": "ASC", "ordenarPor": "nome"}, page_size=100)
print("deputados paginados:", len(rows), "unicos:", len({r["id"] for r in rows}))
rows2 = h.paginate("/deputados/204379/despesas", params={"ano": 2024, "itens": 100, "ordem": "ASC", "ordenarPor": "mes"}, page_size=100)
print("despesas paginadas:", len(rows2), "doc unicos:", len({r.get("codDocumento") for r in rows2}))
