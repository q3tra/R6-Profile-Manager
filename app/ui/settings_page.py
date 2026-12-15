"""Page Paramètres : données, sauvegardes et restauration guidée, journal, à propos et mises à jour."""
from __future__ import annotations

import platform
import sqlite3
import threading
from pathlib import Path
from typing import Callable

import PySide6
from PySide6.QtCore import QProcess, Qt, QThread, QUrl, Signal, qVersion
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..bootstrap import AppContext
from ..domain.errors import DomainError, ValidationError
from ..infra import paths
from ..services.backup_service import BackupEntry
from ..services.settings_service import BACKUP_KEEP_MAX, BACKUP_KEEP_MIN
from ..services.update_service import Release, UpdateCheck, UpdateError


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size} o"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} Ko"
    return f"{size / 1048576:.1f} Mo"


def describe_backup(entry: BackupEntry) -> str:
    when = entry.created.strftime("%d/%m/%Y %H:%M") if entry.kind != "daily" else entry.created.strftime("%d/%m/%Y")
    head = f"{when}  ·  {entry.kind_label}  ·  {human_size(entry.size)}"
    if entry.problem:
        return f"{head}\n⚠ Non restaurable : {entry.problem}"
    return f"{head}\n{entry.presets} preset(s)  ·  schéma V{entry.schema_version}"


