"""Diálogo de rastreio de uma nota fiscal em fontes públicas."""
from __future__ import annotations

import html

from PySide6.QtCore import QThread, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.config import Settings
from src.services.fornecedores import normalizar_cnpj
from src.services.portal_transparencia import (
    PortalTransparenciaClient,
    PortalTransparenciaError,
)
from src.services.rastreio import (
    Conferencia,
    Consulta,
    cnpj_da_nota,
    conferir_cadastro,
    consultas_por_grupo,
    indicios_da_nota,
    montar_consultas,
    nota_com_cadastro,
    texto_consultas,
)
from src.ui import theme
from src.ui.widgets.common import Card, HLine
from src.utils.formatting import brl, format_int
from src.utils.text import format_date_br, parse_date


class RastreioWorker(QThread):
    concluido = Signal(object)

    def __init__(self, nota: dict, total_recebido: float | None, parlamentar: str | None, parent=None) -> None:
        super().__init__(parent)
        self.nota = dict(nota)
        self.total_recebido = total_recebido
        self.parlamentar = parlamentar

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            resultado = conferir_cadastro(
                self.nota,
                total_recebido=self.total_recebido,
                parlamentar=self.parlamentar,
            )
        except Exception as exc:  # noqa: BLE001
            resultado = Conferencia(False, erro=str(exc))
        self.concluido.emit(resultado)


class SancoesWorker(QThread):
    concluido = Signal(object)

    def __init__(self, cnpj: str, api_key: str, parent=None) -> None:
        super().__init__(parent)
        self.cnpj = cnpj
        self.api_key = api_key

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            cliente = PortalTransparenciaClient(self.api_key, timeout=20)
            sancoes = cliente.consultar_sancoes(self.cnpj)
            self.concluido.emit(sancoes)
        except Exception as exc:  # noqa: BLE001
            self.concluido.emit(exc)


