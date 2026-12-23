"""Perfil do parlamentar com histórico detalhado de notas fiscais."""
from __future__ import annotations

import html
from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.api.categorias import cor_categoria
from src.audit import regras as R
from src.ui import theme
from src.ui.widgets.common import Avatar, Badge, Card, CategoryBar, HLine
from src.ui.widgets.filters import PeriodoSelector
from src.ui.widgets.table import Column, DataTable
from src.utils.export import exportar
from src.utils.formatting import brl, format_int
from src.utils.text import format_date_br, parse_date


def _mes_chave(valor) -> str:
    texto = str(valor or "")
    return texto[:7] if len(texto) >= 7 else ""


def _mes_rotulo(chave: str) -> str:
    if len(chave) == 7 and chave[4] == "-":
        return f"{chave[5:7]}/{chave[:4]}"
    return chave or "—"


def _brl_ou_traco(valor) -> str:
    return brl(valor) if valor not in (None, "") else "—"


def _resumo_executivo(
    dados: dict,
    indicios: list[dict],
    despesas: list[dict],
    fornecedores: list[dict],
) -> str:
    total = sum(float(d.get("valor_liquido") or 0) for d in despesas)
    face = sum(
        float(
            d.get("valor_documento")
            or float(d.get("valor_liquido") or 0) + float(d.get("valor_glosa") or 0)
        )
        for d in despesas
    )
    glosa = sum(float(d.get("valor_glosa") or 0) for d in despesas)
    percentual = f"{glosa / face:.1%}" if face else "—"
    por_severidade = {
        sev: sum(1 for item in indicios if item.get("severidade") == sev)
        for sev in R.SEVERIDADES
    }
    com_cnpj = {str(d.get("cnpj_cpf_fornecedor") or "") for d in despesas}
    com_cnpj.discard("")
    partes = [
        "<h2>Sumário executivo</h2>",
        "<table border='1' cellpadding='4' cellspacing='0' "
        "style='border-collapse:collapse;font-size:10px;'>",
        "<tr><th>Notas</th><th>Restituído</th><th>Valor de face</th>"
        "<th>Glosa</th><th>% glosado</th><th>Indícios</th>"
        "<th>Fornecedores com CNPJ</th></tr>",
        "<tr>",
        f"<td>{format_int(len(despesas))}</td>",
        f"<td>{brl(total)}</td>",
        f"<td>{brl(face)}</td>",
        f"<td>{brl(glosa)}</td>",
        f"<td>{percentual}</td>",
        f"<td>{format_int(len(indicios))}</td>",
        f"<td>{format_int(len(com_cnpj))}</td>",
        "</tr></table>",
        "<p><b>Indícios por severidade:</b> "
        f"alta {por_severidade.get('alta', 0)} · "
        f"média {por_severidade.get('media', 0)} · "
        f"baixa {por_severidade.get('baixa', 0)}.</p>",
    ]
    regras = R.resumo_por_regra(indicios)[:6]
    if regras:
        partes.append("<p><b>Regras mais acionadas:</b> ")
        partes.append(
            " · ".join(
                f"{html.escape(str(linha.get('regra_titulo')))} "
                f"({int(linha.get('total') or 0)})"
                for linha in regras
            )
        )
        partes.append(".</p>")
    if fornecedores:
        principais = sorted(
            fornecedores, key=lambda item: -float(item.get("total") or 0)
        )[:5]
        partes.append("<p><b>Maiores fornecedores por valor:</b> ")
        partes.append(
            " · ".join(
                f"{html.escape(str(item.get('fornecedor') or '—'))} "
                f"({brl(item.get('total') or 0)})"
                for item in principais
            )
        )
        partes.append(".</p>")
    return "".join(partes)


def _tabela_fornecedores(fornecedores: list[dict]) -> str:
    if not fornecedores:
        return ""
    partes = [
        "<h2>Fornecedores prioritários</h2>",
        "<p>A pontuação ordena a conferência; não é acusação. Cada fator "
        "abaixo é um motivo para pedir documento ou justificativa.</p>",
        "<table border='1' cellpadding='4' cellspacing='0' "
        "style='border-collapse:collapse;font-size:9px;'>",
        "<tr><th>Fornecedor</th><th>CNPJ</th><th>Notas</th><th>Total</th>"
        "<th>Situação</th><th>Prioridade</th><th>Fatores</th></tr>",
    ]
    for item in fornecedores[:12]:
        fatores = " · ".join(
            html.escape(str(fator.get("rotulo") or ""))
            for fator in (item.get("fatores") or [])[:4]
        )
        partes.append(
            "<tr>"
            f"<td>{html.escape(str(item.get('fornecedor') or '—'))}</td>"
            f"<td>{html.escape(str(item.get('cnpj_fmt') or '—'))}</td>"
            f"<td>{format_int(item.get('notas') or 0)}</td>"
            f"<td>{brl(item.get('total') or 0)}</td>"
            f"<td>{html.escape(str(item.get('situacao') or '—'))}</td>"
            f"<td><b>{int(item.get('score') or 0)}</b> · "
            f"{html.escape(str(item.get('nivel') or ''))}</td>"
            f"<td>{fatores or '—'}</td>"
            "</tr>"
        )
    partes.append("</table>")
    return "".join(partes)


def _linha_do_tempo(despesas: list[dict]) -> str:
    meses: dict[str, dict[str, float]] = {}
    for despesa in despesas:
        chave = _mes_chave(despesa.get("data_documento"))
        if not chave:
            continue
        item = meses.setdefault(chave, {"notas": 0.0, "total": 0.0, "glosa": 0.0})
        item["notas"] += 1
        item["total"] += float(despesa.get("valor_liquido") or 0)
        item["glosa"] += float(despesa.get("valor_glosa") or 0)
    if not meses:
        return ""
    chaves = sorted(meses)[-18:]
    partes = [
        "<h2>Linha do tempo do recorte</h2>",
        "<table border='1' cellpadding='4' cellspacing='0' "
        "style='border-collapse:collapse;font-size:9px;'>",
        "<tr><th>Mês</th><th>Notas</th><th>Restituído</th><th>Glosa</th></tr>",
    ]
    for chave in chaves:
        item = meses[chave]
        partes.append(
            "<tr>"
            f"<td>{_mes_rotulo(chave)}</td>"
            f"<td>{format_int(item['notas'])}</td>"
            f"<td>{brl(item['total'])}</td>"
            f"<td>{brl(item['glosa'])}</td>"
            "</tr>"
        )
    partes.append("</table>")
    return "".join(partes)