class _Task(QThread):
    """Exécute une opération réseau hors du fil de l'interface."""
    progressed = Signal(int, int)
    done = Signal(object)            # résultat, ou l'exception levée

    def __init__(self, work, parent: QWidget | None = None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.work = work
        self.cancel = threading.Event()

    def run(self) -> None:
        try:
            result = self.work(self)
        except Exception as exc:  # noqa: BLE001 — remonté à l'interface
            result = exc
        self.done.emit(result)


def _label(text: str, name: str, selectable: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    if selectable:
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def _section(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("panel")
    box = QVBoxLayout(frame)
    box.addWidget(_label(title, "eyebrow"))
    return frame, box


class SettingsPage(QWidget):
    restored = Signal()
    status_message = Signal(str)

    def __init__(self, ctx: AppContext, confirm_discard: Callable[[], bool] = lambda: True,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.confirm_discard = confirm_discard
        outer = QVBoxLayout(self)
        outer.setContentsMargins(15, 18, 15, 15)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        host.setObjectName("formHost")
        grid = QGridLayout(host)
        grid.setSpacing(15)
        grid.addWidget(self._build_data(), 0, 0)
        grid.addWidget(self._build_log(), 1, 0)
        grid.addWidget(self._build_about(), 2, 0)
        grid.addWidget(self._build_backups(), 0, 1, 3, 1)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 3)
        grid.setRowStretch(2, 1)
        scroll.setWidget(host)
        outer.addWidget(scroll)
        self.refresh()

    # --- Points d'interaction (remplaçables dans les tests) ----------------------------------

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def inform(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def launch_installer(self, path: Path) -> bool:
        """Ouvre l'installateur vérifié, détaché de l'application (qui se ferme ensuite)."""
        result = QProcess.startDetached(str(path), [])
        return bool(result[0] if isinstance(result, tuple) else result)

    def quit_app(self) -> None:
        QApplication.quit()

    def open_folder(self, path: Path) -> None:
        """Ouvre un dossier local dans l'Explorateur (jamais une adresse web)."""
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # --- Construction ------------------------------------------------------------------------

    def _build_data(self) -> QFrame:
        frame, box = _section("DONNÉES")
        self.db_label = _label("", "meta", selectable=True)
        self.counts_label = _label("", "muted")
        box.addWidget(self.db_label)
        box.addWidget(self.counts_label)
        box.addWidget(_label(f"Pour placer les données ailleurs, définis la variable d'environnement "
                             f"{paths.ENV_DATA_DIR} avant de lancer l'application.", "meta"))
        button = QPushButton("Ouvrir le dossier des données")
        button.clicked.connect(lambda: self.open_folder(self.ctx.db.path.parent))
        box.addWidget(button, alignment=Qt.AlignLeft)
        return frame

    def _build_log(self) -> QFrame:
        frame, box = _section("JOURNAL")
        self.log_label = _label("", "meta", selectable=True)
        box.addWidget(self.log_label)
        box.addWidget(_label("Démarrage, mises à jour, sauvegardes, imports et exports, erreurs : uniquement des "
                             "nombres et des noms de fichiers techniques, jamais le nom ni le contenu de tes "
                             "presets. 4 fichiers de 1 Mo au plus.", "meta"))
        button = QPushButton("Ouvrir le dossier des journaux")
        button.clicked.connect(lambda: self.open_folder(paths.logs_dir_for(self.ctx.db.path)))
        box.addWidget(button, alignment=Qt.AlignLeft)
        return frame

    def _build_about(self) -> QFrame:
        frame, box = _section("À PROPOS ET MISES À JOUR")
        self.about_label = _label("", "muted", selectable=True)
        box.addWidget(self.about_label)
        box.addWidget(_label("Fonctionne hors ligne, sans télémétrie. Internet n'est utilisé que lorsque tu le "
                             "demandes : « Compléter les images manquantes » et « Rechercher une mise à jour ». "
                             "N'interagit ni avec le jeu ni avec d'autres logiciels (voir docs/COMPATIBILITY.md).",
                             "meta"))
        row = QHBoxLayout()
        self.update_btn = QPushButton("Rechercher une mise à jour")
        self.update_btn.clicked.connect(self.check_updates)
        self.update_cancel_btn = QPushButton("Annuler")
        self.update_cancel_btn.clicked.connect(self.cancel_update)
        self.update_cancel_btn.hide()
        row.addWidget(self.update_btn)
        row.addWidget(self.update_cancel_btn)
        row.addStretch()
        box.addLayout(row)
        self.update_progress = QProgressBar()
        self.update_progress.hide()
        box.addWidget(self.update_progress)
        self.update_label = _label("", "meta", selectable=True)
        box.addWidget(self.update_label)
        self._task: _Task | None = None
        updates = self.ctx.updates
        if updates is None or not updates.configured:
            self.update_btn.setEnabled(False)
            self.update_label.setText("Mises à jour en ligne non configurées dans cette version.")
        else:
            self.update_label.setText(f"Versions publiées sur {updates.releases_page} (contacté seulement quand tu "
                                      "cliques). L'installateur est vérifié avant d'être lancé.")
        box.addStretch()
        return frame

    def _build_backups(self) -> QFrame:
        frame, box = _section("SAUVEGARDES")
        row = QHBoxLayout()
        keep_label = _label("Sauvegardes quotidiennes conservées", "muted")
        keep_label.setWordWrap(False)
        row.addWidget(keep_label)
        self.keep_spin = QSpinBox()
        self.keep_spin.setRange(BACKUP_KEEP_MIN, BACKUP_KEEP_MAX)
        self.keep_spin.setValue(self.ctx.settings.backup_keep())
        self.keep_spin.valueChanged.connect(self.set_backup_keep)
        row.addWidget(self.keep_spin)
        row.addStretch()
        box.addLayout(row)
        box.addWidget(_label("Une copie de la base est faite au premier démarrage de chaque jour. Le nombre choisi "
                             "s'applique au prochain démarrage. Les images ne sont pas incluses : copie aussi le "
                             "dossier « images » pour les conserver.", "meta"))
        self.backup_list = QListWidget()
        self.backup_list.currentRowChanged.connect(self._update_buttons)
        box.addWidget(self.backup_list, 1)
        self.backup_empty = _label("Aucune sauvegarde pour l'instant.", "empty")
        self.backup_empty.setAlignment(Qt.AlignCenter)
        box.addWidget(self.backup_empty)
        row = QHBoxLayout()
        self.backup_now_btn = QPushButton("Sauvegarder maintenant")
        self.backup_now_btn.clicked.connect(self.backup_now)
        self.restore_btn = QPushButton("Restaurer cette sauvegarde…")
        self.restore_btn.setObjectName("primary")
        self.restore_btn.clicked.connect(self.restore_selected)
        open_btn = QPushButton("Ouvrir le dossier")
        open_btn.clicked.connect(lambda: self.open_folder(self.ctx.backups.backups_dir))
        row.addWidget(self.backup_now_btn)
        row.addWidget(self.restore_btn)
        row.addStretch()
        row.addWidget(open_btn)
        box.addLayout(row)
        return frame

    # --- Affichage ---------------------------------------------------------------------------

    def refresh(self) -> None:
        db_path = self.ctx.db.path
        size = db_path.stat().st_size if db_path.exists() else 0
        self.db_label.setText(f"Base : {db_path}  ({human_size(size)})")
        trashed = self.ctx.presets.count_trashed()
        self.counts_label.setText(f"{self.ctx.presets.count()} preset(s)"
                                  + (f", et {trashed} dans la corbeille" if trashed else ""))
        self.log_label.setText(f"Dossier : {paths.logs_dir_for(db_path)}")
        info = self.ctx.catalog.info()
        self.about_label.setText(
            f"R6 Profile Manager {__version__}\n"
            f"Catalogue : {info.catalog_version if info else 'aucun'}\n"
            f"Python {platform.python_version()}  ·  PySide6 {PySide6.__version__}  ·  Qt {qVersion()}  ·  "
            f"SQLite {sqlite3.sqlite_version}\n{platform.system()} {platform.release()} ({platform.version()})")
        self._reload_backups()

    def _reload_backups(self) -> None:
        self._entries = self.ctx.backups.list()
        self.backup_list.clear()
        for entry in self._entries:
            item = QListWidgetItem(describe_backup(entry))
            item.setToolTip(str(entry.path))
            if not entry.restorable:
                item.setForeground(Qt.gray)
            self.backup_list.addItem(item)
        self.backup_empty.setVisible(not self._entries)
        self.backup_list.setVisible(bool(self._entries))
        if self._entries:
            self.backup_list.setCurrentRow(0)
        self._update_buttons()

    def selected_entry(self) -> BackupEntry | None:
        row = self.backup_list.currentRow()
        return self._entries[row] if 0 <= row < len(self._entries) else None

    def _update_buttons(self, *_: object) -> None:
        entry = self.selected_entry()
        self.restore_btn.setEnabled(entry is not None and entry.restorable)

    # --- Mises à jour ---------------------------------------------------------------------------

    @property
    def update_busy(self) -> bool:
        return self._task is not None

    def _start(self, work, on_done, message: str) -> None:  # noqa: ANN001
        self._task = _Task(work, self)
        self._task.progressed.connect(self._on_update_progress)
        self._task.done.connect(lambda result: self._finish(result, on_done))
        self.update_btn.setEnabled(False)
        self.update_label.setText(message)
        self._task.start()

    def _finish(self, result: object, on_done) -> None:  # noqa: ANN001
        task, self._task = self._task, None
        if task is not None:
            task.wait()
        self.update_btn.setEnabled(True)
        self.update_cancel_btn.hide()
        self.update_progress.hide()
        if isinstance(result, UpdateError):
            self.update_label.setText(f"Mise à jour impossible : {result}")
            self.warn("Mise à jour impossible", str(result))
            return
        if isinstance(result, Exception):
            self.update_label.setText(f"Mise à jour impossible : erreur inattendue ({type(result).__name__}).")
            self.warn("Mise à jour impossible", f"Erreur inattendue : {result}")
            return
        on_done(result)

    def check_updates(self) -> bool:
        updates = self.ctx.updates
        if self.update_busy or updates is None or not updates.configured:
            return False
        self._start(lambda _task: updates.check(), self._on_checked, "Recherche de la dernière version sur GitHub…")
        return True

    def _on_checked(self, check: UpdateCheck) -> None:
        latest = check.latest
        if not check.available:
            self.update_label.setText(f"Tu as la dernière version ({check.current}).")
            self.status_message.emit("Aucune mise à jour disponible")
            return
        self.update_label.setText(f"Version {latest.version} disponible (installée : {check.current}).")
        notes = f"\n\nNouveautés :\n{latest.notes}" if latest.notes else ""
        if not self.confirm("Mise à jour disponible",
                            f"La version {latest.version} est disponible"
                            + (f", publiée le {latest.published_at}" if latest.published_at else "")
                            + f". Tu as la {check.current}.\n\nTélécharger l'installateur "
                            f"({human_size(latest.installer_size)}) et le vérifier ?{notes}"):
            return
        self.download_update(latest)

    def download_update(self, release: Release) -> bool:
        updates = self.ctx.updates
        if self.update_busy or updates is None:
            return False
        self.update_progress.setRange(0, max(1, release.installer_size))
        self.update_progress.setValue(0)
        self.update_progress.show()
        self.update_cancel_btn.show()
        self._start(lambda task: updates.download(release, task.progressed.emit, task.cancel.is_set),
                    lambda path: self._on_downloaded(release, path),
                    f"Téléchargement de la version {release.version}…")
        return True

    def _on_update_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.update_progress.setRange(0, total)
        self.update_progress.setValue(min(done, self.update_progress.maximum()))

    def cancel_update(self) -> None:
        if self._task is not None:
            self._task.cancel.set()

    def _on_downloaded(self, release: Release, path: Path) -> None:
        self.update_label.setText(f"Installateur {release.version} téléchargé et vérifié (empreinte SHA-256).")
        if not self.confirm_discard():
            return
        if not self.confirm("Installer la mise à jour",
                            f"L'application va se fermer et l'installateur de la version {release.version} "
                            "s'ouvrir. Suis ses étapes : tes presets, images et sauvegardes sont conservés."):
            return
        if not self.launch_installer(path):
            self.warn("Mise à jour impossible", f"L'installateur n'a pas pu être lancé :\n{path}")
            return
        self.quit_app()

    # --- Actions -----------------------------------------------------------------------------

    def set_backup_keep(self, value: int) -> None:
        try:
            self.ctx.settings.set_backup_keep(value)
        except ValidationError as exc:
            self.warn("Réglage refusé", "\n".join(exc.messages))
            return
        self.status_message.emit(f"{value} sauvegarde(s) quotidienne(s) conservée(s)")

    def backup_now(self) -> None:
        try:
            path = self.ctx.backups.create_manual()
        except DomainError as exc:
            self.warn("Sauvegarde impossible", str(exc))
            return
        self._reload_backups()
        self.status_message.emit(f"Sauvegarde créée : {path.name}")

    def restore_selected(self) -> bool:
        entry = self.selected_entry()
        if entry is None or not entry.restorable:
            return False
        if not self.confirm_discard():
            return False
        when = entry.created.strftime("%d/%m/%Y %H:%M")
        if not self.confirm("Restaurer une sauvegarde",
                            f"Remplacer toutes tes données actuelles par la sauvegarde du {when} "
                            f"({entry.presets} preset(s)) ?\n\nL'état actuel est d'abord copié dans les "
                            "sauvegardes (type « Avant restauration ») : tu pourras revenir en arrière.\n"
                            "Les images ne font pas partie des sauvegardes."):
            return False
        try:
            result = self.ctx.backups.restore(entry.path)
        except ValidationError as exc:
            self.warn("Restauration impossible", "\n".join(exc.messages))
            return False
        except DomainError as exc:
            self.warn("Restauration impossible", str(exc))
            return False
        self.restored.emit()
        self.refresh()
        self.inform("Sauvegarde restaurée",
                    f"Données restaurées depuis la sauvegarde du {when}.\n"
                    f"L'état précédent est conservé dans :\n{result.safety_copy.name}")
        return True