class RastreioDialog(QDialog):
    def __init__(self, repo, nota: dict, parent=None, *, indicios=None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.nota_original = dict(nota)
        self._indicios = list(indicios or [])
        self._indicios_nota = indicios_da_nota(nota, self._indicios)
        self._consultas = montar_consultas(nota)
        self._conferencia: Conferencia | None = None
        self._worker: RastreioWorker | None = None
        self._total_recebido: float | None = None
        self._parlamentar = str(nota.get("parlamentar") or "").strip() or None
        self.setWindowTitle("Rastrear nota na web")
        self.resize(1040, 820)
        self.setMinimumSize(900, 640)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        self._construir()
        self._preencher_dados()
        self._iniciar_conferencia()

    # ------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(20, 18, 20, 18)
        raiz.setSpacing(12)

        titulo = QLabel("Rastrear nota na web")
        titulo.setStyleSheet("font-size: 20px; font-weight: 800;")
        raiz.addWidget(titulo)
        sub = QLabel(
            "Roteiro de buscas e conferência cadastral do fornecedor. "
            "Indício automatizado não é prova de irregularidade."
        )
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        raiz.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        host = QWidget()
        self._host_layout = QVBoxLayout(host)
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        self._host_layout.setSpacing(12)
        scroll.setWidget(host)
        raiz.addWidget(scroll, 1)

        self._card_dados = Card(padding=14)
        self._host_layout.addWidget(self._card_dados)
        self._card_exposicao = Card(padding=14)
        self._host_layout.addWidget(self._card_exposicao)
        self._card_cadastro = Card(padding=14)
        self._host_layout.addWidget(self._card_cadastro)
        self._card_buscas = Card(padding=14)
        self._host_layout.addWidget(self._card_buscas)
        self._card_sancoes = Card(padding=14)
        self._host_layout.addWidget(self._card_sancoes)
        self._card_indicios = Card(padding=14)
        self._host_layout.addWidget(self._card_indicios)

        rodape = QHBoxLayout()
        self._status = QLabel("Consultando o cadastro público do CNPJ…")
        self._status.setObjectName("dim")
        self._status.setWordWrap(True)
        rodape.addWidget(self._status, 1)
        btn_reconsultar = QPushButton("Reconsultar")
        btn_reconsultar.setProperty("variant", "ghost")
        btn_reconsultar.clicked.connect(self._reconsultar)
        rodape.addWidget(btn_reconsultar)
        btn_fechar = QPushButton("Fechar")
        btn_fechar.setProperty("variant", "primary")
        btn_fechar.clicked.connect(self.accept)
        rodape.addWidget(btn_fechar)
        raiz.addLayout(rodape)

    def _preencher_dados(self) -> None:
        nota = self.nota_original
        self._card_dados.body.addWidget(self._linha_titulo("Dados da nota"))
        grid = self._grid()
        self._add_linha(grid, "Parlamentar", nota.get("parlamentar") or "—")
        self._add_linha(grid, "Categoria", nota.get("categoria") or "—")
        self._add_linha(grid, "Data da nota", format_date_br(nota.get("data_documento")))
        self._add_linha(grid, "Documento", nota.get("documento") or "—")
        self._add_linha(grid, "Fornecedor", nota.get("fornecedor") or "—")
        cnpj = cnpj_da_nota(nota)
        self._add_linha(grid, "CNPJ/CPF", cnpj or "não informado")
        self._add_linha(grid, "Valor de face", brl(nota.get("valor_documento")))
        glosa = nota.get("valor_glosa")
        self._add_linha(
            grid,
            "Glosa",
            "não informada" if glosa in (None, "") else brl(glosa),
        )
        self._add_linha(grid, "Valor restituído", brl(nota.get("valor_liquido")))
        self._card_dados.body.addLayout(grid)

        url = nota.get("url_documento")
        if url:
            btn = QPushButton("Abrir documento oficial")
            btn.setProperty("variant", "ghost")
            btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(str(url))))
            self._card_dados.body.addWidget(btn)

        self._preencher_exposicao(cnpj)
        self._preencher_buscas()
        self._preencher_sancoes(cnpj)
        self._preencher_indicios()

    def _preencher_exposicao(self, cnpj: str) -> None:
        self._card_exposicao.body.addWidget(self._linha_titulo("Exposição do fornecedor no recorte sincronizado"))
        if not cnpj or len(cnpj) != 14:
            self._card_exposicao.body.addWidget(
                QLabel("Fornecedor sem CNPJ de 14 dígitos; não há exposição para calcular.")
            )
            return
        try:
            resumo = self.repo.fornecedor_resumo(cnpj)
        except Exception as exc:  # noqa: BLE001
            resumo = {}
            self._card_exposicao.body.addWidget(QLabel(f"Falha ao consultar o banco: {exc}"))
            return
        if not resumo or not resumo.get("notas"):
            self._card_exposicao.body.addWidget(
                QLabel("Nenhuma nota sincronizada para este CNPJ.")
            )
            return
        grid = self._grid()
        self._add_linha(grid, "Notas no banco", format_int(resumo.get("notas") or 0))
        self._add_linha(grid, "Total restituído", brl(resumo.get("total") or 0))
        self._add_linha(grid, "Parlamentares", format_int(resumo.get("parlamentares") or 0))
        primeira = resumo.get("primeira")
        ultima = resumo.get("ultima")
        periodo = "—"
        if primeira and ultima:
            periodo = f"{format_date_br(primeira)} a {format_date_br(ultima)}"
        self._add_linha(grid, "Período", periodo)
        self._card_exposicao.body.addLayout(grid)
        cats = resumo.get("categorias") or []
        if cats:
            self._card_exposicao.body.addWidget(QLabel("Principais categorias:"))
            for item in cats:
                lbl = QLabel(
                    f"• {item.get('categoria') or '—'} — "
                    f"{format_int(item.get('notas') or 0)} nota(s) · {brl(item.get('total') or 0)}"
                )
                lbl.setWordWrap(True)
                self._card_exposicao.body.addWidget(lbl)
        self._total_recebido = float(resumo.get("total") or 0)

    def _preencher_buscas(self) -> None:
        self._card_buscas.body.addWidget(self._linha_titulo("Consultas externas"))
        dica = QLabel(
            "Os links abrem o navegador. Apenas o CNPJ público do fornecedor é "
            "enviado; nenhum dado de parlamentar ou nota é transmitido."
        )
        dica.setObjectName("dim")
        dica.setWordWrap(True)
        self._card_buscas.body.addWidget(dica)
        for grupo, itens in consultas_por_grupo(self._consultas):
            self._card_buscas.body.addWidget(self._linha_subtitulo(grupo))
            for item in itens:
                linha = QHBoxLayout()
                texto = QVBoxLayout()
                t = QLabel(item.titulo)
                t.setStyleSheet("font-weight: 700;")
                texto.addWidget(t)
                d = QLabel(item.descricao)
                d.setObjectName("dim")
                d.setWordWrap(True)
                texto.addWidget(d)
                linha.addLayout(texto, 1)
                btn = QPushButton("Abrir")
                btn.setProperty("variant", "ghost")
                btn.setFixedHeight(28)
                btn.clicked.connect(lambda _=False, url=item.url: QDesktopServices.openUrl(QUrl(url)))
                linha.addWidget(btn)
                self._card_buscas.body.addLayout(linha)
        btn_copiar = QPushButton("Copiar todas as consultas")
        btn_copiar.setProperty("variant", "ghost")
        btn_copiar.clicked.connect(self._copiar_consultas)
        self._card_buscas.body.addWidget(btn_copiar)

    def _preencher_sancoes(self, cnpj: str) -> None:
        self._card_sancoes.body.addWidget(self._linha_titulo("Sanções públicas (Portal da Transparência)"))
        if len(cnpj) != 14:
            self._card_sancoes.body.addWidget(QLabel("Fornecedor sem CNPJ de 14 dígitos."))
            return
        settings = Settings.load()
        if not settings.portal_disponivel:
            lbl = QLabel(
                "Chave do Portal da Transparência não configurada. Defina "
                "PORTAL_TRANSPARENCIA_API_KEY no .env para consultar sanções "
                "automaticamente."
            )
            lbl.setWordWrap(True)
            self._card_sancoes.body.addWidget(lbl)
            btn = QPushButton("Abrir consulta de sanções no portal")
            btn.setProperty("variant", "ghost")
            btn.clicked.connect(
                lambda: QDesktopServices.openUrl(
                    QUrl(f"https://portaldatransparencia.gov.br/busca?termo={cnpj}")
                )
            )
            self._card_sancoes.body.addWidget(btn)
            return
        self._status_sancoes = QLabel("Consultando sanções no Portal da Transparência…")
        self._status_sancoes.setObjectName("dim")
        self._card_sancoes.body.addWidget(self._status_sancoes)
        self._worker_sancoes = SancoesWorker(cnpj, settings.portal_transparencia_api_key)
        self._worker_sancoes.concluido.connect(lambda r: self._ao_sancoes(cnpj, r))
        self._worker_sancoes.start()

    def _ao_sancoes(self, cnpj: str, resultado: object) -> None:
        if hasattr(self, "_status_sancoes"):
            self._status_sancoes.setText("Consulta de sanções concluída.")
        if isinstance(resultado, Exception):
            lbl = QLabel(f"Falha na consulta: {resultado}")
            lbl.setWordWrap(True)
            self._card_sancoes.body.addWidget(lbl)
            return
        sancoes = resultado or []
        if not sancoes:
            lbl = QLabel("Nenhuma sanção encontrada no Portal da Transparência para este CNPJ.")
            lbl.setStyleSheet("color: #00C48C;")
            self._card_sancoes.body.addWidget(lbl)
            return
        try:
            if hasattr(self.repo, "upsert_sancoes"):
                self.repo.upsert_sancoes(cnpj, [s.__dict__ for s in sancoes])
        except Exception:  # noqa: BLE001
            pass
        for sancao in sancoes:
            ativa = sancao.ativa_em()
            cor = "#FF6B6B" if ativa else "#8FA0B5"
            lbl = QLabel(
                f"• <b style='color:{cor}'>{sancao.tipo}</b> — {sancao.orgao} "
                f"({'ativa' if ativa else 'encerrada'})"
            )
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setWordWrap(True)
            self._card_sancoes.body.addWidget(lbl)
            det = QLabel(
                f"  Período: {sancao.inicio or '—'} a {sancao.fim or 'indeterminado'} · "
                f"{sancao.motivo or '—'}"
            )
            det.setObjectName("dim")
            det.setWordWrap(True)
            self._card_sancoes.body.addWidget(det)

    def _preencher_indicios(self) -> None:
        self._card_indicios.body.addWidget(self._linha_titulo("Indícios desta nota"))
        if not self._indicios_nota:
            self._card_indicios.body.addWidget(
                QLabel("Nenhum indício da auditoria envolve esta nota.")
            )
            return
        cores = {"alta": "#FF6B6B", "media": "#F5B546", "baixa": "#4C8DFF"}
        for item in self._indicios_nota:
            sev = (item.get("severidade") or "baixa").lower()
            cor = cores.get(sev, "#8FA0B5")
            titulo = item.get("regra_titulo") or item.get("regra") or "Indício"
            lbl = QLabel(f"• <b style='color:{cor}'>{html.escape(str(titulo))}</b> ({sev})")
            lbl.setTextFormat(Qt.TextFormat.RichText)
            self._card_indicios.body.addWidget(lbl)
            ev = item.get("evidencia")
            if ev:
                det = QLabel(html.escape(str(ev)))
                det.setObjectName("dim")
                det.setWordWrap(True)
                self._card_indicios.body.addWidget(det)

    def _iniciar_conferencia(self) -> None:
        nota = nota_com_cadastro(self.nota_original, self._cache_cadastro())
        self.nota = nota
        self._worker = RastreioWorker(
            nota,
            total_recebido=self._total_recebido,
            parlamentar=self._parlamentar,
        )
        self._worker.concluido.connect(self._ao_concluir_conferencia)
        self._worker.start()

    def _cache_cadastro(self) -> dict | None:
        cnpj = cnpj_da_nota(self.nota_original)
        if len(cnpj) != 14:
            return None
        try:
            mapa = self.repo.fornecedores_mapa([cnpj])
        except Exception:  # noqa: BLE001
            return None
        return mapa.get(cnpj)

    def _reconsultar(self) -> None:
        self._status.setText("Consultando o cadastro público do CNPJ…")
        self._limpar_cadastro()
        self._iniciar_conferencia()

    def _limpar_cadastro(self) -> None:
        # Remove widgets antigos da seção de cadastro (mantém o título).
        while self._card_cadastro.body.count() > 1:
            item = self._card_cadastro.body.takeAt(1)
            if item.widget():
                item.widget().deleteLater()

    def _ao_concluir_conferencia(self, resultado: Conferencia) -> None:
        self._conferencia = resultado
        self._limpar_cadastro()
        if not resultado.disponivel:
            self._card_cadastro.body.addWidget(
                QLabel(resultado.erro or "Cadastro não disponível.")
            )
            self._status.setText("Cadastro não disponível para conferência.")
            return
        info = resultado.info
        assert info is not None
        grid = self._grid()
        self._add_linha(grid, "Razão social", info.razao_social or "—")
        self._add_linha(grid, "Nome fantasia", info.nome_fantasia or "—")
        self._add_linha(grid, "Situação", info.situacao or "—")
        self._add_linha(grid, "Abertura", format_date_br(info.data_abertura))
        self._add_linha(grid, "CNAE", info.cnae or "—")
        self._add_linha(grid, "Descrição CNAE", info.cnae_descricao or "—")
        self._add_linha(grid, "Natureza jurídica", info.natureza_juridica or "—")
        self._add_linha(grid, "Porte", info.porte or "—")
        self._add_linha(grid, "Capital social", brl(info.capital_social))
        self._add_linha(grid, "UF / município", f"{info.uf or '—'} / {info.municipio or '—'}")
        self._add_linha(grid, "Endereço", info.endereco or "—")
        self._add_linha(grid, "Telefone", info.telefone or "—")
        self._add_linha(grid, "E-mail", info.email or "—")
        self._card_cadastro.body.addLayout(grid)
        if info.qsa:
            self._card_cadastro.body.addWidget(QLabel("Sócios (QSA):"))
            for socio in info.qsa:
                lbl = QLabel(
                    f"• {socio.get('nome') or '—'} — "
                    f"{socio.get('qualificacao') or 'sócio'}"
                    + (f" (desde {socio.get('desde')})" if socio.get("desde") else "")
                )
                lbl.setWordWrap(True)
                self._card_cadastro.body.addWidget(lbl)
        if resultado.divergencias:
            self._card_cadastro.body.addWidget(HLine())
            titulo = QLabel("Divergências para conferência:")
            titulo.setStyleSheet("font-weight: 700; color: #FF6B6B;")
            self._card_cadastro.body.addWidget(titulo)
            for texto in resultado.divergencias:
                lbl = QLabel(f"• {texto}")
                lbl.setWordWrap(True)
                self._card_cadastro.body.addWidget(lbl)
        if resultado.observacoes:
            self._card_cadastro.body.addWidget(HLine())
            titulo = QLabel("Observações:")
            titulo.setStyleSheet("font-weight: 700; color: #F5B546;")
            self._card_cadastro.body.addWidget(titulo)
            for texto in resultado.observacoes:
                lbl = QLabel(f"• {texto}")
                lbl.setWordWrap(True)
                self._card_cadastro.body.addWidget(lbl)
        if not resultado.divergencias and not resultado.observacoes:
            lbl = QLabel("Cadastro ativo e compatível com os dados da nota.")
            lbl.setStyleSheet("color: #00C48C;")
            self._card_cadastro.body.addWidget(lbl)
        self._status.setText(
            "Conferência concluída: "
            + (
                f"{len(resultado.divergencias)} divergência(s) encontrada(s)."
                if resultado.divergencias
                else "nenhuma divergência automática."
            )
        )

    # -------------------------------------------------------------- helpers
    def _grid(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(2)
        return layout

    def _add_linha(self, layout: QVBoxLayout, rotulo: str, valor: Any) -> None:
        linha = QHBoxLayout()
        r = QLabel(f"{rotulo}:")
        r.setObjectName("dim")
        r.setFixedWidth(150)
        v = QLabel(str(valor if valor not in (None, "") else "—"))
        v.setWordWrap(True)
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        linha.addWidget(r)
        linha.addWidget(v, 1)
        layout.addLayout(linha)

    def _linha_titulo(self, texto: str) -> QLabel:
        lbl = QLabel(texto)
        lbl.setObjectName("sectionTitle")
        return lbl

    def _linha_subtitulo(self, texto: str) -> QLabel:
        lbl = QLabel(texto)
        lbl.setStyleSheet("font-weight: 700; color: #22D3EE; margin-top: 6px;")
        return lbl

    def _copiar_consultas(self) -> None:
        texto = texto_consultas(self._consultas)
        QGuiApplication.clipboard().setText(texto)
        self._status.setText("Consultas copiadas para a área de transferência.")