"""Fenêtres secondaires : historique d'un preset, corbeille."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QTextBrowser, QVBoxLayout)

from ..bootstrap import AppContext
from ..domain.errors import DomainError, ValidationError
from ..domain.history import changes, snapshot_of
from ..services.preset_service import TRASH_RETENTION_DAYS
from .formatting import local_datetime


def _label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


class _Dialog(QDialog):
    """Base commune : points d'interaction remplaçables dans les tests."""

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)


class HistoryDialog(_Dialog):
    """Versions d'un preset, comparées à son contenu actuel ; restauration d'une version."""

    def __init__(self, ctx: AppContext, preset_id: int, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.preset_id = preset_id
        self.restored = False
        self.setWindowTitle("Historique du preset")
        self.resize(760, 460)
        layout = QVBoxLayout(self)
        layout.addWidget(_label("HISTORIQUE", "eyebrow"))
        self.title = _label("", "title")
        layout.addWidget(self.title)
        layout.addWidget(_label("Chaque enregistrement crée une version. Restaurer une version en crée une "
                                "nouvelle : l'historique n'est jamais réécrit.", "meta"))
        body = QHBoxLayout()
        self.versions = QListWidget()
        self.versions.currentRowChanged.connect(self._show_selected)
        body.addWidget(self.versions, 2)
        self.details = QTextBrowser()
        self.details.setOpenLinks(False)
        body.addWidget(self.details, 3)
        layout.addLayout(body, 1)
        row = QHBoxLayout()
        row.addStretch()
        self.restore_btn = QPushButton("Restaurer cette version")
        self.restore_btn.setObjectName("primary")
        self.restore_btn.clicked.connect(self.restore_selected)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        row.addWidget(self.restore_btn)
        row.addWidget(close)
        layout.addLayout(row)
        self.reload()

    def reload(self) -> None:
        preset = self.ctx.presets.get(self.preset_id)
        self._current = snapshot_of(preset)
        self.title.setText(preset.name)
        self._revisions = self.ctx.presets.history(self.preset_id)
        self.versions.clear()
        for i, rev in enumerate(self._revisions):
            current = "  (actuelle)" if i == 0 and not changes(rev.snapshot, self._current) else ""
            item = QListWidgetItem(f"Version {rev.revision}{current}\n{local_datetime(rev.created_at)}  ·  "
                                   f"{rev.reason_label}")
            item.setData(Qt.UserRole, rev.id)
            self.versions.addItem(item)
        if self._revisions:
            self.versions.setCurrentRow(0)
        else:
            self.details.setHtml("<p>Aucune version enregistrée pour ce preset. Une version sera créée à sa "
                                 "prochaine modification.</p>")
            self.restore_btn.setEnabled(False)

    def selected_changes(self):
        row = self.versions.currentRow()
        return changes(self._current, self._revisions[row].snapshot) if row >= 0 else []

    def _show_selected(self, row: int) -> None:
        if row < 0:
            return
        diff = self.selected_changes()
        self.restore_btn.setEnabled(bool(diff))
        if not diff:
            self.details.setHtml("<p>Identique au contenu actuel.</p>")
            return
        rows = "".join(
            f"<tr><td style='color:#8ea0bb;padding:4px 10px 4px 0'>{escape(c.label)}</td>"
            f"<td style='color:#ff9aa8;padding:4px 10px 4px 0'>{escape(c.before) or '—'}</td>"
            f"<td style='padding:4px 6px'>→</td>"
            f"<td style='color:#7fd1a0;padding:4px 0'>{escape(c.after) or '—'}</td></tr>" for c in diff)
        self.details.setHtml("<p>Restaurer cette version changerait :</p>"
                             f"<table>{rows}</table><p style='color:#8ea0bb'>Actuel → version choisie</p>")

    def restore_selected(self) -> bool:
        row = self.versions.currentRow()
        if row < 0 or not self.selected_changes():
            return False
        try:
            self.ctx.presets.restore_revision(self.preset_id, self._revisions[row].id)
        except ValidationError as exc:
            self.warn("Restauration impossible", "\n".join(f"• {m}" for m in exc.messages))
            return False
        except DomainError as exc:
            self.warn("Restauration impossible", str(exc))
            return False
        self.restored = True
        self.accept()
        return True


def days_left(deleted_at: str, now: datetime | None = None) -> int:
    deleted = datetime.strptime(deleted_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    remaining = deleted + timedelta(days=TRASH_RETENTION_DAYS) - (now or datetime.now(timezone.utc))
    return max(0, remaining.days + (1 if remaining.seconds else 0))


class TrashDialog(_Dialog):
    """Presets supprimés : restauration, suppression définitive, vidage."""

    def __init__(self, ctx: AppContext, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.changed = False
        self.setWindowTitle("Corbeille")
        self.resize(640, 440)
        layout = QVBoxLayout(self)
        layout.addWidget(_label("CORBEILLE", "eyebrow"))
        layout.addWidget(_label(f"Les presets supprimés restent ici {TRASH_RETENTION_DAYS} jours, puis sont "
                                "effacés définitivement au démarrage suivant.", "meta"))
        self.items = QListWidget()
        self.items.currentRowChanged.connect(self._update_buttons)
        layout.addWidget(self.items, 1)
        self.empty_label = _label("La corbeille est vide.", "empty")
        self.empty_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty_label)
        row = QHBoxLayout()
        self.restore_btn = QPushButton("Restaurer")
        self.restore_btn.setObjectName("primary")
        self.restore_btn.clicked.connect(self.restore_selected)
        self.purge_btn = QPushButton("Supprimer définitivement")
        self.purge_btn.setObjectName("danger")
        self.purge_btn.clicked.connect(self.purge_selected)
        self.empty_btn = QPushButton("Vider la corbeille")
        self.empty_btn.setObjectName("danger")
        self.empty_btn.clicked.connect(self.empty)
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        for button in (self.restore_btn, self.purge_btn, self.empty_btn):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(close)
        layout.addLayout(row)
        self.reload()

    def reload(self) -> None:
        self.items.clear()
        for p in self.ctx.presets.trashed():
            left = days_left(p.deleted_at)
            item = QListWidgetItem(f"{p.name}\n{p.operator_name or '—'}  ·  {p.weapon_name or '—'}  ·  supprimé le "
                                   f"{local_datetime(p.deleted_at)}  ·  encore {left} jour(s)")
            item.setData(Qt.UserRole, p.id)
            self.items.addItem(item)
        self.empty_label.setVisible(self.items.count() == 0)
        self.items.setVisible(self.items.count() > 0)
        if self.items.count():
            self.items.setCurrentRow(0)
        self._update_buttons()

    def _selected(self) -> int | None:
        item = self.items.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _update_buttons(self, *_: object) -> None:
        has = self._selected() is not None
        self.restore_btn.setEnabled(has)
        self.purge_btn.setEnabled(has)
        self.empty_btn.setEnabled(self.items.count() > 0)

    def restore_selected(self) -> None:
        preset_id = self._selected()
        if preset_id is None:
            return
        try:
            self.ctx.presets.restore_from_trash(preset_id)
        except DomainError as exc:
            self.warn("Restauration impossible", str(exc))
        self.changed = True
        self.reload()

    def purge_selected(self) -> None:
        preset_id = self._selected()
        if preset_id is None or not self.confirm(
                "Supprimer définitivement", "Supprimer ce preset et tout son historique ?\nCette action est "
                "irréversible (seules les sauvegardes quotidiennes le contiennent encore)."):
            return
        try:
            self.ctx.presets.purge(preset_id)
        except DomainError as exc:
            self.warn("Suppression impossible", str(exc))
        self.changed = True
        self.reload()

    def empty(self) -> None:
        count = self.items.count()
        if not count or not self.confirm(
                "Vider la corbeille", f"Supprimer définitivement {count} preset(s) et leur historique ?\n"
                "Cette action est irréversible (seules les sauvegardes quotidiennes les contiennent encore)."):
            return
        self.ctx.presets.empty_trash()
        self.changed = True
        self.reload()
