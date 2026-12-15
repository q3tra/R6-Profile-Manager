"""Page Diagnostic (Q7) : mode diagnostic, état de l'application, mesures, rapport anonymisé.

La page ne se met à jour qu'à l'affichage ou sur « Actualiser » : aucun minuteur au repos.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ..bootstrap import AppContext
from ..domain.errors import ValidationError
from ..services.diagnostic_service import Snapshot

OPERATION_LABELS = {
    "presets.recherche": "Recherche de presets",
    "presets.export": "Export de presets",
    "presets.analyse_import": "Analyse d'un import",
    "presets.import": "Import de presets",
    "catalogue.application": "Mise à jour du catalogue",
    "images.import": "Import d'une image",
    "images.vignette": "Vignette d'image",
    "images.recherche_auto": "Recherche automatique d'images",
    "images.import_auto": "Import automatique d'images",
    "sauvegarde.manuelle": "Sauvegarde manuelle",
    "sauvegarde.restauration": "Restauration",
    "interface.liste_presets": "Affichage de la bibliothèque",
    "interface.catalogue": "Affichage du catalogue",
}


def _label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


def _section(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("panel")
    box = QVBoxLayout(frame)
    box.addWidget(_label(title, "eyebrow"))
    return frame, box


def _mb(size: int) -> str:
    return f"{size / 1048576:.1f} Mo"


class DiagnosticPage(QWidget):
    status_message = Signal(str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        grid = QGridLayout(self)
        grid.setContentsMargins(15, 18, 15, 15)
        grid.setSpacing(15)
        grid.addWidget(self._build_mode(), 0, 0)
        grid.addWidget(self._build_state(), 1, 0)
        grid.addWidget(self._build_measures(), 2, 0)
        grid.addWidget(self._build_report(), 0, 1, 3, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(2, 1)
        self.refresh()

    # --- Points d'interaction (remplaçables dans les tests) ----------------------------------

    def choose_save_path(self, suggested: str) -> str | None:
        path, _ = QFileDialog.getSaveFileName(self, "Enregistrer le rapport", suggested, "Texte (*.txt)")
        return path or None

    def warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    # --- Construction ------------------------------------------------------------------------

    def _build_mode(self) -> QFrame:
        frame, box = _section("MODE DIAGNOSTIC")
        self.enable_box = QCheckBox("Mesurer la durée des opérations")
        self.enable_box.setChecked(self.ctx.settings.diagnostics_enabled())
        self.enable_box.toggled.connect(self.set_enabled)
        box.addWidget(self.enable_box)
        box.addWidget(_label("Désactivé par défaut. Activé, il mesure le démarrage, les recherches, les imports et "
                             "exports, les images et les sauvegardes, et note chaque durée dans le journal. Rien "
                             "n'est envoyé. Désactive-le quand tu n'en as plus besoin.", "meta"))
        return frame

    def _build_state(self) -> QFrame:
        frame, box = _section("ÉTAT")
        self.process_label = _label("", "muted")
        self.counts_label = _label("", "meta")
        self.storage_label = _label("", "meta")
        for widget in (self.process_label, self.counts_label, self.storage_label):
            widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
            box.addWidget(widget)
        return frame

    def _build_measures(self) -> QFrame:
        frame, box = _section("MESURES")
        self.measure_table = QTableWidget(0, 4)
        self.measure_table.setHorizontalHeaderLabels(["Opération", "Nombre", "Moyenne", "Maximum"])
        self.measure_table.verticalHeader().setVisible(False)
        self.measure_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.measure_table.setSelectionMode(QAbstractItemView.NoSelection)
        header = self.measure_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in (1, 2, 3):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        box.addWidget(self.measure_table, 1)
        return frame

    def _build_report(self) -> QFrame:
        frame, box = _section("RAPPORT")
        box.addWidget(_label("Texte à joindre à une demande d'aide. Il ne contient ni nom de preset, ni note, ni "
                             "étiquette ; les chemins sont abrégés et ton nom de compte Windows est masqué. Relis-le "
                             "avant de le partager : rien n'est envoyé automatiquement.", "meta"))
        self.report_view = QPlainTextEdit()
        self.report_view.setObjectName("report")
        self.report_view.setReadOnly(True)
        self.report_view.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.report_view.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        box.addWidget(self.report_view, 1)
        row = QHBoxLayout()
        refresh_btn = QPushButton("Actualiser")
        refresh_btn.clicked.connect(self.refresh)
        copy_btn = QPushButton("Copier")
        copy_btn.clicked.connect(self.copy_report)
        self.save_btn = QPushButton("Enregistrer le rapport…")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save_report)
        row.addWidget(refresh_btn)
        row.addStretch()
        row.addWidget(copy_btn)
        row.addWidget(self.save_btn)
        box.addLayout(row)
        return frame

    # --- Affichage ---------------------------------------------------------------------------

    def refresh(self) -> None:
        snap = self.ctx.diagnostics.snapshot()
        self._show_state(snap)
        self._show_measures(snap)
        self.report_view.setPlainText(self.ctx.diagnostics.report(snap))

    def _show_state(self, snap: Snapshot) -> None:
        memory = (f"Mémoire {_mb(snap.memory[0])} (pic {_mb(snap.memory[1])})" if snap.memory
                  else "Mémoire indisponible")
        self.process_label.setText(f"{memory}  ·  processeur {snap.cpu_s:.1f} s  ·  "
                                   f"démarrage {snap.startup_total_ms:.0f} ms")
        self.counts_label.setText("  ·  ".join(f"{label} : {n}" for label, n in snap.counts))
        self.storage_label.setText("  ·  ".join(f"{u.label} {_mb(u.size)}" for u in snap.storage))

    def _show_measures(self, snap: Snapshot) -> None:
        rows = [(f"Démarrage : {phase}", "1", f"{ms:.1f} ms", f"{ms:.1f} ms") for phase, ms in snap.startup]
        rows += [(OPERATION_LABELS.get(name, name), str(s.count), f"{s.mean_ms:.1f} ms", f"{s.max_ms:.1f} ms")
                 for name, s in sorted(snap.operations.items(), key=lambda kv: OPERATION_LABELS.get(kv[0], kv[0]))]
        self.measure_table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                item = QTableWidgetItem(value)
                if c:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.measure_table.setItem(r, c, item)

    # --- Actions -----------------------------------------------------------------------------

    def set_enabled(self, value: bool) -> None:
        try:
            self.ctx.settings.set_diagnostics_enabled(bool(value))
        except ValidationError as exc:
            self.warn("Réglage refusé", "\n".join(exc.messages))
            return
        self.status_message.emit("Mode diagnostic activé" if value else "Mode diagnostic désactivé")
        self.refresh()

    def copy_report(self) -> None:
        QGuiApplication.clipboard().setText(self.report_view.toPlainText())
        self.status_message.emit("Rapport copié")

    def save_report(self) -> Path | None:
        suggested = str(Path.home() / f"r6pm-diagnostic-{datetime.now():%Y%m%d-%H%M}.txt")
        chosen = self.choose_save_path(suggested)
        if not chosen:
            return None
        try:
            path = self.ctx.diagnostics.save_report(chosen)
        except OSError as exc:
            self.warn("Enregistrement impossible", exc.strerror or str(exc))
            return None
        self.status_message.emit(f"Rapport enregistré : {path.name}")
        return path
