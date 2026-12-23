"""Janela principal com navegação lateral e integração das páginas."""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.config import APP_TITLE, APP_VERSION, DatabaseConfig, Settings
from src.database.connection import Database, DatabaseError
from src.database.repository import Repository
from src.ui import theme
from src.ui.dialogs.profile import ProfileDialog
from src.ui.pages.alertas import AlertasPage
from src.ui.pages.audit import AuditPage
from src.ui.pages.categories import CategoriesPage
from src.ui.pages.dashboard import DashboardPage
from src.ui.pages.explorer import ExplorerPage
from src.ui.pages.sync import SyncPage
from src.utils.formatting import format_int

logger = logging.getLogger("corrupoliticos.ui")


class LogoMark(QWidget):
    def __init__(self, size: int = 34, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self._size, self._size)
        gradient = QLinearGradient(0, 0, self._size, self._size)
        gradient.setColorAt(0.0, QColor("#00E0A1"))
        gradient.setColorAt(1.0, QColor("#00A374"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(rect, 9, 9)

        painter.setBrush(QColor("#04140E"))
        largura = self._size * 0.13
        alturas = (0.24, 0.42, 0.32)
        x = self._size * 0.24
        for altura in alturas:
            h = self._size * altura
            painter.drawRoundedRect(
                QRectF(x, self._size - self._size * 0.22 - h, largura, h),
                largura / 2,
                largura / 2,
            )
            x += largura + self._size * 0.09


class MainWindow(QMainWindow):
    def __init__(self, repo, settings: Settings, *, demo: bool = False) -> None:
        super().__init__()
        self.repo = repo
        self.settings = settings
        self.demo = demo
        self.setWindowTitle(f"{APP_TITLE}{' — Demonstração' if demo else ''}")
        self.resize(1440, 900)
        self.setMinimumSize(1180, 760)
        icone = theme.project_icon()
        if icone:
            self.setWindowIcon(QIcon(icone))
        self._construir()
        self._ir(0)
        self._atualizar_contadores()
        if demo:
            logger.info("Modo demonstração iniciado com %d despesas fictícias", repo.contar_despesas())
        else:
            # Primeiro uso: leva direto para a sincronização, onde os dados
            # oficiais são baixados.
            try:
                if repo.contar_despesas() == 0:
                    logger.info("Banco vazio: abrindo a tela de sincronização")
                    self._ir(self.indice_sync)
            except Exception:  # noqa: BLE001
                logger.exception("Falha ao verificar se o banco está vazio")

    # ---------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QWidget()
        raiz.setObjectName("root")
        self.setCentralWidget(raiz)
        layout = QHBoxLayout(raiz)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._sidebar())

        self.stack = QStackedWidget()
        self.pagina_dashboard = DashboardPage(self.repo)
        self.pagina_explorer = ExplorerPage(self.repo)
        self.pagina_categorias = CategoriesPage(self.repo)
        self.pagina_auditoria = AuditPage(self.repo, self.settings)
        self.pagina_alertas = AlertasPage(self.repo)
        self.pagina_sync = SyncPage(
            self.repo,
            self.settings,
            demo=self.demo,
            reconectar=None if self.demo else self.reconectar,
            ao_concluir=self._ao_sincronizar,
        )

        self.pagina_dashboard.abrir_perfil.connect(self.abrir_perfil)
        self.pagina_dashboard.ver_categorias.connect(lambda: self._ir(2))
        self.pagina_explorer.abrir_perfil.connect(self.abrir_perfil)
        self.pagina_categorias.abrir_perfil.connect(self.abrir_perfil)
        self.pagina_auditoria.abrir_perfil.connect(self.abrir_perfil)
        self.pagina_auditoria.abrir_perfil_indicio.connect(self.abrir_perfil_indicio)

        self.paginas = [
            self.pagina_dashboard,
            self.pagina_explorer,
            self.pagina_categorias,
            self.pagina_auditoria,
            self.pagina_alertas,
            self.pagina_sync,
        ]
        self.indice_sync = self.paginas.index(self.pagina_sync)
        for pagina in self.paginas:
            self.stack.addWidget(pagina)
        layout.addWidget(self.stack, 1)

        if self.demo:
            self.pagina_dashboard.set_demo(True)

    def _sidebar(self) -> QWidget:
        barra = QWidget()
        barra.setObjectName("sidebar")
        barra.setFixedWidth(238)
        layout = QVBoxLayout(barra)
        layout.setContentsMargins(0, 22, 0, 18)
        layout.setSpacing(0)

        marca = QHBoxLayout()
        marca.setContentsMargins(20, 0, 16, 0)
        marca.setSpacing(11)
        marca.addWidget(LogoMark(34))
        textos = QVBoxLayout()
        textos.setSpacing(0)
        titulo = QLabel("Corrupoliticos")
        titulo.setObjectName("brandTitle")
        textos.addWidget(titulo)
        sub = QLabel("TRANSPARÊNCIA PÚBLICA")
        sub.setObjectName("brandSub")
        textos.addWidget(sub)
        marca.addLayout(textos)
        marca.addStretch(1)
        layout.addLayout(marca)
        layout.addSpacing(26)

        secao = QLabel("NAVEGAÇÃO")
        secao.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px; font-weight: 700;"
            "letter-spacing: 1.4px; padding-left: 21px;"
        )
        layout.addWidget(secao)
        layout.addSpacing(8)

        self.grupo = QButtonGroup(self)
        self.grupo.setExclusive(True)
        itens = [
            ("Visão Geral", "Dashboard com totais e ranking"),
            ("Parlamentares", "Explorar deputados e senadores"),
            ("Tipos de Gasto", "Análise por categoria"),
            ("Auditoria", "Indícios automáticos e prioridades de fiscalização"),
            ("Alertas", "Alertas proativos de novas notas e indícios"),
            ("Sincronização", "Configurar MySQL e baixar dados"),
        ]
        self.botoes: list[QPushButton] = []
        for idx, (rotulo, dica) in enumerate(itens):
            botao = QPushButton(f"   {rotulo}")
            botao.setCheckable(True)
            botao.setProperty("nav", "true")
            botao.setToolTip(dica)
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            botao.setFixedHeight(42)
            botao.clicked.connect(lambda _checked=False, i=idx: self._ir(i))
            self.grupo.addButton(botao, idx)
            self.botoes.append(botao)
            layout.addWidget(botao)

        layout.addStretch(1)

        rodape = QWidget()
        rodape_layout = QVBoxLayout(rodape)
        rodape_layout.setContentsMargins(20, 12, 18, 0)
        rodape_layout.setSpacing(6)
        divisor = QFrame()
        divisor.setObjectName("separator")
        divisor.setFixedHeight(1)
        rodape_layout.addWidget(divisor)

        status_linha = QHBoxLayout()
        status_linha.setSpacing(8)
        self.status_dot = QLabel()
        self.status_dot.setFixedSize(7, 7)
        self.status_dot.setStyleSheet(
            f"background: {theme.AMBER if self.demo else theme.ACCENT}; border-radius: 3px;"
        )
        status_linha.addWidget(self.status_dot)
        self.status_texto = QLabel("Demonstração" if self.demo else "MySQL conectado")
        self.status_texto.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        status_linha.addWidget(self.status_texto)
        status_linha.addStretch(1)
        rodape_layout.addLayout(status_linha)

        self.contador_label = QLabel("Carregando…")
        self.contador_label.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 10px;")
        self.contador_label.setWordWrap(True)
        rodape_layout.addWidget(self.contador_label)

        self.host_label = QLabel(
            "dados fictícios" if self.demo else f"{self.settings.db.host}/{self.settings.db.database}"
        )
        self.host_label.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 10px;")
        rodape_layout.addWidget(self.host_label)

        versao = QLabel(f"versão {APP_VERSION}")
        versao.setStyleSheet(f"color: #3E4C5E; font-size: 9px;")
        rodape_layout.addWidget(versao)
        layout.addWidget(rodape)
        return barra

    # ------------------------------------------------------------- navegação
    def _ir(self, indice: int) -> None:
        if not 0 <= indice < len(self.paginas):
            return
        self.stack.setCurrentIndex(indice)
        if 0 <= indice < len(self.botoes):
            self.botoes[indice].setChecked(True)
        pagina = self.paginas[indice]
        try:
            if hasattr(pagina, "ao_exibir"):
                pagina.ao_exibir()
            elif hasattr(pagina, "refresh"):
                pagina.refresh()
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao atualizar a página %s", indice)

    # ---------------------------------------------------------------- ações
    def abrir_perfil(self, parlamentar_id: int) -> None:
        try:
            dialogo = ProfileDialog(self.repo, parlamentar_id, self)
            dialogo.exec()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha ao abrir perfil %s", parlamentar_id)
            QMessageBox.critical(self, "Erro", f"Não foi possível abrir o perfil: {exc}")

    def abrir_perfil_indicio(
        self,
        parlamentar_id: int,
        indicios=None,
        despesa_id=None,
        ano=None,
        mes=None,
    ) -> None:
        try:
            dialogo = ProfileDialog(
                self.repo,
                parlamentar_id,
                self,
                ano=ano,
                mes=mes,
                indicios=indicios,
                despesa_id=despesa_id,
            )
            dialogo.exec()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha ao abrir perfil com indícios %s", parlamentar_id)
            QMessageBox.critical(self, "Erro", f"Não foi possível abrir o perfil: {exc}")

    def reconectar(self, cfg: DatabaseConfig) -> tuple[bool, str]:
        banco = Database(cfg)
        try:
            banco.connect()
        except DatabaseError as exc:
            return False, str(exc)
        except Exception as exc:  # noqa: BLE001
            return False, f"Erro inesperado ao conectar: {exc}"

        self.repo = Repository(banco)
        self.settings.db = cfg
        self.host_label.setText(f"{cfg.host}/{cfg.database}")
        self.status_dot.setStyleSheet(f"background: {theme.ACCENT}; border-radius: 3px;")
        self.status_texto.setText("MySQL conectado")
        try:
            self.settings.save_database(cfg)
        except OSError:
            logger.warning("Não foi possível salvar a configuração do banco", exc_info=True)

        for pagina in self.paginas:
            pagina.repo = self.repo
        self._atualizar_contadores()
        self.pagina_explorer.recarregar_opcoes()
        self.pagina_categorias.recarregar_opcoes()
        self.pagina_dashboard.refresh()
        self.pagina_auditoria.recarregar()
        return True, f"Conectado a {cfg.host}:{cfg.port}/{cfg.database}. Configuração salva."

    def _ao_sincronizar(self, stats=None) -> None:
        self._atualizar_contadores()
        self.pagina_dashboard.refresh()
        if self.stack.currentWidget() is self.pagina_explorer:
            self.pagina_explorer.ao_exibir()
        if self.stack.currentWidget() is self.pagina_categorias:
            self.pagina_categorias.ao_exibir()
        self.pagina_auditoria.recarregar()
        self.pagina_alertas.refresh()
        # Alertas proativos
        try:
            from src.services.alertas import registrar_sync, detectar_novos_indicios

            fonte = getattr(stats, "fonte", None) or "ambos"
            ano = getattr(stats, "ano", None)
            novas = int(getattr(stats, "despesas_novas", 0) or 0)
            atualizadas = int(getattr(stats, "despesas_atualizadas", 0) or 0)
            erros = int(getattr(stats, "erros", 0) or 0)
            registrar_sync(
                self.repo, fonte=fonte, ano=ano, novas=novas,
                atualizadas=atualizadas, erros=erros,
            )
            detectar_novos_indicios(self.repo, ano=ano)
        except Exception:  # noqa: BLE001
            pass

    def _atualizar_contadores(self) -> None:
        try:
            despesas = self.repo.contar_despesas()
            parlamentares = self.repo.contar_parlamentares()
            texto = f"{format_int(parlamentares)} parlamentares · {format_int(despesas)} despesas"
            try:
                nao_lidos = self.repo.contar_alertas_nao_lidos()
                if nao_lidos:
                    texto += f" · {format_int(nao_lidos)} alerta(s)"
            except Exception:  # noqa: BLE001
                pass
            self.contador_label.setText(texto)
        except Exception:  # noqa: BLE001
            self.contador_label.setText("Banco indisponível")

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            self.pagina_sync.encerrar()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.pagina_auditoria.encerrar()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)
