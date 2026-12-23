"""DTOs compartilhados entre os conectores das duas casas legislativas."""
from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from decimal import Decimal

from src.utils.text import normalize_key, only_digits

FONTE_CAMARA = "camara"
FONTE_SENADO = "senado"
CARGO_DEPUTADO = "Deputado Federal"
CARGO_SENADOR = "Senador"


@dataclass(slots=True)
class ParlamentarDTO:
    fonte: str
    id_externo: str
    nome: str
    cargo: str
    partido: str | None = None
    uf: str | None = None
    url_foto: str | None = None
    email: str | None = None
    # Nome civil completo publicado pela casa; o nome de urna não basta para
    # conferir bilhetes aéreos abreviados (ex.: "LUIZ E DE Q C DA F ...").
    nome_civil: str | None = None
    ativo: bool = True


@dataclass(slots=True)
class DespesaDTO:
    fonte: str
    id_externo_parlamentar: str
    ano: int
    mes: int
    descricao_original: str
    fornecedor: str
    cnpj_cpf: str
    documento: str
    cod_documento: str
    data_documento: dt.date | None
    valor_documento: Decimal
    valor_liquido: Decimal
    valor_glosa: Decimal | None = None
    url_documento: str | None = None
    nome_parlamentar: str | None = None
    # Dados do bilhete publicados pela fonte (quando existirem). Ficam fora do
    # hash_unico: complementar o voo não pode duplicar a nota fiscal.
    passageiro: str | None = None
    trecho: str | None = None
    localizador: str | None = None
    voo: str | None = None
    data_voo: dt.date | None = None
    detalhe_voo: str | None = None

    def hash_unico(self) -> str:
        """Identidade estável da nota fiscal (evita duplicação no upsert).

        A glosa fica de fora de propósito: quando a Câmara revisa o valor
        glosado, a mesma nota deve ser **atualizada**, não duplicada.
        """
        partes = [
            self.fonte,
            self.id_externo_parlamentar or normalize_key(self.nome_parlamentar),
            str(self.ano),
            str(self.mes),
            self.cod_documento,
            self.documento,
            self.data_documento.isoformat() if self.data_documento else "",
            only_digits(self.cnpj_cpf),
            f"{self.valor_documento:.2f}",
            normalize_key(self.fornecedor),
            normalize_key(self.descricao_original),
        ]
        return hashlib.sha256("|".join(partes).encode("utf-8")).hexdigest()


@dataclass(slots=True)
class SyncStats:
    parlamentares: int = 0
    despesas_processadas: int = 0
    despesas_novas: int = 0
    despesas_atualizadas: int = 0
    erros: int = 0
    detalhes_erros: list[str] | None = None
    duracao_segundos: float = 0.0

    def registrar_erro(self, mensagem: str) -> None:
        self.erros += 1
        if self.detalhes_erros is None:
            self.detalhes_erros = []
        if len(self.detalhes_erros) < 50:
            self.detalhes_erros.append(mensagem)
