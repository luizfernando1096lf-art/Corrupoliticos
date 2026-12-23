"""Central de Sincronização: conexão MySQL, ETL em thread e progresso."""
from __future__ import annotations

import datetime as dt
import threading
from typing import Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.api.camara import CamaraClient
from src.api.http import CancelledError
from src.api.senado import SenadoClient
from src.config import DEFAULT_SYNC_YEARS, DatabaseConfig, Settings
from src.database.connection import test_connection
from src.database.repository import Repository
from src.services.fornecedores import BrasilApiClient, enriquecer_fornecedores
from src.services.sancoes_publicas import importar_sancoes
from src.services.sync_service import Progresso, SyncService
from src.ui import theme
from src.ui.widgets.common import Card, HeaderBlock, HLine
from src.ui.widgets.filters import LabeledField
from src.utils.formatting import format_int


class SyncWorker(QThread):
    progresso = Signal(object)
    concluido = Signal(object)
    falhou = Signal(str)
    cancelado = Signal()
    registro = Signal(str)

    def __init__(
        self,
        repo: Repository,
        settings: Settings,
        anos: list[int],
        fontes: list[str],
        incluir_parlamentares: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.settings = settings
        self.anos = anos
        self.fontes = fontes
        self.incluir_parlamentares = incluir_parlamentares
        self.cancel_event = threading.Event()

    def cancelar(self) -> None:
        self.cancel_event.set()
        self.registro.emit("Cancelamento solicitado…")

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            self.registro.emit("Conectando ao MySQL…")
            if not self.repo.db.is_connected:
                self.repo.db.connect()
            camara = CamaraClient(
                timeout=self.settings.http_timeout,
                min_interval=self.settings.rate_limit_interval,
                cancel_event=self.cancel_event,
            )
            senado = SenadoClient(
                timeout=max(60, self.settings.http_timeout),
                min_interval=max(0.3, self.settings.rate_limit_interval),
                cancel_event=self.cancel_event,
            )
            service = SyncService(
                self.repo,
                camara,
                senado,
                progress=self.progresso.emit,
                cancel_event=self.cancel_event,
            )
            stats = service.run(
                self.anos,
                fontes=self.fontes,
                incluir_parlamentares=self.incluir_parlamentares,
            )
            self.concluido.emit(stats)
        except CancelledError:
            self.registro.emit("Sincronização cancelada.")
            self.cancelado.emit()
        except Exception as exc:  # noqa: BLE001
            self.registro.emit(f"Erro: {exc}")
            self.falhou.emit(str(exc))


class EnriquecerWorker(QThread):
    """Consulta a BrasilAPI em segundo plano e grava o cadastro dos fornecedores."""

    progresso = Signal(int, int, str)
    concluido = Signal(object)
    falhou = Signal(str)

    def __init__(self, repo: Repository, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.settings = settings
        self.cancel_event = threading.Event()

    def cancelar(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            if not self.repo.db.is_connected:
                self.repo.db.connect()
            cliente = BrasilApiClient(
                timeout=max(10, self.settings.http_timeout),
                min_interval=0.15,
            )
            resumo = enriquecer_fornecedores(
                self.repo,
                limite=10**9,
                client=cliente,
                progresso=lambda pos, total, cnpj, status: self.progresso.emit(
                    pos, total, status
                ),
                cancelar=self.cancel_event.is_set,
            )
            self.concluido.emit(resumo)
        except Exception as exc:  # noqa: BLE001
            self.falhou.emit(str(exc))


class SancoesWorker(QThread):
    """Baixa e importa as planilhas públicas CEIS/CNEP em segundo plano."""

    progresso = Signal(str)
    concluido = Signal(object)
    falhou = Signal(str)

    def __init__(self, repo: Repository, parent=None) -> None:
        super().__init__(parent)
        self.repo = repo

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            if not self.repo.db.is_connected:
                self.repo.db.connect()
            resumo = importar_sancoes(
                self.repo,
                ("ceis", "cnep"),
                timeout=180,
                progresso=self.progresso.emit,
            )
            self.concluido.emit(resumo)
        except Exception as exc:  # noqa: BLE001
            self.falhou.emit(str(exc))


class SyncPage(QWidget):
    def __init__(
        self,
        repo: Repository,
        settings: Settings,
        *,
        demo: bool = False,
        reconectar: Callable[[DatabaseConfig], tuple[bool, str]] | None = None,
        ao_concluir: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.settings = settings
        self.demo = demo
        self.reconectar = reconectar
        self.ao_concluir = ao_concluir
        self.worker: SyncWorker | None = None
        self.enriquecer_worker: EnriquecerWorker | None = None
        self.sancoes_worker: SancoesWorker | None = None
        self._construir()
        self._carregar_config()
        self.refresh()

    # ---------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(28, 24, 28, 24)
        raiz.setSpacing(16)

        raiz.addWidget(
            HeaderBlock(
                "Central de Sincronização",
                "Configure a conexão MySQL e baixe os dados oficiais da Câmara e do Senado.",
            )
        )

        self.banner = QLabel("")
        self.banner.setObjectName("infoBanner")
        self.banner.setVisible(False)
        self.banner.setWordWrap(True)
        raiz.addWidget(self.banner)

        colunas = QHBoxLayout()
        colunas.setSpacing(16)

        # -------------------------------------------------- coluna esquerda
        esquerda = QVBoxLayout()
        esquerda.setSpacing(16)

        card_db = Card()
        titulo = QLabel("Conexão com o MySQL")
        titulo.setObjectName("sectionTitle")
        card_db.body.addWidget(titulo)
        sub = QLabel("As credenciais ficam salvas apenas neste computador.")
        sub.setObjectName("dim")
        card_db.body.addWidget(sub)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.campo_host = QLineEdit()
        self.campo_host.setPlaceholderText("127.0.0.1")
        self.campo_porta = QSpinBox()
        self.campo_porta.setRange(1, 65535)
        self.campo_porta.setValue(3306)
        self.campo_usuario = QLineEdit()
        self.campo_usuario.setPlaceholderText("root")
        self.campo_senha = QLineEdit()
        self.campo_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.campo_senha.setPlaceholderText("••••••••")
        self.campo_banco = QLineEdit()
        self.campo_banco.setPlaceholderText("corrupoliticos")

        grid.addWidget(LabeledField("Host", self.campo_host), 0, 0, 1, 2)
        grid.addWidget(LabeledField("Porta", self.campo_porta), 0, 2)
        grid.addWidget(LabeledField("Usuário", self.campo_usuario), 1, 0)
        grid.addWidget(LabeledField("Senha", self.campo_senha), 1, 1)
        grid.addWidget(LabeledField("Banco de dados", self.campo_banco), 2, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        card_db.body.addLayout(grid)

        botoes_db = QVBoxLayout()
        botoes_db.setSpacing(8)
        self.btn_testar = QPushButton("Testar conexão")
        self.btn_testar.setProperty("variant", "ghost")
        self.btn_testar.clicked.connect(self.testar_conexao)
        botoes_db.addWidget(self.btn_testar)
        self.btn_salvar = QPushButton("Salvar e conectar")
        self.btn_salvar.clicked.connect(self.salvar_conexao)
        botoes_db.addWidget(self.btn_salvar)
        card_db.body.addLayout(botoes_db)

        self.status_db = QLabel("")
        self.status_db.setObjectName("dim")
        self.status_db.setWordWrap(True)
        card_db.body.addWidget(self.status_db)

        card_db.body.addWidget(HLine())
        estado_titulo = QLabel("Estado do banco")
        estado_titulo.setStyleSheet("font-weight: 700; font-size: 12px;")
        card_db.body.addWidget(estado_titulo)
        self.estado_parlamentares = QLabel("Parlamentares ativos: —")
        self.estado_parlamentares.setObjectName("muted")
        self.estado_despesas = QLabel("Despesas armazenadas: —")
        self.estado_despesas.setObjectName("muted")
        self.estado_sync = QLabel("Última sincronização: —")
        self.estado_sync.setObjectName("dim")
        self.estado_sync.setWordWrap(True)
        card_db.body.addWidget(self.estado_parlamentares)
        card_db.body.addWidget(self.estado_despesas)
        card_db.body.addWidget(self.estado_sync)
        esquerda.addWidget(card_db)

        card_dicas = Card()
        titulo_dicas = QLabel("Como funciona")
        titulo_dicas.setObjectName("sectionTitle")
        card_dicas.body.addWidget(titulo_dicas)
        for numero, titulo, texto in (
            ("1", "Conecte ao MySQL", "Informe host, usuário e senha. O banco e as tabelas são criados automaticamente."),
            ("2", "Escolha os anos", "Cada ano selecionado é baixado das duas casas. Sincronizações futuras atualizam sem duplicar."),
            ("3", "Acompanhe o progresso", "O ETL roda em segundo plano; a interface continua responsiva e pode ser cancelada."),
        ):
            linha_dica = QHBoxLayout()
            linha_dica.setSpacing(10)
            marcador = QLabel(numero)
            marcador.setFixedSize(22, 22)
            marcador.setAlignment(Qt.AlignmentFlag.AlignCenter)
            marcador.setStyleSheet(
                f"background: {theme.ACCENT_DARK}; color: {theme.ACCENT};"
                "border-radius: 11px; font-size: 10px; font-weight: 800;"
            )
            linha_dica.addWidget(marcador, 0, Qt.AlignmentFlag.AlignTop)
            bloco = QVBoxLayout()
            bloco.setSpacing(1)
            t = QLabel(titulo)
            t.setStyleSheet("font-size: 11.5px; font-weight: 700;")
            bloco.addWidget(t)
            d = QLabel(texto)
            d.setObjectName("dim")
            d.setWordWrap(True)
            bloco.addWidget(d)
            linha_dica.addLayout(bloco, 1)
            card_dicas.body.addLayout(linha_dica)
        esquerda.addWidget(card_dicas)

        card_precos = Card()
        titulo_precos = QLabel("Preços públicos de referência")
        titulo_precos.setObjectName("sectionTitle")
        card_precos.body.addWidget(titulo_precos)
        sub_precos = QLabel(
            "Medianas de compras públicas do Compras.gov.br usadas para dar "
            "ordem de grandeza ao indício de sobrepreço. A auditoria usa "
            "somente o cache local; a consulta à fonte é feita aqui."
        )
        sub_precos.setObjectName("dim")
        sub_precos.setWordWrap(True)
        card_precos.body.addWidget(sub_precos)
        self.estado_precos = QLabel("Preços públicos: cache ainda não consultado.")
        self.estado_precos.setObjectName("muted")
        self.estado_precos.setWordWrap(True)
        card_precos.body.addWidget(self.estado_precos)
        self.btn_precos = QPushButton("Abrir preços públicos")
        self.btn_precos.setProperty("variant", "ghost")
        self.btn_precos.clicked.connect(self.abrir_precos)
        card_precos.body.addWidget(self.btn_precos)
        esquerda.addWidget(card_precos)

        card_fornecedores = Card()
        titulo_fornecedores = QLabel("Cadastro de fornecedores")
        titulo_fornecedores.setObjectName("sectionTitle")
        card_fornecedores.body.addWidget(titulo_fornecedores)
        sub_fornecedores = QLabel(
            "Consulta o CNPJ público na BrasilAPI para obter CNAE, data de "
            "abertura, capital, sócios, endereço e contatos. Esses dados "
            "alimentam as regras de fornecedor recém-aberto, CNAE incompatível, "
            "vínculos societários e o grafo da rede."
        )
        sub_fornecedores.setObjectName("dim")
        sub_fornecedores.setWordWrap(True)
        card_fornecedores.body.addWidget(sub_fornecedores)
        self.estado_fornecedores = QLabel("Fornecedores: cobertura ainda não calculada.")
        self.estado_fornecedores.setObjectName("muted")
        self.estado_fornecedores.setWordWrap(True)
        card_fornecedores.body.addWidget(self.estado_fornecedores)
        self.progresso_fornecedores = QProgressBar()
        self.progresso_fornecedores.setRange(0, 100)
        self.progresso_fornecedores.setValue(0)
        self.progresso_fornecedores.setTextVisible(False)
        self.progresso_fornecedores.setFixedHeight(10)
        self.progresso_fornecedores.setVisible(False)
        card_fornecedores.body.addWidget(self.progresso_fornecedores)
        acoes_fornecedores = QHBoxLayout()
        acoes_fornecedores.setSpacing(8)
        self.btn_enriquecer = QPushButton("Enriquecer fornecedores")
        self.btn_enriquecer.setProperty("variant", "ghost")
        self.btn_enriquecer.clicked.connect(self.iniciar_enriquecimento)
        acoes_fornecedores.addWidget(self.btn_enriquecer)
        self.btn_cancelar_enriquecer = QPushButton("Cancelar")
        self.btn_cancelar_enriquecer.setProperty("variant", "danger")
        self.btn_cancelar_enriquecer.setVisible(False)
        self.btn_cancelar_enriquecer.clicked.connect(self.cancelar_enriquecimento)
        acoes_fornecedores.addWidget(self.btn_cancelar_enriquecer)
        acoes_fornecedores.addStretch(1)
        card_fornecedores.body.addLayout(acoes_fornecedores)
        esquerda.addWidget(card_fornecedores)

        card_sancoes = Card()
        titulo_sancoes = QLabel("Sanções públicas")
        titulo_sancoes.setObjectName("sectionTitle")
        card_sancoes.body.addWidget(titulo_sancoes)
        sub_sancoes = QLabel(
            "Importa as planilhas oficiais do CEIS e do CNEP, sem chave de API. "
            "O CNPJ do fornecedor é marcado e o nome dos sócios é comparado com "
            "pessoas físicas sancionadas. Homônimo é possível: o alerta pede "
            "conferência de identidade, nunca conclui irregularidade."
        )
        sub_sancoes.setObjectName("dim")
        sub_sancoes.setWordWrap(True)
        card_sancoes.body.addWidget(sub_sancoes)
        self.estado_sancoes = QLabel(
            "Sanções públicas: cobertura ainda não calculada."
        )
        self.estado_sancoes.setObjectName("muted")
        self.estado_sancoes.setWordWrap(True)
        card_sancoes.body.addWidget(self.estado_sancoes)
        self.progresso_sancoes = QProgressBar()
        self.progresso_sancoes.setRange(0, 0)
        self.progresso_sancoes.setTextVisible(False)
        self.progresso_sancoes.setFixedHeight(10)
        self.progresso_sancoes.setVisible(False)
        card_sancoes.body.addWidget(self.progresso_sancoes)
        acoes_sancoes = QHBoxLayout()
        acoes_sancoes.setSpacing(8)
        self.btn_importar_sancoes = QPushButton("Importar CEIS/CNEP")
        self.btn_importar_sancoes.setProperty("variant", "ghost")
        self.btn_importar_sancoes.clicked.connect(self.iniciar_importacao_sancoes)
        acoes_sancoes.addWidget(self.btn_importar_sancoes)
        acoes_sancoes.addStretch(1)
        card_sancoes.body.addLayout(acoes_sancoes)
        esquerda.addWidget(card_sancoes)
        esquerda.addStretch(1)
        colunas.addLayout(esquerda, 38)

        # -------------------------------------------------- coluna direita
        card_sync = Card()
        t2 = QLabel("Baixar e atualizar dados")
        t2.setObjectName("sectionTitle")
        card_sync.body.addWidget(t2)
        sub2 = QLabel(
            "Os registros são gravados com chave única por nota fiscal: "
            "reexecutar a sincronização não duplica despesas."
        )
        sub2.setObjectName("dim")
        sub2.setWordWrap(True)
        card_sync.body.addWidget(sub2)

        fontes = QHBoxLayout()
        fontes.setSpacing(20)
        lbl = QLabel("Fontes:")
        lbl.setObjectName("muted")
        fontes.addWidget(lbl)
        self.chk_camara = QCheckBox("Câmara dos Deputados (CEAP)")
        self.chk_camara.setChecked(True)
        self.chk_senado = QCheckBox("Senado Federal (CEAPS)")
        self.chk_senado.setChecked(True)
        fontes.addWidget(self.chk_camara)
        fontes.addWidget(self.chk_senado)
        fontes.addStretch(1)
        card_sync.body.addLayout(fontes)

        anos_label = QLabel("Anos a sincronizar")
        anos_label.setStyleSheet("font-weight: 700; font-size: 12px;")
        card_sync.body.addWidget(anos_label)
        self.anos_host = QWidget()
        self.anos_grid = QGridLayout(self.anos_host)
        self.anos_grid.setContentsMargins(0, 0, 0, 0)
        self.anos_grid.setHorizontalSpacing(18)
        self.anos_grid.setVerticalSpacing(8)
        self._construir_anos()
        card_sync.body.addWidget(self.anos_host)

        opcoes = QHBoxLayout()
        self.chk_parlamentares = QCheckBox("Atualizar lista de parlamentares")
        self.chk_parlamentares.setChecked(True)
        opcoes.addWidget(self.chk_parlamentares)
        opcoes.addStretch(1)
        card_sync.body.addLayout(opcoes)

        card_sync.body.addWidget(HLine())

        self.progresso = QProgressBar()
        self.progresso.setRange(0, 100)
        self.progresso.setValue(0)
        self.progresso.setTextVisible(False)
        self.progresso.setFixedHeight(12)
        card_sync.body.addWidget(self.progresso)

        self.status_sync = QLabel("Pronto para sincronizar.")
        self.status_sync.setObjectName("muted")
        self.status_sync.setWordWrap(True)
        card_sync.body.addWidget(self.status_sync)

        acoes = QHBoxLayout()
        self.btn_sincronizar = QPushButton("Sincronizar dados")
        self.btn_sincronizar.setProperty("variant", "primary")
        self.btn_sincronizar.setFixedHeight(40)
        self.btn_sincronizar.clicked.connect(self.iniciar_sincronizacao)
        acoes.addWidget(self.btn_sincronizar)
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.setProperty("variant", "danger")
        self.btn_cancelar.setFixedHeight(40)
        self.btn_cancelar.setVisible(False)
        self.btn_cancelar.clicked.connect(self.cancelar_sincronizacao)
        acoes.addWidget(self.btn_cancelar)
        acoes.addStretch(1)
        self.tempo_label = QLabel("")
        self.tempo_label.setObjectName("dim")
        acoes.addWidget(self.tempo_label)
        card_sync.body.addLayout(acoes)

        log_label = QLabel("Registro de execução")
        log_label.setStyleSheet("font-weight: 700; font-size: 12px;")
        card_sync.body.addWidget(log_label)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(400)
        self.log_view.setPlaceholderText("O progresso da sincronização aparecerá aqui…")
        card_sync.body.addWidget(self.log_view, 1)

        colunas.addWidget(card_sync, 62)

        colunas_host = QWidget()
        colunas_host.setObjectName("transparente")
        colunas_host.setLayout(colunas)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.Shape.NoFrame)
        rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rolagem.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        rolagem.viewport().setAutoFillBackground(False)
        rolagem.setWidget(colunas_host)
        raiz.addWidget(rolagem, 1)

    def _construir_anos(self) -> None:
        while self.anos_grid.count():
            item = self.anos_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.checks_anos: list[QCheckBox] = []
        anos = sorted(set(DEFAULT_SYNC_YEARS) | {dt.date.today().year}, reverse=True)
        padrao = {dt.date.today().year, dt.date.today().year - 1}
        for idx, ano in enumerate(anos):
            chk = QCheckBox(str(ano))
            chk.setChecked(ano in padrao)
            self.anos_grid.addWidget(chk, idx // 4, idx % 4)
            self.checks_anos.append(chk)

    # ------------------------------------------------------------- config
    def _carregar_config(self) -> None:
        cfg = self.settings.db
        self.campo_host.setText(cfg.host)
        self.campo_porta.setValue(int(cfg.port))
        self.campo_usuario.setText(cfg.user)
        self.campo_senha.setText(cfg.password)
        self.campo_banco.setText(cfg.database)

    def _config_dos_campos(self) -> DatabaseConfig:
        return DatabaseConfig(
            host=self.campo_host.text().strip() or "127.0.0.1",
            port=int(self.campo_porta.value()),
            user=self.campo_usuario.text().strip() or "root",
            password=self.campo_senha.text(),
            database=self.campo_banco.text().strip() or "corrupoliticos",
        )

    def testar_conexao(self) -> None:
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ok, mensagem = test_connection(self._config_dos_campos())
        finally:
            QGuiApplication.restoreOverrideCursor()
        self._mostrar_status(mensagem, ok)
        if ok:
            QMessageBox.information(self, "Conexão bem-sucedida", mensagem)

    def salvar_conexao(self) -> None:
        cfg = self._config_dos_campos()
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if self.reconectar is not None:
                ok, mensagem = self.reconectar(cfg)
            else:
                ok, mensagem = test_connection(cfg)
        finally:
            QGuiApplication.restoreOverrideCursor()
        self._mostrar_status(mensagem, ok)
        if ok:
            self._ocultar_banner()
            self.refresh()
            QMessageBox.information(self, "Configuração salva", mensagem)
        else:
            QMessageBox.critical(self, "Falha na conexão", mensagem)

    def _mostrar_status(self, mensagem: str, ok: bool) -> None:
        cor = theme.ACCENT if ok else theme.RED
        self.status_db.setStyleSheet(f"color: {cor}; font-size: 11px;")
        self.status_db.setText(mensagem)

    def _mostrar_banner(self, mensagem: str, *, erro: bool = False) -> None:
        self.banner.setObjectName("errorBanner" if erro else "infoBanner")
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)
        self.banner.setText(mensagem)
        self.banner.setVisible(True)

    def _ocultar_banner(self) -> None:
        self.banner.setVisible(False)

    # --------------------------------------------------------------- dados
    def refresh(self) -> None:
        self._atualizar_estado_precos()
        self._atualizar_estado_fornecedores()
        self._atualizar_estado_sancoes()
        if self.demo:
            self._mostrar_banner(
                "Modo demonstração ativo: a sincronização real está desabilitada. "
                "Inicie o aplicativo sem --demo e configure o MySQL."
            )
            self.btn_sincronizar.setEnabled(False)
            self.btn_salvar.setEnabled(False)
            self.btn_testar.setEnabled(False)
            self.btn_enriquecer.setEnabled(False)
            self.btn_importar_sancoes.setEnabled(False)
            return
        try:
            self.estado_parlamentares.setText(
                f"Parlamentares ativos: {format_int(self.repo.contar_parlamentares())}"
            )
            self.estado_despesas.setText(
                f"Despesas armazenadas: {format_int(self.repo.contar_despesas())}"
            )
            ultima = self.repo.ultima_sincronizacao()
            if ultima:
                quando = ultima.get("finalizado_em") or ultima.get("iniciado_em")
                texto = quando.strftime("%d/%m/%Y %H:%M") if hasattr(quando, "strftime") else str(quando)
                self.estado_sync.setText(
                    f"Última sincronização: {texto} · {ultima.get('status')} · "
                    f"{format_int(ultima.get('registros') or 0)} registros"
                )
            else:
                self.estado_sync.setText("Última sincronização: ainda não executada")
            self._ocultar_banner()
        except Exception as exc:  # noqa: BLE001
            self._mostrar_banner(f"Banco indisponível: {exc}", erro=True)
            self.btn_sincronizar.setEnabled(False)

    def _atualizar_estado_precos(self) -> None:
        try:
            from src.services import precos as P

            linhas = self.repo.precos_referencia()
            resumo = P.resumo_cache(linhas)
            atualizado = resumo.get("atualizado_em")
            quando = (
                atualizado.strftime("%d/%m/%Y %H:%M")
                if hasattr(atualizado, "strftime")
                else "ainda não consultado"
            )
            self.estado_precos.setText(
                f"Preços públicos: {format_int(resumo['total'])} referência(s) "
                f"em cache, {format_int(resumo['confiaveis'])} com amostra "
                f"suficiente · atualizado em {quando}."
            )
        except Exception as exc:  # noqa: BLE001
            self.estado_precos.setText(f"Preços públicos indisponíveis: {exc}")

    def abrir_precos(self) -> None:
        try:
            from src.ui.dialogs.precos import PrecosDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Preços públicos", str(exc))
            return
        try:
            dialogo = PrecosDialog(self.repo, self)
            dialogo.exec()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Preços públicos", str(exc))
        self._atualizar_estado_precos()

    def _atualizar_estado_fornecedores(self) -> None:
        try:
            cobertura = self.repo.cobertura_fornecedores()
            total = int(cobertura.get("total") or 0)
            consultados = int(cobertura.get("conhecidos") or 0)
            com_uf = int(cobertura.get("com_uf") or 0)
            com_abertura = int(cobertura.get("com_abertura") or 0)
            com_erro = int(cobertura.get("com_erro") or 0)
            percentual = (100.0 * com_uf / total) if total else 0.0
            self.estado_fornecedores.setText(
                f"Fornecedores: {format_int(com_uf)} de {format_int(total)} CNPJs "
                f"com cadastro ({percentual:.0f}%) · "
                f"{format_int(consultados)} já consultados · "
                f"{format_int(com_abertura)} com data de abertura · "
                f"{format_int(com_erro)} sem cadastro."
            )
        except Exception as exc:  # noqa: BLE001
            self.estado_fornecedores.setText(f"Fornecedores indisponíveis: {exc}")

    def _atualizar_estado_sancoes(self) -> None:
        try:
            cobertura = self.repo.cobertura_sancoes()
            total = int(cobertura.get("total") or 0)
            fisicas = int(cobertura.get("pessoas_fisicas") or 0)
            juridicas = int(cobertura.get("pessoas_juridicas") or 0)
            marcados = int(cobertura.get("fornecedores_marcados") or 0)
            fontes = cobertura.get("fontes") or {}
            quando = cobertura.get("ultima_importacao")
            texto_data = (
                quando.strftime("%d/%m/%Y %H:%M")
                if hasattr(quando, "strftime")
                else "ainda não importado"
            )
            detalhe_fontes = " · ".join(
                f"{fonte}: {format_int(quantidade)}"
                for fonte, quantidade in sorted(fontes.items())
            )
            if total:
                self.estado_sancoes.setText(
                    f"Sanções públicas: {format_int(total)} registros "
                    f"({format_int(fisicas)} pessoas físicas, "
                    f"{format_int(juridicas)} jurídicas) · "
                    f"{format_int(marcados)} CNPJs marcados · "
                    f"{detalhe_fontes or 'sem fonte'} · "
                    f"atualizado em {texto_data}."
                )
            else:
                self.estado_sancoes.setText(
                    "Sanções públicas: nenhum registro importado. "
                    "Use “Importar CEIS/CNEP” para marcar fornecedores e sócios."
                )
        except Exception as exc:  # noqa: BLE001
            self.estado_sancoes.setText(f"Sanções públicas indisponíveis: {exc}")

    def iniciar_importacao_sancoes(self) -> None:
        if self.demo:
            QMessageBox.information(
                self,
                "Sanções públicas",
                "A importação CEIS/CNEP não roda no modo demonstração.",
            )
            return
        if self.sancoes_worker is not None and self.sancoes_worker.isRunning():
            return
        self.btn_importar_sancoes.setEnabled(False)
        self.progresso_sancoes.setVisible(True)
        self.estado_sancoes.setText("Baixando CEIS/CNEP do Portal da Transparência…")
        worker = SancoesWorker(self.repo, self)
        self.sancoes_worker = worker
        worker.progresso.connect(self.estado_sancoes.setText)
        worker.concluido.connect(self._ao_concluir_sancoes)
        worker.falhou.connect(self._ao_falhar_sancoes)
        worker.finished.connect(self._finalizar_sancoes)
        worker.start()

    def _ao_concluir_sancoes(self, resumo: object) -> None:
        dados = resumo if isinstance(resumo, dict) else {}
        self.estado_sancoes.setText(
            f"Sanções importadas: {format_int(int(dados.get('total') or 0))} "
            f"registros e "
            f"{format_int(int((dados.get('gravados') or {}).get('fornecedores') or 0))} "
            "CNPJs marcados."
        )
        self._atualizar_estado_sancoes()

    def _ao_falhar_sancoes(self, mensagem: str) -> None:
        self.estado_sancoes.setText(f"Falha na importação de sanções: {mensagem}")

    def _finalizar_sancoes(self) -> None:
        self.progresso_sancoes.setVisible(False)
        self.btn_importar_sancoes.setEnabled(not self.demo)
        if self.sancoes_worker is not None:
            self.sancoes_worker.deleteLater()
            self.sancoes_worker = None

    def iniciar_enriquecimento(self) -> None:
        if self.demo:
            QMessageBox.information(
                self,
                "Fornecedores",
                "O enriquecimento usa a BrasilAPI e não roda no modo demonstração.",
            )
            return
        if self.enriquecer_worker is not None and self.enriquecer_worker.isRunning():
            return
        self.btn_enriquecer.setEnabled(False)
        self.btn_cancelar_enriquecer.setVisible(True)
        self.btn_cancelar_enriquecer.setEnabled(True)
        self.progresso_fornecedores.setVisible(True)
        self.progresso_fornecedores.setRange(0, 100)
        self.progresso_fornecedores.setValue(0)
        self.estado_fornecedores.setText("Consultando a BrasilAPI…")

        self.enriquecer_worker = EnriquecerWorker(self.repo, self.settings, self)
        self.enriquecer_worker.progresso.connect(self._ao_progresso_enriquecimento)
        self.enriquecer_worker.concluido.connect(self._ao_concluir_enriquecimento)
        self.enriquecer_worker.falhou.connect(self._ao_falhar_enriquecimento)
        self.enriquecer_worker.finished.connect(self._finalizar_enriquecimento)
        self.enriquecer_worker.start()

    def cancelar_enriquecimento(self) -> None:
        if self.enriquecer_worker is not None:
            self.btn_cancelar_enriquecer.setEnabled(False)
            self.enriquecer_worker.cancelar()

    def _ao_progresso_enriquecimento(
        self, posicao: int, total: int, status: str
    ) -> None:
        if total > 0:
            self.progresso_fornecedores.setValue(int(posicao * 100 / total))
        if posicao == 1 or posicao % 20 == 0 or posicao == total:
            self.estado_fornecedores.setText(
                f"Consultando a BrasilAPI: {posicao}/{total} · {status[:90]}"
            )

    def _ao_concluir_enriquecimento(self, resumo) -> None:
        self.progresso_fornecedores.setValue(100)
        texto = (
            f"Enriquecimento concluído: {format_int(resumo.get('encontrados'))} "
            f"cadastros encontrados, {format_int(resumo.get('nao_encontrados'))} "
            f"não localizados, {format_int(resumo.get('erros'))} erros, "
            f"{format_int(resumo.get('socios'))} vínculos de sócios."
        )
        if resumo.get("cancelado"):
            texto += " Execução interrompida; retome quando quiser."
        self.estado_fornecedores.setText(texto)
        self._atualizar_estado_fornecedores()
        QMessageBox.information(self, "Fornecedores", texto)

    def _ao_falhar_enriquecimento(self, mensagem: str) -> None:
        self.estado_fornecedores.setText(f"Falha no enriquecimento: {mensagem}")
        QMessageBox.critical(self, "Fornecedores", mensagem)

    def _finalizar_enriquecimento(self) -> None:
        self.btn_enriquecer.setEnabled(not self.demo)
        self.btn_cancelar_enriquecer.setVisible(False)
        self.progresso_fornecedores.setVisible(False)
        if self.enriquecer_worker is not None:
            self.enriquecer_worker.deleteLater()
            self.enriquecer_worker = None
        self.refresh()

    # -------------------------------------------------------- sincronização
    def iniciar_sincronizacao(self) -> None:
        anos = [int(c.text()) for c in self.checks_anos if c.isChecked()]
        if not anos:
            QMessageBox.warning(self, "Anos", "Selecione ao menos um ano para sincronizar.")
            return
        fontes = []
        if self.chk_camara.isChecked():
            fontes.append("camara")
        if self.chk_senado.isChecked():
            fontes.append("senado")
        if not fontes:
            QMessageBox.warning(self, "Fontes", "Selecione ao menos uma fonte de dados.")
            return

        self.progresso.setRange(0, 100)
        self.progresso.setValue(0)
        self.status_sync.setText("Iniciando sincronização…")
        self.log_view.clear()
        self.btn_sincronizar.setEnabled(False)
        self.btn_cancelar.setVisible(True)
        self.btn_cancelar.setEnabled(True)
        self.tempo_label.setText("")

        self.worker = SyncWorker(
            self.repo, self.settings, anos, fontes, self.chk_parlamentares.isChecked(), self
        )
        self.worker.progresso.connect(self._ao_progresso)
        self.worker.registro.connect(self._log)
        self.worker.concluido.connect(self._ao_concluir)
        self.worker.falhou.connect(self._ao_falhar)
        self.worker.cancelado.connect(self._ao_cancelar)
        self.worker.finished.connect(self._finalizar_worker)
        self.worker.start()

    def cancelar_sincronizacao(self) -> None:
        if self.worker is not None:
            self.btn_cancelar.setEnabled(False)
            self.worker.cancelar()

    def _ao_progresso(self, progresso: Progresso) -> None:
        if progresso.total > 0:
            if self.progresso.maximum() == 0:
                self.progresso.setRange(0, 100)
            self.progresso.setValue(int(progresso.percentual))
            self.status_sync.setText(
                f"{progresso.mensagem}  ·  {progresso.atual}/{progresso.total} "
                f"({progresso.percentual:.0f}%)"
            )
        else:
            if self.progresso.maximum() != 0:
                self.progresso.setRange(0, 0)
            self.status_sync.setText(progresso.mensagem)
        self._log(progresso.mensagem)

    def _log(self, mensagem: str) -> None:
        if not mensagem:
            return
        self.log_view.appendPlainText(mensagem)

    def _ao_concluir(self, stats) -> None:
        self.progresso.setRange(0, 100)
        self.progresso.setValue(100)
        resumo = (
            f"Sincronização concluída em {stats.duracao_segundos:.1f}s · "
            f"{format_int(stats.despesas_novas)} novas · "
            f"{format_int(stats.despesas_atualizadas)} atualizadas · "
            f"{format_int(stats.erros)} erros"
        )
        self.status_sync.setText(resumo)
        self._log(resumo)
        if stats.detalhes_erros:
            for erro in stats.detalhes_erros[:10]:
                self._log(f"  ! {erro}")
        self.tempo_label.setText(f"{stats.despesas_processadas:,} registros processados".replace(",", "."))
        if stats.erros and stats.erros >= stats.despesas_processadas and stats.despesas_processadas == 0:
            self._mostrar_banner(
                "Nenhum dado foi importado. Verifique a conexão com a internet e tente novamente."
            )
        self.refresh()
        if self.ao_concluir is not None:
            try:
                self.ao_concluir(stats)
            except TypeError:
                self.ao_concluir()
        QMessageBox.information(self, "Sincronização", resumo)

    def _ao_falhar(self, mensagem: str) -> None:
        self.progresso.setRange(0, 100)
        self.status_sync.setText(f"Falha: {mensagem}")
        self._mostrar_banner(f"Falha na sincronização: {mensagem}", erro=True)
        self._log(f"Falha: {mensagem}")
        QMessageBox.critical(self, "Erro na sincronização", mensagem)

    def _ao_cancelar(self) -> None:
        self.status_sync.setText("Sincronização cancelada pelo usuário.")
        self._log("Sincronização cancelada.")

    def _finalizar_worker(self) -> None:
        self.btn_sincronizar.setEnabled(not self.demo)
        self.btn_cancelar.setVisible(False)
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None

    def encerrar(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancelar()
            self.worker.wait(8000)
        if self.enriquecer_worker is not None and self.enriquecer_worker.isRunning():
            self.enriquecer_worker.cancelar()
            self.enriquecer_worker.wait(8000)