def _cobertura_e_limitacoes(despesas: list[dict], indicios: list[dict]) -> str:
    cnpjs = {
        str(d.get("cnpj_cpf_fornecedor") or "")
        for d in despesas
        if d.get("cnpj_cpf_fornecedor")
    }
    com_situacao = {
        str(d.get("cnpj_cpf_fornecedor"))
        for d in despesas
        if d.get("cnpj_cpf_fornecedor") and d.get("fornecedor_situacao")
    }
    com_abertura = {
        str(d.get("cnpj_cpf_fornecedor"))
        for d in despesas
        if d.get("cnpj_cpf_fornecedor") and d.get("fornecedor_abertura")
    }
    informadas = sum(1 for d in despesas if d.get("valor_glosa") is not None)
    com_indicio = sum(1 for d in despesas if d.get("tem_indicio"))
    fontes = sorted({str(d.get("fonte") or "") for d in despesas if d.get("fonte")})
    senado = "senado" in fontes
    sancoes = sum(
        1 for item in indicios if item.get("regra") == "fornecedor_sancionado"
    )
    socios_sancionados = sum(
        1 for item in indicios if item.get("regra") == "socio_sancionado"
    )
    partes = [
        "<h2>Cobertura e limitações</h2>",
        "<ul>",
        f"<li>{format_int(len(despesas))} nota(s); {format_int(com_indicio)} "
        "com algum indício automatizado.</li>",
        f"<li>CNPJ com cadastro enriquecido: {format_int(len(com_situacao))} "
        f"de {format_int(len(cnpjs))} com situação; "
        f"{format_int(len(com_abertura))} com data de abertura.</li>",
        f"<li>Glosa informada em {format_int(informadas)} de "
        f"{format_int(len(despesas))} nota(s). "
        + (
            "O Senado não publica glosa; glosa não informada não é glosa zero."
            if senado
            else "A ausência de glosa informada não é prova de que não houve glosa."
        )
        + "</li>",
        f"<li>Sanções públicas: {format_int(sancoes)} fornecedor(es) e "
        f"{format_int(socios_sancionados)} sócio(s) com nome em cadastro de "
        "sanções. A comparação de sócio usa apenas o nome; homônimo é possível.</li>",
        "<li>O enriquecimento do CNPJ é um retrato do momento da consulta: a "
        "situação cadastral pode ter mudado depois das notas.</li>",
        "<li>Indício automatizado não é prova. A ausência de indício também não "
        "confirma regularidade.</li>",
        "</ul>",
    ]
    return "".join(partes)


_CHECKLIST = (
    "Conferir se a nota fiscal existe e foi emitida pelo fornecedor identificado.",
    "Conferir número, data, valor de face e valor efetivamente restituído.",
    "Conferir se o serviço foi prestado e guarda relação com a atividade parlamentar.",
    "Conferir autorização e justificativa de viagem, quando houver passagem ou hospedagem.",
    "Conferir a situação cadastral do fornecedor e as sanções na data do fato.",
    "Conferir vínculos societários e possíveis homônimos antes de qualquer conclusão.",
    "Registrar a conferência, o responsável e a conclusão no sistema.",
)


def html_dossie(
    dados: dict,
    indicios: list[dict],
    despesas: list[dict],
    periodo: str = "",
) -> str:
    """Monta o HTML do dossiê em PDF de um parlamentar.

    Função pura (sem Qt) para poder ser testada. A lista de partes usa outro
    nome para não sombrear o módulo :mod:`html`.
    """
    from src.audit.fornecedor_score import ranking_fornecedores

    fornecedores = ranking_fornecedores(despesas, indicios, limite=0)
    partes = [
        "<h1>Dossiê — "
        + html.escape(str(dados.get("nome") or "Parlamentar"))
        + "</h1>",
        "<p><b>Partido/UF:</b> "
        f"{html.escape(str(dados.get('partido') or ''))}/"
        f"{html.escape(str(dados.get('uf') or ''))} · "
        f"<b>Cargo:</b> {html.escape(str(dados.get('cargo') or ''))}</p>",
        f"<p><b>Período:</b> {html.escape(str(periodo))} · "
        f"<b>Notas:</b> {len(despesas)} · "
        "<b>Total restituído:</b> "
        f"{brl(sum(float(d.get('valor_liquido') or 0) for d in despesas))}</p>",
        _resumo_executivo(dados, indicios, despesas, fornecedores),
        _tabela_fornecedores(fornecedores),
        _linha_do_tempo(despesas),
        "<h2>Indícios da auditoria</h2>",
    ]
    if not indicios:
        partes.append("<p>Nenhum indício registrado para o recorte.</p>")
    else:
        for item in indicios:
            titulo = item.get("regra_titulo") or item.get("regra")
            selo = item.get("confianca_rotulo")
            detalhe = f" · {selo}" if selo else ""
            partes.append(
                f"<p><b>{html.escape(str(titulo))}</b> "
                f"({html.escape(str(item.get('severidade') or ''))}"
                f"{html.escape(detalhe)}) — "
                f"{html.escape(str(item.get('evidencia') or ''))}</p>"
            )

    partes.append("<h2>Notas com indício</h2>")
    com_indicio = [d for d in despesas if d.get("tem_indicio")]
    if not com_indicio:
        partes.append("<p>Nenhuma nota com indício no recorte.</p>")
    else:
        partes.append(
            "<table border='1' cellpadding='4' cellspacing='0' "
            "style='border-collapse:collapse;font-size:10px;'>"
        )
        partes.append(
            "<tr><th>Data</th><th>Categoria</th><th>Fornecedor</th>"
            "<th>Documento</th><th>Face</th><th>Restituído</th>"
            "<th>Glosa</th><th>Indício</th></tr>"
        )
        for despesa in com_indicio:
            partes.append(
                "<tr>"
                f"<td>{html.escape(str(despesa.get('data_documento') or ''))}</td>"
                f"<td>{html.escape(str(despesa.get('categoria') or ''))}</td>"
                f"<td>{html.escape(str(despesa.get('fornecedor') or ''))}</td>"
                f"<td>{html.escape(str(despesa.get('documento') or ''))}</td>"
                f"<td>{brl(despesa.get('valor_documento'))}</td>"
                f"<td>{brl(despesa.get('valor_liquido'))}</td>"
                f"<td>{despesa.get('valor_glosa_fmt') or '—'}</td>"
                f"<td>{html.escape(str(despesa.get('indicio_resumo') or ''))}</td>"
                "</tr>"
            )
        partes.append("</table>")

    if indicios:
        partes.append("<h2>Regras acionadas no recorte</h2><ul>")
        for linha in R.resumo_por_regra(indicios):
            partes.append(
                f"<li>{html.escape(str(linha.get('regra_titulo')))}: "
                f"{int(linha.get('total') or 0)}</li>"
            )
        partes.append("</ul>")

    partes.append(_cobertura_e_limitacoes(despesas, indicios))
    partes.append("<h2>Checklist de conferência</h2><ol>")
    for item in _CHECKLIST:
        partes.append(f"<li>{html.escape(item)}</li>")
    partes.append("</ol>")

    partes.append(
        "<p style='font-size:9px;color:#555;'>Indício automatizado não é prova "
        "de irregularidade. Glosa não informada ≠ glosa zero.</p>"
    )
    return "".join(partes)


