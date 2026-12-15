"""Fenêtre principale : en-tête, navigation horizontale, pied de page."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QTabWidget, QVBoxLayout, QWidget

from .. import APP_NAME, __version__
from ..bootstrap import AppContext
from .catalog_page import CatalogPage
from .diagnostic_page import DiagnosticPage
from .library_page import LibraryPage
from .settings_page import SettingsPage
from .theme import STYLE

IDLE_STATUS = "BASE LOCALE  •  PRÊTE"
STATUS_DURATION_MS = 5000


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(APP_NAME)
        self.resize(1240, 790)
        self.setMinimumSize(980, 650)
        self.setStyleSheet(STYLE)
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(lambda: self.status.setText(IDLE_STATUS))
        self._build()
        if ctx.backup and ctx.backup.error:
            self.show_status("Sauvegarde du jour impossible : voir le journal")
        elif ctx.purged_from_trash:
            self.show_status(f"{ctx.purged_from_trash} preset(s) de plus de 30 jours retiré(s) de la corbeille")
        elif ctx.catalog_update and ctx.catalog_update.current_version:
            self.show_status(f"Catalogue mis à jour : version {ctx.catalog_update.new_version}")
        elif ctx.migration.migrated and ctx.migration.from_version > 0:
            self.show_status(f"BASE MISE À JOUR (V{ctx.migration.from_version} → V{ctx.migration.to_version})")

    def _build(self) -> None:
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 18, 22, 20)
        outer.setSpacing(15)
        header = QHBoxLayout()
        brand = QVBoxLayout()
        logo = QLabel("R6  /  PROFILE MANAGER")
        logo.setStyleSheet("font-size:21pt;font-weight:800;color:#ffffff;")
        sub = QLabel("ESPACE DE CONFIGURATION")
        sub.setObjectName("eyebrow")
        brand.addWidget(logo)
        brand.addWidget(sub)
        header.addLayout(brand)
        header.addStretch()
        self.status = QLabel(IDLE_STATUS)
        self.status.setObjectName("muted")
        header.addWidget(self.status)
        outer.addLayout(header)

        self.library = LibraryPage(self.ctx)
        self.catalog = CatalogPage(self.ctx)
        self.library.status_message.connect(self.show_status)
        self.library.data_changed.connect(self.catalog.refresh)
        self.catalog.catalog_changed.connect(self._on_catalog_changed)
        self.catalog.attachments_changed.connect(self.library.reload_catalog)
        self.catalog.attachments_changed.connect(self.library.refresh_list)
        self.catalog.images_changed.connect(self.library.refresh_list)
        self.catalog.images_changed.connect(self.library.refresh_image)
        self.catalog.new_preset_requested.connect(self.new_preset_for)
        self.settings = SettingsPage(self.ctx, confirm_discard=self.library.confirm_discard)
        self.settings.status_message.connect(self.show_status)
        self.settings.restored.connect(self.reload_all)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.library, "Bibliothèque")
        self.tabs.addTab(self.catalog, "Catalogue")
        self.tabs.addTab(self.settings, "Paramètres")
        self.diagnostic = DiagnosticPage(self.ctx)
        self.diagnostic.status_message.connect(self.show_status)
        self.tabs.addTab(self.diagnostic, "Diagnostic")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        outer.addWidget(self.tabs, 1)

        footer = QLabel(f"{APP_NAME.upper()}  •  V{__version__}  •  DONNÉES LOCALES : {self.ctx.db.path}")
        footer.setObjectName("muted")
        outer.addWidget(footer)
        self.setCentralWidget(root)

    def _on_tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.settings:
            self.settings.refresh()   # nombres et liste des sauvegardes relus à chaque affichage
        elif self.tabs.widget(index) is self.diagnostic:
            self.diagnostic.refresh()

    def new_preset_for(self, operator_id: int) -> bool:
        """Depuis une carte du Catalogue : ouvre l'éditeur de la Bibliothèque prérempli."""
        if not self.library.new_preset_for(operator_id):
            return False
        self.tabs.setCurrentWidget(self.library)
        self.library.name.setFocus()
        return True

    def reload_all(self) -> None:
        """Après une restauration : toutes les pages relisent la base."""
        self.library.reset_after_restore()
        self.catalog.refresh()
        self.show_status("Sauvegarde restaurée")

    def _on_catalog_changed(self) -> None:
        self.library.reload_catalog()
        self.library.refresh_list()
        self.show_status("Catalogue mis à jour")

    def show_status(self, message: str) -> None:
        self.status.setText(message.upper())
        self._status_timer.start(STATUS_DURATION_MS)

    def closeEvent(self, event) -> None:  # noqa: N802 (API Qt)
        if self.library.is_dirty() and not self.library.confirm(
                "Modifications non enregistrées", "Quitter sans enregistrer le preset en cours ?"):
            event.ignore()
            return
        event.accept()
