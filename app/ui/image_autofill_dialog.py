"""Fenêtre « Compléter les images manquantes » de la page Catalogue.

La recherche (téléchargement, contrôle, conversion) se fait dans un fil de travail : l'interface reste
utilisable et la recherche peut être arrêtée. Rien n'est importé avant que l'utilisateur ait vu les
aperçus et cliqué sur « Importer la sélection ».
"""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLayout,
                               QListWidget, QProgressBar, QPushButton, QScrollArea, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget)

from ..bootstrap import AppContext
from ..services.image_autofill_service import Found, Prepared, SearchReport, Target
from .images import on_backdrop
from ..domain.models import ATTACHMENT_CATEGORIES
from ..services.image_sources import (LocalFolderSource, R6DataAttachmentSource, R6LoadoutDbSource,
                                      R6OperatorsSource)

KIND_LABELS = {"operator": "Opérateur", "weapon": "Arme", "attachment": "Accessoire"}
PREVIEW = 72
WEAPON_PREVIEW = QSize(144, 56)      # visuels d'armes : formats larges, sur fond clair


class _SearchThread(QThread):
    progressed = Signal(int, int)
    done = Signal(object)            # SearchReport, ou l'exception si la recherche a échoué

    def __init__(self, service, targets, sources, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.service, self.targets, self.sources = service, targets, sources
        self.cancel = threading.Event()

    def run(self) -> None:
        try:
            report = self.service.search(self.targets, self.sources, self.progressed.emit, self.cancel.is_set)
        except Exception as exc:  # noqa: BLE001 — remonté à l'interface au lieu de tuer le fil
            report = exc
        self.done.emit(report)


class FoundRow(QFrame):
    """Un élément trouvé : case « importer » et un aperçu par correspondance (choix exclusif)."""

    def __init__(self, found: Found, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("cardDetail")
        self.found = found
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        texts = QVBoxLayout()
        self.check = QCheckBox(f"{found.target.name}")
        self.check.setChecked(True)
        texts.addWidget(self.check)
        hint = KIND_LABELS[found.target.kind]
        if found.target.category:
            hint += f" · {ATTACHMENT_CATEGORIES.get(found.target.category, found.target.category)}"
        if len(found.options) > 1:
            hint += f" — {len(found.options)} correspondances : choisis l'image à garder"
        note = QLabel(hint)
        note.setObjectName("muted")
        texts.addWidget(note)
        texts.addStretch()
        layout.addLayout(texts, 1)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QToolButton] = []
        for index, option in enumerate(found.options):
            button = QToolButton()
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            pixmap = QPixmap(str(option.png_path))
            size = WEAPON_PREVIEW if found.target.kind == "weapon" else QSize(PREVIEW, PREVIEW)
            if not pixmap.isNull():
                button.setIcon(QIcon(on_backdrop(pixmap, size.width(), size.height())
                                     if found.target.kind in ("weapon", "attachment")
                                     else pixmap.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            button.setIconSize(size)
            button.setText(f"{option.width}×{option.height}")
            button.setToolTip(f"{option.candidate.source_name}\n{option.candidate.label}\n"
                              f"Licence : {option.candidate.license}\n{option.candidate.location}")
            self.group.addButton(button, index)
            self.buttons.append(button)
            layout.addWidget(button)
        self.buttons[0].setChecked(True)

    def selection(self) -> tuple[Target, Prepared] | None:
        if not self.check.isChecked():
            return None
        return self.found.target, self.found.options[max(0, self.group.checkedId())]


class ImageAutofillDialog(QDialog):
    images_changed = Signal()
    search_finished = Signal(object)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.service = ctx.autofill
        self.folder: Path | None = None
        self.rows: list[FoundRow] = []
        self.report: SearchReport | None = None
        self.imported_total = 0
        self._thread: _SearchThread | None = None
        self.setWindowTitle("Compléter les images manquantes")
        self.resize(800, 820)
        layout = QVBoxLayout(self)

        intro = QLabel(
            "Recherche une image pour chaque opérateur, arme et accessoire qui n'en a pas encore. Les images "
            "trouvées sont affichées avant tout import ; une image déjà présente n'est jamais remplacée.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        source = R6OperatorsSource
        self.remote_box = QCheckBox(f"Icônes d'opérateurs du projet communautaire r6operators "
                                    f"(licence {source.license}), téléchargées depuis {source.host}")
        self.remote_box.setChecked(True)
        layout.addWidget(self.remote_box)
        remote_note = QLabel(
            f"Seule l'adresse {source.host} est contactée, uniquement quand tu cliques sur « Rechercher ». "
            "Aucune donnée personnelle n'est envoyée. Projet non officiel ; Rainbow Six est une marque d'Ubisoft.")
        remote_note.setObjectName("muted")
        remote_note.setWordWrap(True)
        layout.addWidget(remote_note)

        self.weapons_remote_box = QCheckBox("Visuels d'armes du dépôt communautaire r6-loadout-db (GitHub), "
                                            f"téléchargés depuis {R6LoadoutDbSource.host}")
        self.weapons_remote_box.setChecked(True)
        self.weapons_remote_box.toggled.connect(lambda _checked: self._update_buttons())
        layout.addWidget(self.weapons_remote_box)
        self.attachments_remote_box = QCheckBox("Icônes d'accessoires du dépôt communautaire R6Data (GitHub), "
                                                f"téléchargées depuis {R6DataAttachmentSource.host}")
        self.attachments_remote_box.setChecked(True)
        self.attachments_remote_box.toggled.connect(lambda _checked: self._update_buttons())
        layout.addWidget(self.attachments_remote_box)
        weapons_note = QLabel(
            "Armes et accessoires : ce sont des visuels du jeu, propriété d'Ubisoft. Le code de ces dépôts est sous "
            "licence MIT, pas les images : elles restent sur ton ordinateur, pour ton usage personnel, et ne sont "
            "jamais distribuées avec l'application. Associations par identifiant, sans ressemblance de noms.")
        weapons_note.setObjectName("muted")
        weapons_note.setWordWrap(True)
        layout.addWidget(weapons_note)

        folder_row = QHBoxLayout()
        self.folder_box = QCheckBox("Images d'un dossier de mon ordinateur, associées par leur nom de fichier")
        self.folder_box.toggled.connect(lambda _checked: self._update_buttons())
        folder_row.addWidget(self.folder_box, 1)
        self.folder_btn = QPushButton("Choisir le dossier…")
        self.folder_btn.clicked.connect(self.pick_folder)
        folder_row.addWidget(self.folder_btn)
        layout.addLayout(folder_row)
        self.folder_label = QLabel("Aucun dossier choisi. Exemple : « L85A2.png », « Jäger.jpg ».")
        self.folder_label.setObjectName("muted")
        layout.addWidget(self.folder_label)

        kinds = QHBoxLayout()
        self.operators_box = QCheckBox("Opérateurs")
        self.weapons_box = QCheckBox("Armes")
        self.attachments_box = QCheckBox("Accessoires")
        for box in (self.operators_box, self.weapons_box, self.attachments_box):
            box.setChecked(True)
            box.toggled.connect(lambda _checked: self._update_buttons())
            kinds.addWidget(box)
        kinds.addStretch()
        layout.addLayout(kinds)
        self.remote_box.toggled.connect(lambda _checked: self._update_buttons())

        stats = QHBoxLayout()
        stats.setSpacing(32)
        self.missing_label = QLabel()
        self.found_label = QLabel()
        self.imported_label = QLabel()
        for label in (self.missing_label, self.found_label, self.imported_label):
            label.setObjectName("title")
            stats.addWidget(label)
        stats.addStretch()
        layout.addLayout(stats)

        actions = QHBoxLayout()
        self.search_btn = QPushButton("Rechercher")
        self.search_btn.setObjectName("primary")
        self.search_btn.clicked.connect(self.start_search)
        self.stop_btn = QPushButton("Arrêter")
        self.stop_btn.clicked.connect(self.stop_search)
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        actions.addWidget(self.search_btn)
        actions.addWidget(self.stop_btn)
        actions.addWidget(self.progress, 1)
        layout.addLayout(actions)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.tabs = QTabWidget()
        self.found_area = QScrollArea()
        self.found_area.setWidgetResizable(True)
        self.found_host = QWidget()
        self.found_layout = QVBoxLayout(self.found_host)
        self.found_layout.setSizeConstraint(QLayout.SetMinimumSize)   # la zone défile au lieu d'écraser les lignes
        self.found_layout.addStretch()
        self.found_area.setWidget(self.found_host)
        self.not_found_list = QListWidget()
        self.errors_list = QListWidget()
        self.tabs.addTab(self.found_area, "Trouvées")
        self.tabs.addTab(self.not_found_list, "Introuvables")
        self.tabs.addTab(self.errors_list, "Erreurs")
        layout.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        self.import_btn = QPushButton("Importer la sélection")
        self.import_btn.setObjectName("primary")
        self.import_btn.clicked.connect(self.import_selected)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        bottom.addStretch()
        bottom.addWidget(self.import_btn)
        bottom.addWidget(close)
        layout.addLayout(bottom)

        self._refresh_counts(found=0)
        self._update_buttons()

    # --- Points d'accroche (remplacés dans les tests) ----------------------------------------

    def choose_folder(self) -> Path | None:
        path = QFileDialog.getExistingDirectory(self, "Dossier d'images")
        return Path(path) if path else None

    # --- Actions -----------------------------------------------------------------------------

    def kinds(self) -> list[str]:
        return [k for k, box in (("operator", self.operators_box), ("weapon", self.weapons_box),
                                  ("attachment", self.attachments_box)) if box.isChecked()]

    def sources(self) -> list:
        chosen = []
        if self.remote_box.isChecked():
            chosen.append(R6OperatorsSource())
        if self.weapons_remote_box.isChecked():
            chosen.append(R6LoadoutDbSource())
        if self.attachments_remote_box.isChecked():
            chosen.append(R6DataAttachmentSource())
        if self.folder_box.isChecked() and self.folder is not None:
            chosen.append(LocalFolderSource(self.folder))
        return chosen

    def _has_source(self) -> bool:
        return (self.remote_box.isChecked() or self.weapons_remote_box.isChecked()
                or self.attachments_remote_box.isChecked()
                or (self.folder_box.isChecked() and self.folder is not None))

    def pick_folder(self) -> None:
        folder = self.choose_folder()
        if folder is None:
            return
        self.folder = folder
        self.folder_label.setText(f"Dossier : {folder}")
        self.folder_box.setChecked(True)
        self._update_buttons()

    def searching(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def start_search(self) -> bool:
        if self.searching() or not self._has_source() or not self.kinds():
            return False
        targets = self.service.missing_targets(self.kinds())
        self._clear_results()
        self._refresh_counts(found=0, missing=len(targets))
        if not targets:
            self.status.setText("Aucune image manquante pour les éléments choisis.")
            return False
        self.progress.setRange(0, len(targets))
        self.progress.setValue(0)
        self.status.setText("Recherche en cours…")
        self._thread = _SearchThread(self.service, targets, self.sources(), self)
        self._thread.progressed.connect(self._on_progress)
        self._thread.done.connect(self._on_done)
        self._thread.start()
        self._update_buttons()
        return True

    def stop_search(self) -> None:
        if self._thread is not None:
            self._thread.cancel.set()
            self.status.setText("Arrêt demandé…")

    def selections(self) -> list[tuple[Target, Prepared]]:
        return [s for s in (row.selection() for row in self.rows) if s is not None]

    def import_selected(self) -> int:
        chosen = self.selections()
        if not chosen:
            return 0
        report = self.service.apply(chosen)
        done = {(t.kind, t.entity_id) for t in report.imported + report.skipped}
        for row in [r for r in self.rows if (r.found.target.kind, r.found.target.entity_id) in done]:
            self.rows.remove(row)
            row.setParent(None)
            row.deleteLater()
        for target in report.skipped:
            self.errors_list.addItem(f"{target.name} : une image existe déjà, rien n'a été remplacé.")
        for target, message in report.errors:
            self.errors_list.addItem(f"{target.name} : {message}")
        self.imported_total += len(report.imported)
        self._refresh_counts(found=len(self.report.found) if self.report else 0)
        self._refresh_tab_titles()
        parts = [f"{len(report.imported)} image(s) importée(s)"]
        if report.skipped:
            parts.append(f"{len(report.skipped)} ignorée(s) car une image existait déjà")
        if report.errors:
            parts.append(f"{len(report.errors)} erreur(s)")
        self.status.setText(", ".join(parts) + ".")
        if report.imported:
            self.images_changed.emit()
        self._update_buttons()
        return len(report.imported)

    # --- Interne -----------------------------------------------------------------------------

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setValue(done)

    def _on_done(self, result: object) -> None:
        self._thread = None
        if isinstance(result, Exception):
            self.status.setText(f"La recherche a échoué : {result}")
            self.errors_list.addItem(f"Recherche interrompue : {result}")
            self._refresh_tab_titles()
            self._update_buttons()
            self.search_finished.emit(result)
            return
        report: SearchReport = result
        self.report = report
        for found in report.found:
            row = FoundRow(found)
            row.check.toggled.connect(lambda _checked: self._update_buttons())
            self.rows.append(row)
            self.found_layout.insertWidget(self.found_layout.count() - 1, row)
        for message in report.source_errors:
            self.errors_list.addItem(f"Source inutilisable — {message}")
        for target in report.not_found:
            reason = report.missing_reasons.get(target)
            detail = f" : {reason}" if reason else ""
            self.not_found_list.addItem(f"{target.name} ({KIND_LABELS[target.kind].lower()}){detail}")
        for target, message in report.errors:
            self.errors_list.addItem(f"{target.name} : {message}")
        self._refresh_counts(found=len(report.found), missing=report.missing)
        self._refresh_tab_titles()
        stopped = " (arrêtée avant la fin)" if report.cancelled else ""
        self.status.setText(f"Recherche terminée{stopped} : {report.downloaded} fichier(s) téléchargé(s), "
                            f"{report.from_cache} réponse(s) reprise(s) du cache.")
        self.progress.setValue(self.progress.maximum())
        self._update_buttons()
        self.search_finished.emit(report)

    def _clear_results(self) -> None:
        for row in self.rows:
            row.setParent(None)
            row.deleteLater()
        self.rows.clear()
        self.not_found_list.clear()
        self.errors_list.clear()
        self.report = None
        self._refresh_tab_titles()

    def _refresh_counts(self, found: int, missing: int | None = None) -> None:
        if missing is None:
            missing = len(self.service.missing_targets(self.kinds())) if self.kinds() else 0
        self.missing_label.setText(f"Manquantes : {missing}")
        self.found_label.setText(f"Trouvées : {found}")
        self.imported_label.setText(f"Importées : {self.imported_total}")

    def _refresh_tab_titles(self) -> None:
        self.tabs.setTabText(0, f"Trouvées ({len(self.rows)})")
        self.tabs.setTabText(1, f"Introuvables ({self.not_found_list.count()})")
        self.tabs.setTabText(2, f"Erreurs ({self.errors_list.count()})")

    def _update_buttons(self) -> None:
        busy = self.searching()
        self.search_btn.setEnabled(not busy and self._has_source() and bool(self.kinds()))
        self.stop_btn.setEnabled(busy)
        self.import_btn.setEnabled(not busy and any(r.check.isChecked() for r in self.rows))
        for widget in (self.remote_box, self.weapons_remote_box, self.attachments_remote_box, self.folder_box,
                       self.folder_btn, self.operators_box, self.weapons_box, self.attachments_box):
            widget.setEnabled(not busy)

    def done(self, result: int) -> None:   # noqa: A003 — fermeture : la recherche en cours est arrêtée
        if self._thread is not None:
            self._thread.cancel.set()
            self._thread.wait(30_000)
        super().done(result)