class ProfileDialog(QDialog):
    def __init__(
        self,
        repo,
        parlamentar_id: int,
        parent: QWidget | None = None,
        *,
        ano=None,
        mes=None,
        indicios=None,
        despesa_id=None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.parlamentar_id = int(parlamentar_id)
        self.dados = {}
        self._selecionado: dict | None = None
        self._indicios = [
            dict(item) for item in (indicios or []) if isinstance(item, dict)
        ]
        # Indícios recebidos da Auditoria valem para o recorte com que o perfil
        # foi aberto. Se o usuário trocar o período, a análise é refeita.
        self._indicios_recebidos = list(self._indicios)
        self._chave_recebida = (
            int(ano) if ano else None,
            int(mes) if mes else None,
        )
        self._indicios_cache: dict[tuple[int | None, int | None], list[dict]] = {}
        self._mapa_indicios: dict[int, dict] = {}
        self._despesas: list[dict] = []
        self._despesa_inicial = int(despesa_id) if despesa_id else None
        self.setWindowTitle("Perfil do parlamentar")
        self.resize(1120, 800)
        self.setMinimumSize(900, 640)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        self._ano_inicial = ano
        self._mes_inicial = mes
        self._construir()
        self._carregar()
        if ano:
            self.periodo.definir(ano, mes)
        self.refresh()

    # ---------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 22, 24, 22)
        raiz.setSpacing(14)

        # ------------------------------------------------------- cabeçalho
        cabecalho = Card(padding=18)
        linha = QHBoxLayout()
        linha.setSpacing(16)

        self.avatar = Avatar(82, "")
        linha.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(5)
        self.nome_label = QLabel("—")
        self.nome_label.setStyleSheet("font-size: 22px; font-weight: 800;")
        info.addWidget(self.nome_label)

        pills = QHBoxLayout()
        pills.setSpacing(8)
        self.badge_cargo = Badge("—", theme.ACCENT)
        self.badge_partido = Badge("—", theme.BLUE)
        self.badge_uf = Badge("—", theme.PURPLE)
        pills.addWidget(self.badge_cargo)
        pills.addWidget(self.badge_partido)
        pills.addWidget(self.badge_uf)
        pills.addStretch(1)
        info.addLayout(pills)

        self.email_label = QLabel("")
        self.email_label.setObjectName("muted")
        self.email_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(self.email_label)

        self.periodo = PeriodoSelector(self)
        self.periodo.alterado.connect(self.refresh)
        info.addWidget(self.periodo)
        linha.addLayout(info, 1)

        acoes = QVBoxLayout()
        acoes.setSpacing(8)
        btn_fechar = QPushButton("Fechar")
        btn_fechar.setProperty("variant", "ghost")
        btn_fechar.clicked.connect(self.accept)
        acoes.addWidget(btn_fechar)
        self.btn_exportar = QPushButton("Exportar histórico")
        self.btn_exportar.clicked.connect(self.exportar)
        acoes.addWidget(self.btn_exportar)

        self.btn_dossie = QPushButton("Exportar dossiê (PDF)")
        self.btn_dossie.setProperty("variant", "ghost")
        self.btn_dossie.clicked.connect(self.exportar_dossie)
        acoes.addWidget(self.btn_dossie)
        acoes.addStretch(1)
        linha.addLayout(acoes, 0)
        cabecalho.body.addLayout(linha)

        cabecalho.body.addWidget(HLine())

        stats = QHBoxLayout()
        stats.setSpacing(24)
        self.stat_total = self._stat("TOTAL RESTITUÍDO", "R$ 0,00", stats)
        self.stat_notas = self._stat("NOTAS FISCAIS", "0", stats)
        self.stat_media = self._stat("MÉDIA POR NOTA", "R$ 0,00", stats)
        self.stat_glosa = self._stat("GLOSADO", "R$ 0,00", stats)
        self.stat_glosa.setToolTip(
            "Valor da nota não aceito na conferência e, portanto, não "
            "restituído. O Senado não publica esse campo."
        )
        self.stat_periodo = self._stat("PERÍODO", "—", stats)
        cabecalho.body.addLayout(stats)
        raiz.addWidget(cabecalho)

        # ---------------------------------------------------------- corpo
        corpo = QHBoxLayout()
        corpo.setSpacing(14)

        card_tabela = Card(padding=6)
        topo_tabela = QVBoxLayout()
        topo_tabela.setContentsMargins(12, 8, 12, 0)
        topo_tabela.setSpacing(6)
        linha_titulo = QHBoxLayout()
        linha_titulo.setSpacing(10)
        titulo = QLabel("Histórico de notas fiscais")
        titulo.setObjectName("sectionTitle")
        linha_titulo.addWidget(titulo)
        linha_titulo.addStretch(1)
        self.chk_indicio = QCheckBox("Somente notas com indício")
        self.chk_indicio.setToolTip(
            "Mostra apenas as notas envolvidas em indícios da auditoria automática."
        )
        self.chk_indicio.setVisible(False)
        self.chk_indicio.toggled.connect(self._aplicar_filtro)
        linha_titulo.addWidget(self.chk_indicio)
        topo_tabela.addLayout(linha_titulo)

        linha_acoes = QGridLayout()
        linha_acoes.setHorizontalSpacing(6)
        linha_acoes.setVerticalSpacing(6)
        self.btn_nota = QPushButton("Abrir nota fiscal")
        self.btn_nota.setProperty("variant", "ghost")
        self.btn_nota.setEnabled(False)
        self.btn_nota.setFixedHeight(30)
        self.btn_nota.setStyleSheet("padding: 2px 10px; font-size: 11px;")
        self.btn_nota.clicked.connect(self.abrir_nota)
        linha_acoes.addWidget(self.btn_nota, 0, 0)

        self.btn_rastrear = QPushButton("Rastrear na web")
        self.btn_rastrear.setProperty("variant", "ghost")
        self.btn_rastrear.setEnabled(False)
        self.btn_rastrear.setFixedHeight(30)
        self.btn_rastrear.setStyleSheet("padding: 2px 10px; font-size: 11px;")
        self.btn_rastrear.setToolTip(
            "Abre um roteiro de buscas e a conferência cadastral do fornecedor."
        )
        self.btn_rastrear.clicked.connect(self.abrir_rastreio)
        linha_acoes.addWidget(self.btn_rastrear, 0, 1)

        self.btn_rede = QPushButton("Rede de vínculos")
        self.btn_rede.setProperty("variant", "ghost")
        self.btn_rede.setFixedHeight(30)
        self.btn_rede.setStyleSheet("padding: 2px 10px; font-size: 11px;")
        self.btn_rede.setToolTip(
            "Gera um grafo interativo (HTML) dos vínculos entre fornecedores, "
            "sócios, endereços e contatos."
        )
        self.btn_rede.clicked.connect(self.abrir_rede_vinculos)
        linha_acoes.addWidget(self.btn_rede, 0, 2)

        self.btn_precos = QPushButton("Preços públicos")
        self.btn_precos.setProperty("variant", "ghost")
        self.btn_precos.setFixedHeight(30)
        self.btn_precos.setStyleSheet("padding: 2px 10px; font-size: 11px;")
        self.btn_precos.setToolTip(
            "Consulta as medianas de preços praticados no Compras.gov.br e "
            "calcula a quantidade implícita da nota selecionada."
        )
        self.btn_precos.clicked.connect(self.abrir_precos)
        linha_acoes.addWidget(self.btn_precos, 1, 0)

        self.btn_conferencia = QPushButton("Conferência")
        self.btn_conferencia.setProperty("variant", "ghost")
        self.btn_conferencia.setFixedHeight(30)
        self.btn_conferencia.setStyleSheet("padding: 2px 10px; font-size: 11px;")
        self.btn_conferencia.setToolTip("Registra o status de conferência desta nota.")
        self.btn_conferencia.clicked.connect(self.abrir_conferencia)
        linha_acoes.addWidget(self.btn_conferencia, 1, 1)
        linha_acoes.setColumnStretch(3, 1)
        topo_tabela.addLayout(linha_acoes)
        card_tabela.body.addLayout(topo_tabela)

        dica = QLabel(
            "Duplo clique em uma linha para abrir o documento oficial (quando "
            "disponível). FACE é o total da nota, RESTITUÍDO é o valor pago e "
            "GLOSA é o trecho não aceito na conferência (— = não informada; "
            "R$ 0,00 = informada sem glosa). "
            "Notas de passagem mostram passageiro, trecho e data do voo no "
            "painel abaixo da tabela. Notas com fundo destacado têm indícios "
            "automáticos — indício não é prova."
        )
        dica.setObjectName("dim")
        dica.setContentsMargins(12, 0, 12, 0)
        dica.setWordWrap(True)
        card_tabela.body.addWidget(dica)

        self.resumo_indicios = QLabel("")
        self.resumo_indicios.setObjectName("dim")
        self.resumo_indicios.setContentsMargins(12, 0, 12, 0)
        self.resumo_indicios.setWordWrap(True)
        self.resumo_indicios.setVisible(False)
        card_tabela.body.addWidget(self.resumo_indicios)

        colunas = [
            Column("data_documento", "DATA", largura=92, formato=format_date_br),
            Column("categoria", "CATEGORIA", largura=180),
            Column(
                "indicio_resumo",
                "INDÍCIO",
                largura=124,
                cor_chave="severidade_cor",
                dica="indicio_regras",
            ),
            Column("fornecedor", "FORNECEDOR", esticar=True, tipo="texto_duplo", subtitulo="cnpj"),
            Column("documento", "DOCUMENTO", largura=84),
            Column("valor_documento", "FACE", largura=100, alinhamento=Qt.AlignmentFlag.AlignRight, tipo="dinheiro"),
            Column("valor_liquido", "RESTITUÍDO", largura=112, alinhamento=Qt.AlignmentFlag.AlignRight, tipo="dinheiro"),
            Column(
                "valor_glosa_fmt",
                "GLOSA",
                largura=96,
                alinhamento=Qt.AlignmentFlag.AlignRight,
            ),
            Column("risco_ml", "RISCO", largura=64, alinhamento=Qt.AlignmentFlag.AlignCenter),
        ]
        self._coluna_indicio = 2
        self.tabela = DataTable(colunas, altura=48)
        self.tabela.setColumnHidden(self._coluna_indicio, True)
        self.tabela.linha_clicada.connect(self._selecionar)
        self.tabela.linha_duplo_clique.connect(self._duplo_clique)
        card_tabela.body.addWidget(self.tabela, 1)

        self.voo_card = Card(soft=True, padding=12)
        self.voo_card.setVisible(False)
        titulo_voo = QLabel("Detalhes do voo")
        titulo_voo.setObjectName("sectionTitle")
        self.voo_card.body.addWidget(titulo_voo)
        self.voo_info = QLabel("")
        self.voo_info.setWordWrap(True)
        self.voo_info.setTextFormat(Qt.TextFormat.RichText)
        self.voo_info.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.voo_info.setOpenExternalLinks(True)
        self.voo_card.body.addWidget(self.voo_info)
        card_tabela.body.addWidget(self.voo_card)

        self.indicios_card = Card(soft=True, padding=12)
        self.indicios_card.setVisible(False)
        titulo_ind = QLabel("Indícios desta nota")
        titulo_ind.setObjectName("sectionTitle")
        self.indicios_card.body.addWidget(titulo_ind)
        self.indicios_info = QLabel("")
        self.indicios_info.setWordWrap(True)
        self.indicios_info.setTextFormat(Qt.TextFormat.RichText)
        self.indicios_info.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.indicios_info.setOpenExternalLinks(True)
        self.indicios_card.body.addWidget(self.indicios_info)
        card_tabela.body.addWidget(self.indicios_card)
        corpo.addWidget(card_tabela, 67)

        card_resumo = Card()
        t = QLabel("Resumo por categoria")
        t.setObjectName("sectionTitle")
        card_resumo.body.addWidget(t)
        self.resumo_sub = QLabel("")
        self.resumo_sub.setObjectName("dim")
        self.resumo_sub.setWordWrap(True)
        card_resumo.body.addWidget(self.resumo_sub)

        titulo_forn = QLabel("Fornecedores prioritários")
        titulo_forn.setObjectName("sectionTitle")
        card_resumo.body.addWidget(titulo_forn)
        self.forn_sub = QLabel("")
        self.forn_sub.setObjectName("dim")
        self.forn_sub.setWordWrap(True)
        card_resumo.body.addWidget(self.forn_sub)
        self.forn_host = QWidget()
        self.forn_layout = QVBoxLayout(self.forn_host)
        self.forn_layout.setContentsMargins(0, 0, 4, 0)
        self.forn_layout.setSpacing(8)
        card_resumo.body.addWidget(self.forn_host)
        card_resumo.body.addWidget(HLine())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent; border: none;")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cat_host = QWidget()
        self.cat_layout = QVBoxLayout(self.cat_host)
        self.cat_layout.setContentsMargins(0, 0, 4, 0)
        self.cat_layout.setSpacing(2)
        scroll.setWidget(self.cat_host)
        card_resumo.body.addWidget(scroll, 1)

        self.info_fonte = QLabel("")
        self.info_fonte.setObjectName("dim")
        self.info_fonte.setWordWrap(True)
        card_resumo.body.addWidget(self.info_fonte)
        corpo.addWidget(card_resumo, 33)

        raiz.addLayout(corpo, 1)

    def _stat(self, rotulo: str, valor: str, destino: QHBoxLayout) -> QLabel:
        bloco = QVBoxLayout()
        bloco.setSpacing(2)
        lbl = QLabel(rotulo)
        lbl.setObjectName("statLabel")
        bloco.addWidget(lbl)
        val = QLabel(valor)
        val.setStyleSheet("font-size: 16px; font-weight: 800;")
        bloco.addWidget(val)
        destino.addLayout(bloco, 1)
        return val

    # ------------------------------------------------------------- dados
    def _carregar(self) -> None:
        try:
            self.dados = self.repo.parlamentar(self.parlamentar_id) or {}
            anos = self.repo.anos_disponiveis()
        except Exception:
            self.dados, anos = {}, []
        nome = self.dados.get("nome") or "Parlamentar"
        self.nome_label.setText(nome)
        self.avatar.definir_nome(nome)
        self.avatar.carregar_foto(self.dados.get("url_foto"))
        self.badge_cargo.setText(self.dados.get("cargo") or "—")
        self.badge_partido.setText(self.dados.get("partido") or "S/ partido")
        self.badge_uf.setText(self.dados.get("uf") or "—")
        self.email_label.setText(self.dados.get("email") or "E-mail não informado")
        if anos:
            self.periodo.popular_anos(anos, anos[0])
        else:
            self.periodo.popular_anos([], None, ano_atual_se_vazio=False)
        self.info_fonte.setText(
            "Fonte oficial: "
            + ("Câmara dos Deputados (CEAP)" if self.dados.get("fonte") == "camara" else "Senado Federal (CEAPS)")
        )

    def refresh(self) -> None:
        ano, mes = self.periodo.ano(), self.periodo.mes()
        try:
            resumo = self.repo.resumo_parlamentar(self.parlamentar_id, ano, mes)
            despesas = self.repo.despesas_parlamentar(self.parlamentar_id, ano, mes)
        except Exception:
            resumo, despesas = {}, []

        total = float(resumo.get("total") or 0)
        notas = int(resumo.get("notas") or 0)
        glosado = float(resumo.get("glosado") or 0)
        face = float(resumo.get("valor_documento") or (total + glosado))
        com_glosa = int(resumo.get("notas_com_glosa") or 0)
        informadas = int(resumo.get("notas_glosa_informada") or 0)
        self.stat_total.setText(brl(total))
        self.stat_notas.setText(format_int(notas))
        self.stat_media.setText(brl(total / notas if notas else 0))
        if informadas == 0 and notas > 0:
            self.stat_glosa.setText("não inf.")
        else:
            self.stat_glosa.setText(brl(glosado))
        primeira = parse_date(resumo.get("primeira"))
        ultima = parse_date(resumo.get("ultima"))
        if primeira and ultima:
            texto = f"{primeira.strftime('%m/%Y')} – {ultima.strftime('%m/%Y')}"
        else:
            texto = "—"
        self.stat_periodo.setText(texto)

        for linha in despesas:
            linha["cnpj"] = linha.get("cnpj_cpf_fornecedor")
            linha["valor_documento"] = float(
                linha.get("valor_documento")
                or float(linha.get("valor_liquido") or 0)
                + float(linha.get("valor_glosa") or 0)
            )
            linha["valor_liquido"] = float(linha.get("valor_liquido") or 0)
            glosa_nota = linha.get("valor_glosa")
            if glosa_nota in (None, ""):
                linha["valor_glosa_fmt"] = "—"
            else:
                linha["valor_glosa_fmt"] = brl(glosa_nota)
        self._despesas = list(despesas)
        self._aplicar_indicios(ano, mes)
        self._montar_fornecedores()
        try:
            from src.audit.scoring import anomalia_notas

            self._anomalias = anomalia_notas(despesas, self._indicios or [])
        except Exception:  # noqa: BLE001
            self._anomalias = {}
        for linha in self._despesas:
            valor = self._anomalias.get(linha.get("id"))
            if valor is None:
                valor = self._anomalias.get(linha.get("despesa_id"))
            linha["risco_ml"] = f"{valor:.0f}" if isinstance(valor, (int, float)) else "—"
        self._aplicar_filtro()
        if glosado > 0:
            detalhe = (
                f"glosa de {brl(glosado)} em {format_int(com_glosa)} nota(s) "
                f"de {brl(face)} em valor de face"
            )
        elif informadas == 0 and notas > 0:
            if self.dados.get("fonte") == "senado":
                detalhe = (
                    "o Senado publica só o valor reembolsado; glosa não informada "
                    "em nenhuma das notas"
                )
            else:
                detalhe = (
                    f"glosa não informada pela fonte em nenhuma das "
                    f"{format_int(notas)} nota(s) de {brl(face)} em valor de face"
                )
        elif com_glosa == 0:
            detalhe = (
                f"nenhuma glosa registrada nas {format_int(notas)} nota(s) "
                f"de {brl(face)} em valor de face"
            )
        else:
            detalhe = f"glosa não informada em {format_int(notas - informadas)} nota(s)"
        self.resumo_sub.setText(
            f"{format_int(notas)} notas · {self.periodo.rotulo()} · {detalhe}"
        )
        self._montar_categorias(resumo.get("categorias") or [], total)

    def _obter_indicios(self, ano, mes) -> list[dict]:
        """Indícios do recorte exibido.

        Usa o relatório recebido da Auditoria quando o recorte é o mesmo com
        que o perfil foi aberto; caso contrário, refaz a análise só deste
        parlamentar. O resultado sempre volta para ``self._indicios``, porque
        o dossiê, o rastreio e a conferência leem esse atributo.
        """
        chave = (int(ano) if ano else None, int(mes) if mes else None)
        if chave in self._indicios_cache:
            achados = self._indicios_cache[chave]
        elif self._indicios_recebidos and chave == self._chave_recebida:
            achados = self._indicios_recebidos
            self._indicios_cache[chave] = achados
        else:
            try:
                relatorio = self.repo.auditar(
                    ano=chave[0], mes=chave[1], parlamentar_id=self.parlamentar_id
                )
                achados = list(relatorio.get("indicios") or [])
            except Exception:  # noqa: BLE001
                achados = []
            self._indicios_cache[chave] = achados
        self._indicios = achados
        return achados

    def _aplicar_indicios(self, ano, mes) -> None:
        indicios = self._obter_indicios(ano, mes)
        self._mapa_indicios = (
            R.destacar_despesas(self._despesas, indicios) if self._despesas else {}
        )
        for linha in self._despesas:
            try:
                chave = int(linha.get("id"))
            except (TypeError, ValueError):
                chave = None
            destaque = self._mapa_indicios.get(chave) if chave else None
            if destaque:
                linha["tem_indicio"] = True
                linha["indicio_resumo"] = destaque["indicio_resumo"]
                linha["indicio_regras"] = destaque["regras_texto"]
                linha["severidade_cor"] = destaque["severidade_cor"]
                linha["_fundo"] = destaque["fundo"]
            else:
                linha["tem_indicio"] = False
                linha["indicio_resumo"] = "—"
                linha["indicio_regras"] = ""
                linha.pop("severidade_cor", None)
                linha.pop("_fundo", None)

        total = len(self._mapa_indicios)
        visivel = bool(self._indicios) or total > 0
        self.chk_indicio.setVisible(visivel)
        self.resumo_indicios.setVisible(visivel)
        self.tabela.setColumnHidden(self._coluna_indicio, not visivel)
        if not visivel:
            if self.chk_indicio.isChecked():
                self.chk_indicio.blockSignals(True)
                self.chk_indicio.setChecked(False)
                self.chk_indicio.blockSignals(False)
            self.chk_indicio.setEnabled(False)
            return

        self.chk_indicio.setEnabled(total > 0)
        if total:
            valor = sum(
                float(linha.get("valor_liquido") or 0)
                for linha in self._despesas
                if linha.get("tem_indicio")
            )
            self.resumo_indicios.setText(
                f"{format_int(total)} de {format_int(len(self._despesas))} nota(s) "
                f"com indício de auditoria ({brl(valor)}). Use “Somente notas com "
                "indício” para isolá-las; passe o mouse na coluna INDÍCIO para ver "
                "as regras acionadas."
            )
        else:
            self.resumo_indicios.setText(
                "Nenhuma nota deste recorte está envolvida nos indícios analisados."
            )
            if self.chk_indicio.isChecked():
                self.chk_indicio.blockSignals(True)
                self.chk_indicio.setChecked(False)
                self.chk_indicio.blockSignals(False)

    def _aplicar_filtro(self, *_args) -> None:
        filtrar = self.chk_indicio.isChecked() and self.chk_indicio.isEnabled()
        linhas = (
            [linha for linha in self._despesas if linha.get("tem_indicio")]
            if filtrar
            else list(self._despesas)
        )
        self.tabela.set_rows(linhas)
        self._selecionado = None
        self.btn_nota.setEnabled(False)
        self.btn_rastrear.setEnabled(False)
        self.btn_conferencia.setEnabled(False)
        self._atualizar_detalhe_voo(None)
        self._atualizar_indicios_nota(None)
        self._selecionar_inicial()

    def _selecionar_inicial(self) -> None:
        """Na abertura pelo indício, ativa o filtro e seleciona a nota clicada."""
        if not self._despesa_inicial:
            return
        alvo = next(
            (
                linha
                for linha in self._despesas
                if str(linha.get("id")) == str(self._despesa_inicial)
            ),
            None,
        )
        if alvo is None:
            self._despesa_inicial = None
            return
        if alvo.get("tem_indicio") and not self.chk_indicio.isChecked():
            self.chk_indicio.blockSignals(True)
            self.chk_indicio.setChecked(True)
            self.chk_indicio.blockSignals(False)
            self.tabela.set_rows(
                [linha for linha in self._despesas if linha.get("tem_indicio")]
            )
        selecionada = self.tabela.selecionar_por("id", alvo.get("id"))
        if selecionada is not None:
            self._selecionado = selecionada
            self.btn_nota.setEnabled(bool(selecionada.get("url_documento")))
            self._atualizar_detalhe_voo(selecionada)
        self._despesa_inicial = None

    def _montar_fornecedores(self) -> None:
        """Ranking curto de fornecedores para orientar a conferência."""
        while self.forn_layout.count():
            item = self.forn_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        try:
            from src.audit.fornecedor_score import ranking_fornecedores, resumo_fatores

            ranking = ranking_fornecedores(self._despesas, self._indicios, limite=5)
        except Exception:  # noqa: BLE001
            ranking = []
        if not ranking:
            self.forn_sub.setText("Nenhum fornecedor com CNPJ no período.")
            self.forn_host.setVisible(False)
            return
        self.forn_host.setVisible(True)
        self.forn_sub.setText(
            "Pontuação de 0 a 100 para ordenar a conferência; não é acusação. "
            "Passe o mouse sobre um fornecedor para ver os fatores."
        )
        for posicao, item in enumerate(ranking, 1):
            bloco = QWidget()
            layout = QVBoxLayout(bloco)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(2)
            topo = QHBoxLayout()
            topo.setSpacing(6)
            nome = QLabel(f"{posicao}. {item.get('fornecedor') or '—'}")
            nome.setWordWrap(True)
            nome.setStyleSheet("font-weight: 700;")
            topo.addWidget(nome, 1)
            selo = Badge(
                f"{int(item.get('score') or 0)} · {item.get('nivel') or '—'}",
                str(item.get("cor") or theme.MUTED),
            )
            topo.addWidget(selo, 0, Qt.AlignmentFlag.AlignTop)
            layout.addLayout(topo)
            detalhe = QLabel(
                f"{format_int(item.get('notas') or 0)} nota(s) · "
                f"{brl(item.get('total') or 0)}"
            )
            detalhe.setObjectName("dim")
            detalhe.setWordWrap(True)
            layout.addWidget(detalhe)
            fatores = resumo_fatores(item, limite=2)
            if fatores:
                texto_fatores = QLabel(fatores)
                texto_fatores.setObjectName("dim")
                texto_fatores.setWordWrap(True)
                layout.addWidget(texto_fatores)
            dica = "\n".join(
                f"{fator.get('rotulo')}: +{fator.get('pontos')} ponto(s)"
                for fator in (item.get("fatores") or [])
            ) or "Sem fator de prioridade; conferir por amostragem."
            dica = (
                f"{item.get('fornecedor') or '—'} — prioridade "
                f"{item.get('score')} ({item.get('nivel')})\n{dica}\n"
                "A pontuação ordena a conferência e não afirma irregularidade."
            )
            for widget in bloco.findChildren(QLabel):
                widget.setToolTip(dica)
            bloco.setToolTip(dica)
            self.forn_layout.addWidget(bloco)
            if posicao < len(ranking):
                self.forn_layout.addWidget(HLine())

    def _montar_categorias(self, categorias: list[dict], total: float) -> None:
        while self.cat_layout.count():
            item = self.cat_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not categorias:
            vazio = QLabel("Sem despesas no período.")
            vazio.setObjectName("dim")
            self.cat_layout.addWidget(vazio)
            self.cat_layout.addStretch(1)
            return
        for item in categorias[:10]:
            nome = item.get("categoria") or "Outros"
            valor = float(item.get("total") or 0)
            bar = CategoryBar(nome, valor, total, cor_categoria(nome))
            self.cat_layout.addWidget(bar)
        self.cat_layout.addStretch(1)

    # ------------------------------------------------------------- ações
    def _selecionar(self, linha: dict) -> None:
        self._selecionado = linha
        tem_url = bool(linha.get("url_documento"))
        self.btn_nota.setEnabled(tem_url)
        self.btn_nota.setToolTip(
            ""
            if tem_url
            else "A fonte não publicou o documento oficial desta nota."
        )
        cnpj = linha.get("cnpj") or linha.get("cnpj_cpf_fornecedor")
        self.btn_rastrear.setEnabled(bool(cnpj or linha.get("fornecedor")))
        self.btn_conferencia.setEnabled(True)
        self._atualizar_detalhe_voo(linha)
        self._atualizar_indicios_nota(linha)

    def _duplo_clique(self, linha: dict) -> None:
        self._selecionar(linha)
        self.abrir_nota()

    @staticmethod
    def _tem_dados_voo(linha: dict) -> bool:
        if (linha.get("categoria") or "") == "Passagens Aéreas":
            return True
        return any(
            linha.get(campo)
            for campo in (
                "passageiro",
                "trecho",
                "localizador",
                "voo",
                "data_voo",
                "detalhe_voo",
            )
        )

    def _atualizar_detalhe_voo(self, linha: dict | None) -> None:
        """Mostra passageiro, trecho e data do voo da nota selecionada."""
        if not linha or not self._tem_dados_voo(linha):
            self.voo_card.setVisible(False)
            self.voo_info.clear()
            return

        partes: list[str] = []
        for rotulo, chave in (
            ("Passageiro", "passageiro"),
            ("Trecho", "trecho"),
            ("Voo", "voo"),
            ("Localizador", "localizador"),
        ):
            valor = linha.get(chave)
            if valor:
                partes.append(f"<b>{rotulo}:</b> {html.escape(str(valor))}")
        data_voo = parse_date(linha.get("data_voo"))
        if data_voo:
            partes.append(f"<b>Data do voo:</b> {data_voo.strftime('%d/%m/%Y')}")

        if not partes:
            detalhe = linha.get("detalhe_voo")
            if detalhe:
                partes.append(html.escape(str(detalhe)))
            else:
                partes.append(
                    "<span style='color:#94A3B8'>A fonte não publicou "
                    "passageiro, trecho nem data do voo para esta nota.</span>"
                )

        url = linha.get("url_documento")
        if url:
            seguro = html.escape(str(url), quote=True)
            partes.append(f"<a href='{seguro}'>Abrir documento oficial</a>")
        else:
            partes.append(
                "<span style='color:#94A3B8'>O documento oficial não foi "
                "publicado pela fonte para esta nota.</span>"
            )

        self.voo_info.setText("<br>".join(partes))
        self.voo_card.setVisible(True)

    def _atualizar_indicios_nota(self, linha: dict | None) -> None:
        if not linha:
            self.indicios_card.setVisible(False)
            return
        try:
            despesa_id = int(linha.get("id"))
        except (TypeError, ValueError):
            despesa_id = None
        itens = []
        destaque = self._mapa_indicios.get(despesa_id) if despesa_id else None
        if destaque and destaque.get("itens"):
            itens = destaque["itens"]
        else:
            alvo = despesa_id
            if alvo:
                for indicio in self._indicios:
                    ids = indicio.get("despesas_ids") or (
                        [indicio.get("despesa_id")] if indicio.get("despesa_id") else []
                    )
                    try:
                        ids = {int(x) for x in ids}
                    except (TypeError, ValueError):
                        ids = set()
                    if alvo in ids:
                        itens.append(
                            {
                                "titulo": indicio.get("regra_titulo")
                                or indicio.get("regra"),
                                "severidade": (
                                    indicio.get("severidade") or "baixa"
                                ).lower(),
                                "evidencia": indicio.get("evidencia"),
                                "confianca": indicio.get("confianca_rotulo"),
                            }
                        )
        if not itens:
            self.indicios_card.setVisible(False)
            return
        cores = {"alta": "#FF6B6B", "media": "#F5B546", "baixa": "#4C8DFF"}
        partes = []
        for item in itens:
            cor = cores.get(item.get("severidade"), "#8FA0B5")
            evidencia = item.get("evidencia") or ""
            selo = item.get("confianca")
            detalhe = f" · {selo}" if selo else ""
            partes.append(
                f"<b style='color:{cor}'>{item.get('titulo') or 'Indício'}</b> "
                f"({item.get('severidade')}{detalhe})<br>"
                f"<span style='color:#94A3B8'>{evidencia}</span>"
            )
        self.indicios_info.setText("<br><br>".join(partes))
        self.indicios_card.setVisible(True)

    def abrir_rastreio(self) -> None:
        linha = self._selecionado
        if not linha:
            return
        try:
            from src.ui.dialogs.rastreio import RastreioDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rastreamento", str(exc))
            return
        try:
            dialogo = RastreioDialog(
                self.repo, linha, self, indicios=self._indicios
            )
            dialogo.exec()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rastreamento", str(exc))

    def abrir_rede_vinculos(self) -> None:
        try:
            from src.audit.grafo import construir_grafo, exportar_html
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rede de vínculos", str(exc))
            return
        if not self._despesas:
            QMessageBox.information(self, "Rede de vínculos", "Não há despesas no período.")
            return
        cnpjs = list({str(d.get("cnpj") or d.get("cnpj_cpf_fornecedor") or "") for d in self._despesas})
        cnpjs = [c for c in cnpjs if c]
        cache = {}
        try:
            cache = self.repo.fornecedores_mapa(cnpjs)
        except Exception:  # noqa: BLE001
            cache = {}
        nos, arestas = construir_grafo(self._despesas, cache)
        if not nos:
            QMessageBox.information(self, "Rede de vínculos", "Não foi possível montar o grafo.")
            return
        import tempfile

        caminho = Path(tempfile.gettempdir()) / f"rede_vinculos_{self.parlamentar_id}.html"
        try:
            exportar_html(caminho, nos, arestas, titulo=f"Rede de vínculos — {self.dados.get('nome') or 'parlamentar'}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rede de vínculos", str(exc))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho)))

    def abrir_precos(self) -> None:
        try:
            from src.ui.dialogs.precos import PrecosDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Preços públicos", str(exc))
            return
        categoria = (self._selecionado or {}).get("categoria")
        try:
            dialogo = PrecosDialog(
                self.repo, self, categoria_foco=str(categoria or "") or None
            )
            dialogo.exec()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Preços públicos", str(exc))

    def abrir_conferencia(self) -> None:
        linha = self._selecionado
        if not linha:
            return
        try:
            despesa_id = int(linha.get("id"))
        except (TypeError, ValueError):
            despesa_id = None
        indicios_nota = []
        if despesa_id:
            for ind in self._indicios:
                ids = ind.get("despesas_ids") or ([ind.get("despesa_id")] if ind.get("despesa_id") else [])
                try:
                    ids = {int(x) for x in ids}
                except (TypeError, ValueError):
                    ids = set()
                if despesa_id in ids:
                    indicios_nota.append(ind)
        regras = [str(i.get("regra")) for i in indicios_nota if i.get("regra")]
        if not regras:
            regras = ["manual"]
        if len(regras) > 1:
            from PySide6.QtWidgets import QInputDialog

            escolha, ok = QInputDialog.getItem(
                self, "Conferência", "Regra:", regras, 0, False
            )
            if not ok:
                return
            regra = escolha
        else:
            regra = regras[0]
        ids_str = str(despesa_id) if despesa_id else None
        # status atual
        existentes = self.repo.conferencias_por_despesa(despesa_id) if despesa_id else []
        existente = next((c for c in existentes if c.get("regra") == regra), None)
        try:
            from src.ui.dialogs.conferencia import ConferenciaDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Conferência", str(exc))
            return
        dialogo = ConferenciaDialog(
            self.repo,
            parlamentar_id=self.parlamentar_id,
            regra=regra,
            despesas_ids=ids_str,
            status_atual=(existente or {}).get("status", "em_analise"),
            justificativa_atual=(existente or {}).get("justificativa", "") or "",
            responsavel_atual=(existente or {}).get("responsavel", "") or "",
            parent=self,
        )
        if dialogo.exec():
            QMessageBox.information(self, "Conferência", "Conferência registrada.")

    def abrir_nota(self) -> None:
        url = (self._selecionado or {}).get("url_documento")
        if not url:
            QMessageBox.information(
                self,
                "Documento indisponível",
                "Esta nota não tem link do comprovante publicado pela fonte.\n\n"
                "Quando a casa publica passageiro, trecho e data do voo, esses "
                "dados aparecem no painel “Detalhes do voo”. Se for uma despesa "
                "do Senado, sincronize novamente a fonte Senado para atualizar "
                "os links; alguns comprovantes também podem não ter sido "
                "digitalizados.",
            )
            return
        QDesktopServices.openUrl(QUrl(str(url)))

    def exportar_dossie(self) -> None:
        from PySide6.QtPrintSupport import QPrinter
        from PySide6.QtGui import QTextDocument

        nome = (self.dados.get("nome") or "parlamentar").split()[0].lower()
        caminho, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar dossiê",
            f"dossie_{nome}.pdf",
            "PDF (*.pdf)",
        )
        if not caminho:
            return
        if not caminho.lower().endswith(".pdf"):
            caminho += ".pdf"

        conteudo = html_dossie(
            self.dados,
            self._obter_indicios(self.periodo.ano(), self.periodo.mes()),
            self._despesas or [],
            self.periodo.rotulo(),
        )
        doc = QTextDocument()
        doc.setHtml(conteudo)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(caminho)
        doc.print_(printer)
        QMessageBox.information(self, "Dossiê", f"PDF salvo em:\n{caminho}")

    def exportar(self) -> None:
        if not self.tabela.rows:
            QMessageBox.information(self, "Exportar", "Não há despesas para exportar.")
            return
        nome = (self.dados.get("nome") or "parlamentar").split()[0].lower()
        caminho, filtro = QFileDialog.getSaveFileName(
            self,
            "Exportar histórico",
            f"despesas_{nome}.xlsx",
            "Planilha Excel (*.xlsx);;Arquivo CSV (*.csv)",
        )
        if not caminho:
            return
        if not caminho.lower().endswith((".xlsx", ".csv")):
            caminho += ".csv" if "CSV" in filtro else ".xlsx"
        colunas = [
            ("data", "Data"),
            ("ano", "Ano"),
            ("mes", "Mês"),
            ("categoria", "Categoria"),
            ("fornecedor", "Fornecedor"),
            ("cnpj", "CNPJ/CPF"),
            ("documento", "Documento"),
            ("valor_documento", "Valor de face (R$)"),
            ("valor_glosa", "Glosa (R$)"),
            ("valor_liquido", "Valor restituído (R$)"),
            ("url_documento", "URL do documento"),
            ("passageiro", "Passageiro"),
            ("trecho", "Trecho"),
            ("voo", "Voo"),
            ("localizador", "Localizador"),
            ("data_voo", "Data do voo"),
            ("detalhe_voo", "Detalhe do voo"),
        ]
        if self._indicios or self._mapa_indicios:
            colunas.extend(
                [
                    ("indicio_resumo", "Indício na auditoria"),
                    ("indicio_regras", "Regras do indício"),
                ]
            )
        try:
            destino = exportar(caminho, colunas, self.tabela.rows, titulo="Despesas")
            QMessageBox.information(self, "Exportação concluída", f"Arquivo salvo em:\n{destino}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Erro ao exportar", str(exc))
