from collections import Counter
from src.api.senado import SenadoClient
raw = SenadoClient().http.get_bytes("https://www.senado.gov.br/transparencia/LAI/verba/despesa_ceaps_2024.csv")
d = SenadoClient.parse_csv(raw.decode("latin-1", errors="replace"), 2024)
c = Counter(x.cod_documento for x in d)
print("linhas", len(d), "cod_documento unicos", len(c), "repetidos", sum(1 for v in c.values() if v > 1))
c2 = Counter(x.hash_unico() for x in d)
print("hashes unicos", len(c2), "colisoes", sum(v - 1 for v in c2.values() if v > 1))
