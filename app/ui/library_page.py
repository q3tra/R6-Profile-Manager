"""Page Bibliothèque : liste filtrable des presets et éditeur."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QTextEdit, QVBoxLayout, QWidget,
)

from ..bootstrap import AppContext
from ..domain.errors import DomainError, NotFoundError, ValidationError
from ..domain.models import ATTACHMENT_CATEGORIES, SIDES, SORT_ORDERS, Preset, PresetDraft, PresetFilter
from ..domain.validation import ATTACHMENT_MAX, NAME_MAX, TAG_MAX, TAGS_MAX, parse_tags
from ..infra.diagnostics import measured
from ..services.exchange_service import ImportReport, ImportStrategy
from ..services.preset_service import TRASH_RETENTION_DAYS
from .dialogs import HistoryDialog, TrashDialog
from .formatting import local_datetime
from .images import IMAGE_FILTER, IMAGE_HINT, Pictures, on_backdrop

ATTACHMENT_ICON_SIZE = 40      # icône d'accessoire dans les listes de l'éditeur (taille de vignette en cache)
from .widgets import AttachmentField

MAX_ISSUES_SHOWN = 12
SEARCH_DELAY_MS = 200
LIST_IMAGE_SIZE = 40
EDITOR_IMAGE_SIZE = 96


def describe_report(report: ImportReport) -> str:
    lines = [f"{report.total} preset(s) dans le fichier."]
    lines.append(f"• {report.new_count} nouveau(x) à importer")
    if report.conflicts:
        lines.append(f"• {len(report.conflicts)} déjà présent(s) dans ta bibliothèque")
    if report.issues:
        lines.append(f"• {len(report.issues)} ignoré(s) car invalides")
    if report.uses_local_ids:
        lines.append("\nFichier au format V0.2 : il référence des identifiants locaux et n'est fiable "
                     "que sur la base qui l'a créé.")
    return "\n".join(lines)


def describe_issues(report: ImportReport) -> str:
    rows = [f"Entrée {i.index} : {i.message}" for i in report.issues[:MAX_ISSUES_SHOWN]]
    rows += [f"Entrée {c.index} : {c.conflict_reason}" for c in report.conflicts[:MAX_ISSUES_SHOWN]]
    if len(report.issues) > MAX_ISSUES_SHOWN:
        rows.append(f"… et {len(report.issues) - MAX_ISSUES_SHOWN} autre(s) erreur(s).")
    return "\n".join(rows)


def _panel() -> QFrame:
    frame = QFrame()
    frame.setObjectName("panel")
    return frame


def _label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    return label


class LibraryPage(QWidget):
    status_message = Signal(str)
    data_changed = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.pictures = Pictures(ctx.images)
        self._editing_id: int | None = None
        self._baseline: tuple = ()
        self._restoring = False
        self._build()
        self._apply_saved_sort()
        self.reload_catalog()
        self.clear_form()
        self.refresh_list()

    def _apply_saved_sort(self) -> None:
        self.sort_combo.blockSignals(True)
        try:
            self.sort_combo.setCurrentIndex(max(0, self.sort_combo.findData(self.ctx.settings.library_sort())))
        finally:
            self.sort_combo.blockSignals(False)

    def _save_sort(self, *_: object) -> None:
        self.ctx.settings.set_library_sort(self.sort_combo.currentData())

    def reset_after_restore(self) -> None:
        """La base vient d'être remplacée : formulaire vidé, catalogue, tri mémorisé et liste relus."""
        self._editing_id = None
        self._apply_saved_sort()
        self.reload_catalog()
        self.clear_form()
        self.refresh_list()

    def confirm_discard(self) -> bool:
        return self._confirm_discard()

    # --- Points d'interaction (remplaçables dans les tests) ----------------------------------

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def inform(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def choose_export_path(self) -> str:
        return QFileDialog.getSaveFileName(self, "Exporter les presets", "r6-presets.json",
                                           "Fichiers JSON (*.json)")[0]

    def choose_import_path(self) -> str:
        return QFileDialog.getOpenFileName(self, "Importer des presets", "", "Fichiers JSON (*.json)")[0]

    def choose_image_path(self) -> str:
        return QFileDialog.getOpenFileName(self, "Choisir une image", "", IMAGE_FILTER)[0]

    def ask_export_scope(self, visible: int, total: int) -> str | None:
        box = QMessageBox(self)
        box.setWindowTitle("Exporter")
        box.setText(f"Des filtres sont actifs : {visible} preset(s) affiché(s) sur {total}.")
        shown = box.addButton("Exporter les presets affichés", QMessageBox.AcceptRole)
        everything = box.addButton("Tout exporter", QMessageBox.AcceptRole)
        box.addButton("Annuler", QMessageBox.RejectRole)
        box.exec()
        return {shown: "visible", everything: "all"}.get(box.clickedButton())

    def choose_import_strategy(self, report: ImportReport) -> ImportStrategy | None:
        box = QMessageBox(self)
        box.setWindowTitle("Importer des presets")
        box.setText(describe_report(report))
        details = describe_issues(report)
        if details:
            box.setDetailedText(details)
        buttons = {}
        if report.conflicts:
            box.setInformativeText("Que faire des presets déjà présents ?")
            buttons[box.addButton("Ignorer les doublons", QMessageBox.AcceptRole)] = ImportStrategy.SKIP
            buttons[box.addButton("Remplacer", QMessageBox.AcceptRole)] = ImportStrategy.REPLACE
            buttons[box.addButton("Ajouter en double", QMessageBox.AcceptRole)] = ImportStrategy.ADD
        else:
            buttons[box.addButton("Importer", QMessageBox.AcceptRole)] = ImportStrategy.SKIP
        box.addButton("Annuler", QMessageBox.RejectRole)
        box.exec()
        return buttons.get(box.clickedButton())

    # --- Construction ------------------------------------------------------------------------

    def _build(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(15, 18, 15, 15)
        layout.setSpacing(15)
        layout.addWidget(self._build_list_panel(), 2)
        layout.addWidget(self._build_editor_panel(), 3)

    def _build_list_panel(self) -> QFrame:
        panel = _panel()
        col = QVBoxLayout(panel)
        head = QHBoxLayout()
        head.addWidget(_label("FILTRES", "eyebrow"))
        head.addStretch()
        self.reset_filters_btn = QPushButton("Réinitialiser")
        self.reset_filters_btn.setObjectName("link")
        self.reset_filters_btn.clicked.connect(self.reset_filters)
        head.addWidget(self.reset_filters_btn)
        col.addLayout(head)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un preset, opérateur, arme, note…")
        self.search.setClearButtonEnabled(True)
        # Recherche différée (Q1) : une seule requête quand la frappe s'arrête, pas une par caractère.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self.refresh_list)
        self.search.textChanged.connect(self._search_timer.start)
        col.addWidget(self.search)
        self.filter_side = QComboBox()
        self.filter_side.addItem("Tous les côtés", None)
        for side in SIDES:
            self.filter_side.addItem(side, side)
        self.filter_side.currentIndexChanged.connect(self._on_filter_side_changed)
        self.filter_operator = QComboBox()
        self.filter_operator.currentIndexChanged.connect(self._on_filter_operator_changed)
        self.filter_weapon = QComboBox()
        self.filter_weapon.currentIndexChanged.connect(self.refresh_list)
        self.filter_attachment = QComboBox()
        self.filter_attachment.currentIndexChanged.connect(self.refresh_list)
        for combo in (self.filter_side, self.filter_operator, self.filter_weapon):
            col.addWidget(combo)
        row = QHBoxLayout()
        self.filter_tag = QComboBox()
        self.filter_tag.currentIndexChanged.connect(self.refresh_list)
        row.addWidget(self.filter_attachment, 1)
        row.addWidget(self.filter_tag, 1)
        col.addLayout(row)

        head = QHBoxLayout()
        head.addWidget(_label("PRESETS ENREGISTRÉS", "eyebrow"))
        head.addStretch()
        self.count_label = _label("", "meta")
        head.addWidget(self.count_label)
        col.addLayout(head)
        row = QHBoxLayout()
        self.favorites_only = QPushButton("★  Favoris")
        self.favorites_only.setObjectName("toggle")
        self.favorites_only.setCheckable(True)
        self.favorites_only.setToolTip("N'afficher que les presets favoris")
        self.favorites_only.toggled.connect(self.refresh_list)
        self.sort_combo = QComboBox()
        for key, label in SORT_ORDERS.items():
            self.sort_combo.addItem(f"Tri : {label}", key)
        self.sort_combo.currentIndexChanged.connect(self._save_sort)
        self.sort_combo.currentIndexChanged.connect(self.refresh_list)
        row.addWidget(self.favorites_only)
        row.addWidget(self.sort_combo, 1)
        col.addLayout(row)
        self.preset_list = QListWidget()
        self.preset_list.setIconSize(QSize(LIST_IMAGE_SIZE, LIST_IMAGE_SIZE))
        self.preset_list.currentItemChanged.connect(self._on_current_changed)
        col.addWidget(self.preset_list, 1)
        self.empty_label = _label("", "empty")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignCenter)
        col.addWidget(self.empty_label)

        row = QHBoxLayout()
        self.duplicate_btn = QPushButton("Dupliquer")
        self.duplicate_btn.clicked.connect(self.duplicate_selected)
        self.delete_btn = QPushButton("Supprimer")
        self.delete_btn.setObjectName("danger")
        self.delete_btn.setToolTip(f"Met le preset à la corbeille (récupérable {TRASH_RETENTION_DAYS} jours)")
        self.delete_btn.clicked.connect(self.delete_selected)
        self.trash_btn = QPushButton()
        self.trash_btn.clicked.connect(self.open_trash)
        row.addWidget(self.duplicate_btn)
        row.addWidget(self.delete_btn)
        row.addWidget(self.trash_btn)
        col.addLayout(row)
        return panel

    def _build_editor_panel(self) -> QFrame:
        panel = _panel()
        col = QVBoxLayout(panel)
        col.addWidget(_label("ÉDITEUR DE PRESET", "eyebrow"))
        head = QHBoxLayout()
        self.form_title = _label("", "title")
        head.addWidget(self.form_title)
        head.addStretch()
        self.favorite_btn = QPushButton()
        self.favorite_btn.setObjectName("star")
        self.favorite_btn.setCheckable(True)
        self.favorite_btn.clicked.connect(self.toggle_favorite)
        self.history_btn = QPushButton("Historique…")
        self.history_btn.setObjectName("star")
        self.history_btn.clicked.connect(self.open_history)
        head.addWidget(self.history_btn)
        head.addWidget(self.favorite_btn)
        col.addLayout(head)
        self.meta_label = _label("", "meta")
        col.addWidget(self.meta_label)
        image_row = QHBoxLayout()
        self.image_preview = QLabel()
        self.image_preview.setObjectName("imagePreview")
        self.image_preview.setFixedSize(EDITOR_IMAGE_SIZE + 8, EDITOR_IMAGE_SIZE + 8)
        self.image_preview.setAlignment(Qt.AlignCenter)
        image_row.addWidget(self.image_preview)
        image_col = QVBoxLayout()
        buttons = QHBoxLayout()
        self.image_btn = QPushButton("Choisir une image…")
        self.image_btn.clicked.connect(self.choose_preset_image)
        self.remove_image_btn = QPushButton("Retirer l'image")
        self.remove_image_btn.clicked.connect(self.remove_preset_image)
        buttons.addWidget(self.image_btn)
        buttons.addWidget(self.remove_image_btn)
        buttons.addStretch()
        image_col.addLayout(buttons)
        self.image_hint = _label("", "meta")
        self.image_hint.setWordWrap(True)
        image_col.addWidget(self.image_hint)
        image_row.addLayout(image_col, 1)
        col.addLayout(image_row)
        self.warning_label = _label("", "warning")
        self.warning_label.setWordWrap(True)
        self.warning_label.hide()
        col.addWidget(self.warning_label)

        # Le formulaire défile si la fenêtre est petite : les boutons restent toujours visibles.
        form_host = QWidget()
        form_host.setObjectName("formHost")
        form = QFormLayout(form_host)
        form.setContentsMargins(0, 0, 6, 0)
        form.setVerticalSpacing(10)
        self.name = QLineEdit()
        self.name.setMaxLength(NAME_MAX)
        self.name.setPlaceholderText("Ex. Ash — R4-C — preset principal")
        self.side = QComboBox()
        self.side.addItems(list(SIDES))
        self.side.currentTextChanged.connect(self._fill_editor_operators)
        self.operator = QComboBox()
        self.operator.currentIndexChanged.connect(self._fill_editor_weapons)
        self.operator.currentIndexChanged.connect(lambda *_: self._show_image())
        self.weapon = QComboBox()
        self.weapon.currentIndexChanged.connect(self._refresh_attachment_suggestions)
        self.attachment_fields: dict[str, AttachmentField] = {
            category: AttachmentField(f"{label} (facultatif)", ATTACHMENT_MAX)
            for category, label in ATTACHMENT_CATEGORIES.items()}
        self.optic, self.barrel, self.grip, self.underbarrel = (
            self.attachment_fields[c] for c in ("optic", "barrel", "grip", "underbarrel"))
        self.attachment_hint = _label("", "meta")
        self.attachment_hint.setWordWrap(True)
        self.remember_attachments = QCheckBox("Mémoriser ces accessoires pour cet opérateur et cette arme")
        self.remember_attachments.setToolTip(
            "Les accessoires saisis seront proposés la prochaine fois pour la même combinaison.\n"
            "Ils sont marqués « Validé par toi » et peuvent être oubliés depuis la page Catalogue.")
        self.notes = QTextEdit()
        self.notes.setMinimumHeight(70)
        self.notes.setMaximumHeight(115)
        self.notes.setAcceptRichText(False)
        self.notes.setPlaceholderText("Notes, observations et détails de configuration…")
        for label, widget in (("Nom du preset", self.name), ("Côté", self.side), ("Opérateur", self.operator),
                              ("Arme", self.weapon)):
            form.addRow(label, widget)
        form.addRow("", self.attachment_hint)
        for category, label in ATTACHMENT_CATEGORIES.items():
            form.addRow(label, self.attachment_fields[category])
        form.addRow("", self.remember_attachments)
        self.tags_edit = QLineEdit()
        self.tags_edit.setMaxLength((TAG_MAX + 2) * TAGS_MAX)
        self.tags_edit.setPlaceholderText("Ex. rush, site B, classé (séparées par des virgules)")
        form.addRow("Étiquettes", self.tags_edit)
        form.addRow("Notes", self.notes)
        scroll = QScrollArea()
        scroll.setObjectName("formScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(form_host)
        col.addWidget(scroll, 1)

        row = QHBoxLayout()
        self.save_btn = QPushButton()
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        new_btn = QPushButton("Nouveau")
        new_btn.clicked.connect(self.new_preset)
        row.addWidget(self.save_btn)
        row.addWidget(new_btn)
        col.addLayout(row)
        row = QHBoxLayout()
        export_btn = QPushButton("Exporter JSON")
        export_btn.clicked.connect(self.export_json)
        import_btn = QPushButton("Importer JSON")
        import_btn.clicked.connect(self.import_json)
        row.addWidget(export_btn)
        row.addWidget(import_btn)
        col.addLayout(row)
        return panel

    # --- Catalogue dans les listes déroulantes -----------------------------------------------

    def reload_catalog(self) -> None:
        self._on_filter_side_changed()
        self._fill_editor_operators()

    @staticmethod
    def _refill(combo: QComboBox, placeholder: str | None, items: list[tuple[str, object]]) -> None:
        keep = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        if placeholder is not None:
            combo.addItem(placeholder, None)
        for text, data in items:
            combo.addItem(text, data)
        index = combo.findData(keep) if keep is not None else -1
        combo.setCurrentIndex(index if index >= 0 else (0 if combo.count() else -1))
        combo.blockSignals(False)

    # Les éléments retirés du catalogue restent proposés (en fin de liste, signalés) pour que les
    # presets qui les utilisent puissent toujours être ouverts, filtrés et modifiés.

    @staticmethod
    def _operator_label(op) -> str:
        return op.name if op.is_active else f"{op.name}  (retiré)"

    @staticmethod
    def _weapon_label(w, with_slot: bool = True) -> str:
        label = f"{w.name}  ({w.slot})" if with_slot else w.name
        return label if w.is_active else f"{label}  — retirée"

    def _on_filter_side_changed(self, *_: object) -> None:
        ops = self.ctx.catalog.operators(self.filter_side.currentData(), include_inactive=True)
        self._refill(self.filter_operator, "Tous les opérateurs", [(self._operator_label(o), o.id) for o in ops])
        self._on_filter_operator_changed()

    def _on_filter_operator_changed(self, *_: object) -> None:
        op_id = self.filter_operator.currentData()
        weapons = (self.ctx.catalog.weapons_for(op_id, include_inactive=True) if op_id
                   else self.ctx.catalog.all_weapons(include_inactive=True))
        self._refill(self.filter_weapon, "Toutes les armes",
                     [(self._weapon_label(w, with_slot=False), w.id) for w in weapons])
        self.refresh_list()

    def _fill_editor_operators(self, *_: object) -> None:
        ops = self.ctx.catalog.operators(self.side.currentText(), include_inactive=True)
        self._refill(self.operator, None, [(self._operator_label(o), o.id) for o in ops])
        self._fill_editor_weapons()

    def _fill_editor_weapons(self, *_: object) -> None:
        op_id = self.operator.currentData()
        weapons = self.ctx.catalog.weapons_for(op_id, include_inactive=True) if op_id else []
        self._refill(self.weapon, None, [(self._weapon_label(w), w.id) for w in weapons])
        self._refresh_attachment_suggestions()

    def _refresh_attachment_suggestions(self, *_: object) -> None:
        suggestions = self.ctx.attachments.suggestions(self.operator.currentData(), self.weapon.currentData())
        images = self.ctx.images.images_of("attachment")
        for category, field in self.attachment_fields.items():
            icons = {}
            for item in suggestions[category]:
                pixmap = self.pictures.pixmap(images.get(item.id), ATTACHMENT_ICON_SIZE)
                if pixmap is not None:
                    icons[item.id] = QIcon(on_backdrop(pixmap, ATTACHMENT_ICON_SIZE, ATTACHMENT_ICON_SIZE))
            field.set_suggestions(suggestions[category], icons)
        known = [a for items in suggestions.values() for a in items]
        if self.weapon.currentData() is None:
            text = ""
        elif any(a.origin == "catalog" for a in known):
            text = ("Accessoires : liste du catalogue sourcé pour cet opérateur et cette arme. "
                    "Une catégorie sans liste reste en saisie libre.")
        elif known:
            text = "Suggestions : accessoires que tu as validés pour cet opérateur et cette arme."
        else:
            text = ("Aucune liste d'accessoires connue pour cette combinaison : saisie libre. "
                    "Aucune compatibilité n'est supposée.")
        self.attachment_hint.setText(text)
        self.attachment_hint.setVisible(bool(text))

    def _reload_dynamic_filters(self) -> None:
        names = self.ctx.attachments.filter_names()
        self._refill(self.filter_attachment, "Tous les accessoires", [(n, n) for n in names])
        self._refill(self.filter_tag, "Toutes les étiquettes",
                     [(f"#{tag}  ({count})", tag) for tag, count in self.ctx.presets.tags()])

    # --- Liste et filtres --------------------------------------------------------------------

    def current_filter(self) -> PresetFilter:
        return PresetFilter(self.search.text(), self.filter_side.currentData(),
                            self.filter_operator.currentData(), self.filter_weapon.currentData(),
                            self.filter_attachment.currentData(), self.filter_tag.currentData(),
                            self.favorites_only.isChecked(), self.sort_combo.currentData())

    def flush_search(self) -> None:
        """Applique tout de suite une recherche en attente."""
        if self._search_timer.isActive():
            self._search_timer.stop()
            self.refresh_list()

    def reset_filters(self) -> None:
        """Remet les filtres à zéro ; le tri est une préférence d'affichage et n'est pas touché."""
        combos = (self.filter_side, self.filter_operator, self.filter_weapon, self.filter_attachment, self.filter_tag)
        widgets = (self.search, self.favorites_only, *combos)
        self._search_timer.stop()
        for widget in widgets:
            widget.blockSignals(True)
        self.search.clear()
        self.favorites_only.setChecked(False)
        for combo in combos:
            combo.setCurrentIndex(0)
        for widget in widgets:
            widget.blockSignals(False)
        self._on_filter_side_changed()

    def visible_ids(self) -> list[int]:
        return [self.preset_list.item(i).data(Qt.UserRole) for i in range(self.preset_list.count())]

    @measured("interface.liste_presets")
    def refresh_list(self, *_: object) -> None:
        self._search_timer.stop()
        self._reload_dynamic_filters()
        flt = self.current_filter()
        presets = self.ctx.presets.search(flt)
        preset_images = self.ctx.images.images_of("preset")       # deux requêtes pour toute la liste
        operator_images = self.ctx.images.images_of("operator")
        self._restoring = True
        try:
            self.preset_list.clear()
            for preset in presets:
                item = QListWidgetItem(self._item_text(preset))
                item.setData(Qt.UserRole, preset.id)
                sha = preset_images.get(preset.id) or operator_images.get(preset.operator_id)
                item.setIcon(self.pictures.icon(sha, preset.operator_name or preset.name, LIST_IMAGE_SIZE))
                if not preset.reference_ok:
                    item.setToolTip("Référence opérateur/arme invalide : ouvre le preset pour la corriger.")
                else:
                    parts = [f"{label} : {preset.attachment(c)}" for c, label in ATTACHMENT_CATEGORIES.items()
                             if preset.attachment(c)]
                    item.setToolTip("\n".join(parts) or "Aucun accessoire renseigné")
                self.preset_list.addItem(item)
                if preset.id == self._editing_id:
                    self.preset_list.setCurrentItem(item)
            if self._editing_id is None or self.preset_list.currentItem() is None:
                self.preset_list.setCurrentRow(-1)
        finally:
            self._restoring = False
        total = self.ctx.presets.count()
        self.count_label.setText(f"{len(presets)} / {total}")
        trashed = self.ctx.presets.count_trashed()
        self.trash_btn.setText(f"Corbeille ({trashed})" if trashed else "Corbeille")
        self.reset_filters_btn.setEnabled(flt.is_active)
        if presets:
            self.empty_label.hide()
        else:
            self.empty_label.setText(
                "Aucun preset ne correspond aux filtres." if total else
                "Aucun preset pour l'instant.\nRemplis l'éditeur pour créer ta première configuration."
            )
            self.empty_label.show()

    @staticmethod
    def _item_text(p: Preset) -> str:
        marker = ("⚠ " if not p.reference_ok else "") + ("★ " if p.is_favorite else "")
        tags = "  ·  " + " ".join(f"#{t}" for t in p.tags) if p.tags else ""
        return f"{marker}{p.name}\n{p.operator_name or '—'}  ·  {p.weapon_name or '—'}{tags}"

    # --- Édition -----------------------------------------------------------------------------

    def _form_state(self) -> tuple:
        return (self.name.text(), self.operator.currentData(), self.weapon.currentData(),
                *(field.text() for field in self.attachment_fields.values()), self.notes.toPlainText(),
                parse_tags(self.tags_edit.text()))

    @property
    def editing_id(self) -> int | None:
        return self._editing_id

    def is_dirty(self) -> bool:
        state = self._form_state()
        if self._editing_id is None:
            return any(str(value).strip() for value in (state[0], *state[3:-1])) or bool(state[-1])
        return state != self._baseline

    def _confirm_discard(self) -> bool:
        return not self.is_dirty() or self.confirm(
            "Modifications non enregistrées", "Abandonner les modifications en cours ?")

    def _on_current_changed(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        if self._restoring or current is None:
            return
        preset_id = current.data(Qt.UserRole)
        if preset_id == self._editing_id:
            return
        if not self._confirm_discard():
            self._restoring = True
            try:
                if previous is not None:
                    self.preset_list.setCurrentItem(previous)
                else:
                    self.preset_list.setCurrentRow(-1)
            finally:
                self._restoring = False
            return
        self.open_preset(preset_id)

    def open_preset(self, preset_id: int) -> None:
        try:
            preset = self.ctx.presets.get(preset_id)
        except NotFoundError as exc:
            self.warn("Preset introuvable", str(exc))
            self.clear_form()
            self.refresh_list()
            return
        self._editing_id = preset.id
        self.form_title.setText("Modifier une configuration")
        self.save_btn.setText("Enregistrer les modifications")
        self.meta_label.setText(f"Créé le {local_datetime(preset.created_at)}  ·  "
                                f"modifié le {local_datetime(preset.updated_at)}")
        self.name.setText(preset.name)
        if preset.operator_side in SIDES:
            self.side.setCurrentText(preset.operator_side)
        op_index = self.operator.findData(preset.operator_id) if preset.operator_id is not None else -1
        self.operator.setCurrentIndex(op_index)
        if op_index < 0:
            self._fill_editor_weapons()
        weapon_index = self.weapon.findData(preset.weapon_id) if preset.weapon_id is not None else -1
        self.weapon.setCurrentIndex(weapon_index)
        self._refresh_attachment_suggestions()
        for category, field in self.attachment_fields.items():
            field.setText(preset.attachment(category))
        self.notes.setPlainText(preset.notes)
        self.tags_edit.setText(", ".join(preset.tags))
        self._show_favorite(preset.is_favorite, enabled=True)
        if not preset.reference_ok:
            self.warning_label.setText(
                "Référence invalide : l'opérateur ou l'arme de ce preset "
                f"({preset.operator_name or 'inconnu'} / {preset.weapon_name or 'inconnue'}) n'existe plus dans "
                "le catalogue, ou l'arme n'est plus associée à l'opérateur. Choisis-les à nouveau avant "
                "d'enregistrer.")
            self.warning_label.show()
        elif problems := self.ctx.attachments.problems(preset.to_draft()):
            self.warning_label.setText("Accessoires à revoir avant d'enregistrer (le catalogue a changé) :\n"
                                       + "\n".join(f"• {p}" for p in problems))
            self.warning_label.show()
        else:
            self.warning_label.hide()
        self._baseline = self._form_state()

    def clear_form(self) -> None:
        self._editing_id = None
        self.form_title.setText("Créer une configuration")
        self.save_btn.setText("Enregistrer le preset")
        self.meta_label.setText("Nouveau preset")
        self.warning_label.hide()
        self.name.clear()
        for field in self.attachment_fields.values():
            field.clear()
        self.notes.clear()
        self.tags_edit.clear()
        self._show_favorite(False, enabled=False)
        if self.operator.currentIndex() < 0 and self.operator.count():
            self.operator.setCurrentIndex(0)
        self._refresh_attachment_suggestions()
        self._restoring = True
        try:
            self.preset_list.setCurrentRow(-1)
        finally:
            self._restoring = False
        self._baseline = self._form_state()

    def refresh_image(self) -> None:
        self._show_image()

    def _show_image(self) -> None:
        """Image du preset, sinon celle de son opérateur, sinon un monogramme."""
        preset_id = self._editing_id
        preset_sha = self.ctx.images.image_of("preset", preset_id) if preset_id is not None else None
        operator_id = self.operator.currentData()
        operator_sha = self.ctx.images.image_of("operator", operator_id) if operator_id is not None else None
        text = self.operator.currentText() or self.name.text() or "?"
        self.image_preview.setPixmap(
            self.pictures.pixmap_or_monogram(preset_sha or operator_sha, text, EDITOR_IMAGE_SIZE))
        self.image_btn.setEnabled(preset_id is not None)
        self.remove_image_btn.setEnabled(preset_sha is not None)
        if preset_id is None:
            self.image_hint.setText("Enregistre d'abord le preset pour lui associer une image.")
        elif preset_sha is None and operator_sha is not None:
            self.image_hint.setText("Image de l'opérateur. " + IMAGE_HINT)
        else:
            self.image_hint.setText(IMAGE_HINT)

    def choose_preset_image(self) -> None:
        """S'applique immédiatement, comme le favori : indépendant des modifications du formulaire."""
        if self._editing_id is None:
            return
        path = self.choose_image_path()
        if not path:
            return
        try:
            self.ctx.images.set_image("preset", self._editing_id, path)
        except ValidationError as exc:
            self.warn("Image refusée", "\n".join(exc.messages))
            return
        except DomainError as exc:
            self.warn("Image refusée", str(exc))
            return
        self._show_image()
        self.refresh_list()
        self.status_message.emit("Image ajoutée")

    def remove_preset_image(self) -> None:
        if self._editing_id is None or not self.ctx.images.remove_image("preset", self._editing_id):
            return
        self._show_image()
        self.refresh_list()
        self.status_message.emit("Image retirée")

    def _show_favorite(self, value: bool, enabled: bool) -> None:
        self.favorite_btn.setChecked(value)
        self.favorite_btn.setEnabled(enabled)
        self.history_btn.setEnabled(enabled)
        self._show_image()
        self.favorite_btn.setText("★  Favori" if value else "☆  Ajouter aux favoris")
        self.favorite_btn.setToolTip("Enregistre d'abord le preset pour le mettre en favori." if not enabled
                                     else "Le favori s'applique immédiatement, sans toucher aux autres champs.")

    def toggle_favorite(self) -> None:
        """Bascule immédiate : un classement, indépendant des modifications en cours dans le formulaire."""
        if self._editing_id is None:
            self._show_favorite(False, enabled=False)
            return
        value = self.favorite_btn.isChecked()
        try:
            self.ctx.presets.set_favorite(self._editing_id, value)
        except NotFoundError as exc:
            self.warn("Preset introuvable", str(exc))
            self.clear_form()
            self.refresh_list()
            return
        self._show_favorite(value, enabled=True)
        self.refresh_list()
        self.status_message.emit("Ajouté aux favoris" if value else "Retiré des favoris")

    def new_preset(self) -> None:
        if self._confirm_discard():
            self.clear_form()

    def new_preset_for(self, operator_id: int) -> bool:
        """Nouveau preset prérempli avec un opérateur (depuis la page Catalogue)."""
        index = self.operator.findData(operator_id)
        if index < 0 or not self._confirm_discard():
            return False
        self.clear_form()
        self.operator.setCurrentIndex(index)
        self._baseline = self._form_state()   # rien de saisi : quitter ne demande pas de confirmation
        self.name.setFocus()
        return True

    def _draft(self) -> PresetDraft:
        return PresetDraft(self.name.text(), self.operator.currentData(), self.weapon.currentData(),
                           self.optic.text(), self.barrel.text(), self.grip.text(), self.notes.toPlainText(),
                           self.underbarrel.text(), parse_tags(self.tags_edit.text()))

    def save(self) -> None:
        draft = self._draft()
        remember = self.remember_attachments.isChecked()
        try:
            if self._editing_id is None:
                preset_id = self.ctx.presets.create(draft, remember=remember)
                message = "Preset créé"
            else:
                self.ctx.presets.update(self._editing_id, draft, remember=remember)
                preset_id = self._editing_id
                message = "Modifications enregistrées"
        except ValidationError as exc:
            self.warn("Preset non enregistré", "\n".join(f"• {m}" for m in exc.messages))
            return
        except NotFoundError as exc:
            self.warn("Preset introuvable", str(exc))
            self._editing_id = None
            self.refresh_list()
            return
        self._editing_id = preset_id
        self.refresh_list()
        self.open_preset(preset_id)
        if remember:
            self.data_changed.emit()   # la page Catalogue affiche les accessoires mémorisés
        self.status_message.emit(message)

    def _selected_id(self) -> int | None:
        item = self.preset_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def duplicate_selected(self) -> None:
        preset_id = self._selected_id()
        if preset_id is None:
            self.status_message.emit("Sélectionne d'abord un preset")
            return
        if not self._confirm_discard():
            return
        try:
            new_id = self.ctx.presets.duplicate(preset_id)
        except NotFoundError as exc:
            self.warn("Preset introuvable", str(exc))
            self.refresh_list()
            return
        self._editing_id = new_id
        self.refresh_list()
        self.open_preset(new_id)
        self.status_message.emit("Preset dupliqué")

    def delete_selected(self) -> None:
        preset_id = self._selected_id()
        if preset_id is None:
            self.status_message.emit("Sélectionne d'abord un preset")
            return
        if not self.confirm("Mettre à la corbeille",
                            f"Mettre ce preset à la corbeille ?\nIl reste récupérable pendant "
                            f"{TRASH_RETENTION_DAYS} jours."):
            return
        try:
            self.ctx.presets.delete(preset_id)
        except NotFoundError:
            pass
        self.clear_form()
        self.refresh_list()
        self.data_changed.emit()
        self.status_message.emit("Preset mis à la corbeille")

    # --- Historique et corbeille -------------------------------------------------------------

    def run_dialog(self, dialog: QDialog) -> None:
        """Affiche une fenêtre secondaire (remplaçable dans les tests)."""
        dialog.exec()

    def open_history(self) -> None:
        if self._editing_id is None:
            return
        if not self._confirm_discard():
            return
        preset_id = self._editing_id
        dialog = HistoryDialog(self.ctx, preset_id, self)
        self.run_dialog(dialog)
        if dialog.restored:
            self.refresh_list()
            self.open_preset(preset_id)
            self.data_changed.emit()
            self.status_message.emit("Version restaurée")
        elif self.is_dirty():
            self.open_preset(preset_id)   # modifications abandonnées après confirmation

    def open_trash(self) -> None:
        dialog = TrashDialog(self.ctx, self)
        self.run_dialog(dialog)
        if dialog.changed:
            self.refresh_list()
            self.data_changed.emit()
        else:
            self.refresh_list()

    # --- Import / export ---------------------------------------------------------------------

    def export_json(self) -> None:
        ids: list[int] | None = None
        total = self.ctx.presets.count()
        visible = self.visible_ids()
        if self.current_filter().is_active and len(visible) < total:
            scope = self.ask_export_scope(len(visible), total)
            if scope is None:
                return
            ids = visible if scope == "visible" else None
        path = self.choose_export_path()
        if not path:
            return
        try:
            result = self.ctx.exchange.export(path, ids)
        except DomainError as exc:
            self.warn("Erreur d'export", str(exc))
            return
        text = f"{result.exported} preset(s) exporté(s)."
        if result.skipped_invalid:
            text += f"\n{result.skipped_invalid} preset(s) non exporté(s) : référence opérateur/arme invalide."
        self.inform("Export terminé", text)

    def import_json(self) -> None:
        path = self.choose_import_path()
        if not path:
            return
        try:
            report = self.ctx.exchange.analyze(path)
        except DomainError as exc:
            self.warn("Import impossible", str(exc))
            return
        if not report.candidates:
            details = describe_issues(report)
            self.warn("Aucun preset importable", describe_report(report) + (f"\n\n{details}" if details else ""))
            return
        strategy = self.choose_import_strategy(report)
        if strategy is None:
            return
        try:
            result = self.ctx.exchange.apply(report, strategy)
        except DomainError as exc:
            self.warn("Import annulé", f"Aucune modification n'a été faite.\n{exc}")
            return
        self.refresh_list()
        self.data_changed.emit()
        self.inform("Import terminé", f"{result.added} ajouté(s), {result.replaced} remplacé(s), "
                                      f"{result.skipped} ignoré(s), {len(report.issues)} invalide(s).")
