"""Page Catalogue : version et sources, opérateurs, armes, état des données, import d'un catalogue."""
from __future__ import annotations

from collections import Counter
from datetime import date

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QMessageBox, QPushButton, QStackedWidget, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..bootstrap import AppContext
from ..domain.errors import DomainError, ValidationError
from ..domain.models import ATTACHMENT_CATEGORIES, DATA_STATUS_LABELS, SIDES
from ..infra.db import fold
from ..infra.diagnostics import measured
from ..services.catalog_import_service import CatalogDiff, CatalogFile, load_catalog_file
from .catalog_cards import CatalogCardsView
from .formatting import local_datetime
from .images import IMAGE_FILTER, Pictures, on_backdrop
from .widgets import ORIGIN_HINTS

RETIRED_COLOR = QColor("#5d6e88")
STATUS_COLORS = {"verified": QColor("#7fd1a0"), "to_verify": QColor("#ffd48a"), "demo": QColor("#91a2bc"),
                 "user": QColor("#6fb8ff")}
ATTACHMENT_ROLE = Qt.UserRole + 1
ENTITY_ROLE = Qt.UserRole + 2     # ("operator" | "weapon", id) : cible d'une image
TREE_IMAGE_SIZE = 40      # vignette demandée (taille de cache existante)…
TREE_ICON_SIZE = 28       # …affichée plus petite pour garder un arbre compact
MAX_LISTED = 15


def _short_list(items: list[str]) -> str:
    shown = ", ".join(items[:MAX_LISTED])
    return shown + (f" … (+{len(items) - MAX_LISTED})" if len(items) > MAX_LISTED else "")


def describe_diff(diff: CatalogDiff) -> str:
    lines = [f"Version installée : {diff.current_version or 'aucune'}  →  nouvelle version : {diff.new_version}"]
    if diff.is_downgrade:
        lines.append("⚠ Ce catalogue est plus ANCIEN que celui installé.")
    if not diff.has_changes:
        lines.append("\nAucun changement d'opérateur ni d'arme.")
        return "\n".join(lines + describe_integrity(diff))
    for label, items in (("Opérateurs ajoutés", diff.added_operators),
                         ("Opérateurs mis à jour", diff.updated_operators),
                         ("Opérateurs réactivés", diff.reactivated_operators),
                         ("Opérateurs retirés", diff.retired_operators),
                         ("Armes ajoutées", diff.added_weapons),
                         ("Armes retirées d'un opérateur", diff.retired_links),
                         ("Listes d'accessoires modifiées", diff.attachment_changes)):
        if items:
            lines.append(f"\n{label} ({len(items)}) : {_short_list(items)}")
    if diff.newly_affected_presets:
        lines.append(f"\n{diff.newly_affected_presets} preset(s) utiliseront un élément retiré. "
                     "Ils restent consultables et modifiables.")
    lines.append("\nRien n'est supprimé : les éléments retirés sont seulement désactivés.")
    return "\n".join(lines + describe_integrity(diff))


def describe_integrity(diff: CatalogDiff) -> list[str]:
    lines = ["", "✓ Fichier scellé : son contenu n'a pas été modifié depuis son scellement." if diff.sealed
             else "⚠ Fichier non scellé : impossible de vérifier qu'il n'a pas été modifié. "
                  "N'importe un catalogue que si tu as confiance en sa provenance."]
    if diff.file_sha256:
        lines.append(f"Empreinte SHA-256 du fichier, à comparer avec celle publiée par la source :\n"
                     f"{diff.file_sha256}")
    return lines


class CatalogPage(QWidget):
    catalog_changed = Signal()
    attachments_changed = Signal()
    images_changed = Signal()
    new_preset_requested = Signal(int)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.pictures = Pictures(ctx.images)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        panel = QFrame()
        panel.setObjectName("panel")
        box = QVBoxLayout(panel)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        eyebrow = QLabel("CATALOGUE")
        eyebrow.setObjectName("eyebrow")
        titles.addWidget(eyebrow)
        self.title = QLabel()
        self.title.setObjectName("title")
        titles.addWidget(self.title)
        head.addLayout(titles)
        head.addStretch()
        self.autofill_btn = QPushButton("Compléter les images manquantes…")
        self.autofill_btn.clicked.connect(self.open_autofill)
        head.addWidget(self.autofill_btn, alignment=Qt.AlignTop)
        self.import_btn = QPushButton("Importer un catalogue…")
        self.import_btn.clicked.connect(self.import_catalog)
        head.addWidget(self.import_btn, alignment=Qt.AlignTop)
        box.addLayout(head)

        self.notice = QLabel()
        self.notice.setObjectName("muted")
        self.notice.setWordWrap(True)
        self.notice.setOpenExternalLinks(False)
        self.notice.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.notice)

        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un opérateur ou une arme…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filters)
        self.status_filter = QComboBox()
        self.status_filter.addItem("Toutes les données", None)
        for key in ("verified", "to_verify"):
            self.status_filter.addItem(DATA_STATUS_LABELS[key], key)
        self.status_filter.addItem("Éléments retirés", "retired")
        self.status_filter.currentIndexChanged.connect(self._apply_filters)
        self.side_filter = QComboBox()
        self.side_filter.addItem("Tous les côtés", None)
        for side in SIDES:
            self.side_filter.addItem(side, side)
        self.side_filter.currentIndexChanged.connect(self._apply_filters)
        row.addWidget(self.search, 3)
        row.addWidget(self.side_filter, 1)
        row.addWidget(self.status_filter, 1)
        self.view_buttons = QButtonGroup(self)
        self.cards_btn = QPushButton("Cartes")
        self.list_btn = QPushButton("Liste")
        for button, view in ((self.cards_btn, "cards"), (self.list_btn, "list")):
            button.setObjectName("segment")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, v=view: self.set_view(v))
            self.view_buttons.addButton(button)
            row.addWidget(button)
        box.addLayout(row)

        self.cards = CatalogCardsView(self.pictures)
        self.cards.image_requested.connect(self.choose_image_for)
        self.cards.image_removal_requested.connect(self.remove_image_for)
        self.cards.new_preset_requested.connect(self.new_preset_requested)
        self.stack = QStackedWidget()

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Nom", "Détail", "Données"])
        self.tree.setIconSize(QSize(TREE_ICON_SIZE, TREE_ICON_SIZE))
        self.tree.setColumnWidth(0, 260)
        self.tree.setColumnWidth(1, 430)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.stack.addWidget(self.cards)
        self.stack.addWidget(self.tree)
        box.addWidget(self.stack, 1)
        layout.addWidget(panel)
        self.refresh()
        self.set_view(self.ctx.settings.catalog_view(), save=False)

    def set_view(self, view: str, save: bool = True) -> None:
        """« cards » (grille et détail) ou « list » (arbre). Le choix est mémorisé."""
        cards = view == "cards"
        self.stack.setCurrentWidget(self.cards if cards else self.tree)
        (self.cards_btn if cards else self.list_btn).setChecked(True)
        if save:
            self.ctx.settings.set_catalog_view("cards" if cards else "list")

    def current_view(self) -> str:
        return "cards" if self.stack.currentWidget() is self.cards else "list"

    # --- Points d'interaction (remplaçables dans les tests) ----------------------------------

    def choose_catalog_path(self) -> str:
        return QFileDialog.getOpenFileName(self, "Importer un catalogue", "", "Catalogue JSON (*.json)")[0]

    def confirm_import(self, diff: CatalogDiff) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("Mettre à jour le catalogue")
        box.setText(describe_diff(diff))
        apply_btn = box.addButton("Appliquer", QMessageBox.AcceptRole)
        box.addButton("Annuler", QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is apply_btn

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def inform(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    # --- Affichage ---------------------------------------------------------------------------

    @measured("interface.catalogue")
    def refresh(self) -> None:
        info = self.ctx.catalog.info()
        entries = self.ctx.catalog.entries()
        active = [e for e in entries if e.operator.is_active]
        verified = sum(1 for e in active if e.operator.data_status == "verified")
        if info is None:
            self.title.setText("Aucun catalogue installé")
            self.notice.setText("Importe un fichier de catalogue pour renseigner opérateurs et armes.")
        else:
            sources = ", ".join(s.name for s in info.sources) or "non précisées"
            self.title.setText(f"Version {info.catalog_version}")
            self.notice.setText(
                f"{len(active)} opérateurs actifs, dont {verified} vérifiés (recoupés par deux sources) et "
                f"{len(active) - verified} à vérifier.  Sources : {sources}.  Données relevées le "
                f"{date.fromisoformat(info.generated_at).strftime('%d/%m/%Y')}, installées le "
                f"{local_datetime(info.imported_at)}.  Gadgets non inclus.  Accessoires : relevés dans R6Data "
                "(une seule source, donc « à vérifier ») : proposés dans l'éditeur sans bloquer une autre saisie ; "
                "ceux que tu valides s'y ajoutent.  Images : boutons « Image… » du détail (vue Cartes) ou clic droit "
                "(vue Liste) pour ajouter la tienne, ou « Compléter les images manquantes… » (aucune n'est livrée avec l'application).")

        self._attachments = self.ctx.attachments.by_link()
        self._operator_images = self.ctx.images.images_of("operator")
        self._weapon_images = self.ctx.images.images_of("weapon")
        self._attachment_images = self.ctx.images.images_of("attachment")
        share_count = Counter(w.id for e in active for w in e.weapons if w.is_active)
        self.tree.clear()
        for side in SIDES:
            side_entries = [e for e in entries if e.operator.side == side]
            side_item = QTreeWidgetItem([side, f"{sum(e.operator.is_active for e in side_entries)} opérateurs", ""])
            self.tree.addTopLevelItem(side_item)
            for entry in side_entries:
                side_item.addChild(self._operator_item(entry, share_count))
            side_item.setExpanded(True)
        self.cards.populate(entries, self._operator_images, self._weapon_images, self._attachments)
        self._apply_filters()

    def _operator_item(self, entry, share_count: Counter) -> QTreeWidgetItem:
        op = entry.operator
        active_weapons = [w for w in entry.weapons if w.is_active]
        detail = f"{len(active_weapons)} arme(s)" + ("" if op.is_active else "  ·  retiré du catalogue")
        item = QTreeWidgetItem([op.name, detail, DATA_STATUS_LABELS.get(op.data_status, op.data_status)])
        item.setData(0, Qt.UserRole, ("retired" if not op.is_active else op.data_status))
        item.setData(0, ENTITY_ROLE, ("operator", op.id))
        item.setIcon(0, self.pictures.icon(self._operator_images.get(op.id), op.name, TREE_IMAGE_SIZE))
        if entry.sources:
            item.setToolTip(0, "Sources :\n" + "\n".join(f"{s.name} — {s.url}" for s in entry.sources))
        self._colorize(item, op.data_status, op.is_active)
        for weapon in entry.weapons:
            shared = share_count[weapon.id]
            detail = weapon.slot + (f"  ·  partagée par {shared} opérateurs" if shared > 1 and weapon.is_active else "")
            if not weapon.is_active:
                detail += "  ·  retirée"
            attachments = self._attachments.get((op.id, weapon.id), [])
            if attachments:
                detail += f"  ·  {len(attachments)} accessoire(s)"
            child = QTreeWidgetItem([weapon.name, detail,
                                     DATA_STATUS_LABELS.get(weapon.data_status, weapon.data_status)])
            child.setData(0, Qt.UserRole, "retired" if not weapon.is_active else weapon.data_status)
            child.setData(0, ENTITY_ROLE, ("weapon", weapon.id))
            weapon_pixmap = self.pictures.pixmap(self._weapon_images.get(weapon.id), TREE_IMAGE_SIZE)
            if weapon_pixmap is not None:
                child.setIcon(0, QIcon(on_backdrop(weapon_pixmap, TREE_IMAGE_SIZE, TREE_IMAGE_SIZE)))
            self._colorize(child, weapon.data_status, weapon.is_active and op.is_active)
            for a in attachments:
                origin = ORIGIN_HINTS.get(a.origin, a.origin)
                grand = QTreeWidgetItem([a.name, f"{ATTACHMENT_CATEGORIES[a.category]}  ·  {origin}",
                                         DATA_STATUS_LABELS.get(a.data_status, a.data_status)])
                grand.setData(0, ATTACHMENT_ROLE, (op.id, weapon.id, a.id, a.origin))
                a_pixmap = self.pictures.pixmap(self._attachment_images.get(a.id), TREE_IMAGE_SIZE)
                if a_pixmap is not None:
                    grand.setIcon(0, QIcon(on_backdrop(a_pixmap, TREE_IMAGE_SIZE, TREE_IMAGE_SIZE)))
                if a.origin == "user":
                    grand.setToolTip(0, "Clic droit pour oublier cet accessoire.")
                self._colorize(grand, a.data_status, weapon.is_active and op.is_active)
                child.addChild(grand)
            item.addChild(child)
        return item

    def _on_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        menu = QMenu(self)
        actions = {}
        data = item.data(0, ATTACHMENT_ROLE)
        if data and data[3] == "user":
            actions[menu.addAction("Oublier cet accessoire")] = lambda: self.forget_attachment(item)
        entity = item.data(0, ENTITY_ROLE)
        if entity:
            actions[menu.addAction("Choisir une image…")] = lambda: self.choose_entity_image(item)
            if self.ctx.images.image_of(*entity):
                actions[menu.addAction("Retirer l'image")] = lambda: self.remove_entity_image(item)
        if not actions:
            return
        chosen = menu.exec(self.tree.viewport().mapToGlobal(pos))
        if chosen in actions:
            actions[chosen]()

    def choose_image_path(self) -> str:
        return QFileDialog.getOpenFileName(self, "Choisir une image", "", IMAGE_FILTER)[0]

    def choose_entity_image(self, item: QTreeWidgetItem) -> bool:
        return self.choose_image_for(*item.data(0, ENTITY_ROLE))

    def remove_entity_image(self, item: QTreeWidgetItem) -> bool:
        return self.remove_image_for(*item.data(0, ENTITY_ROLE))

    def open_autofill(self):
        """Ouvre la fenêtre de remplissage automatique ; le catalogue se met à jour à chaque import."""
        from .image_autofill_dialog import ImageAutofillDialog
        dialog = ImageAutofillDialog(self.ctx, self)
        dialog.setModal(True)
        dialog.images_changed.connect(self.refresh)
        dialog.show()
        return dialog

    def choose_image_for(self, kind: str, entity_id: int) -> bool:
        path = self.choose_image_path()
        if not path:
            return False
        try:
            self.ctx.images.set_image(kind, entity_id, path)
        except ValidationError as exc:
            self.warn("Image refusée", "\n".join(exc.messages))
            return False
        except DomainError as exc:
            self.warn("Image refusée", str(exc))
            return False
        self.refresh()
        self.images_changed.emit()
        return True

    def remove_image_for(self, kind: str, entity_id: int) -> bool:
        if not self.ctx.images.remove_image(kind, entity_id):
            return False
        self.refresh()
        self.images_changed.emit()
        return True

    def forget_attachment(self, item: QTreeWidgetItem) -> bool:
        """Oublie une compatibilité validée par l'utilisateur. Les presets ne sont pas modifiés."""
        operator_id, weapon_id, attachment_id, origin = item.data(0, ATTACHMENT_ROLE)
        if origin != "user" or not self.confirm(
                "Oublier l'accessoire", f"Ne plus proposer « {item.text(0)} » pour {item.parent().text(0)} "
                f"avec cet opérateur ?\nLes presets qui l'utilisent ne sont pas modifiés."):
            return False
        self.ctx.attachments.forget(operator_id, weapon_id, attachment_id)
        self.refresh()
        self.attachments_changed.emit()
        return True

    @staticmethod
    def _colorize(item: QTreeWidgetItem, status: str, active: bool) -> None:
        if not active:
            for col in range(3):
                item.setForeground(col, QBrush(RETIRED_COLOR))
        else:
            item.setForeground(2, QBrush(STATUS_COLORS.get(status, RETIRED_COLOR)))

    def _apply_filters(self, *_: object) -> None:
        needle = fold(self.search.text().strip())
        wanted = self.status_filter.currentData()
        side = self.side_filter.currentData()
        self.cards.apply_filter(needle, wanted, side)
        for i in range(self.tree.topLevelItemCount()):
            side_item = self.tree.topLevelItem(i)
            side_item.setHidden(side is not None and side_item.text(0) != side)
            for j in range(side_item.childCount()):
                op_item = side_item.child(j)
                op_text = not needle or needle in fold(op_item.text(0))
                any_child = False
                for k in range(op_item.childCount()):
                    child = op_item.child(k)
                    text_ok = op_text or needle in fold(child.text(0))
                    status_ok = wanted is None or child.data(0, Qt.UserRole) == wanted
                    child.setHidden(not (text_ok and status_ok))
                    any_child = any_child or (text_ok and status_ok)
                op_status_ok = wanted is None or op_item.data(0, Qt.UserRole) == wanted
                op_item.setHidden(not ((op_text and op_status_ok) or any_child))
                op_item.setExpanded(bool(needle or wanted) and any_child)

    # --- Import ------------------------------------------------------------------------------

    def import_catalog(self) -> None:
        path = self.choose_catalog_path()
        if not path:
            return
        try:
            catalog: CatalogFile = load_catalog_file(path)
            diff = self.ctx.catalog_import.preview(catalog)
        except DomainError as exc:
            self.warn("Catalogue refusé", str(exc))
            return
        if not self.confirm_import(diff):
            return
        try:
            self.ctx.catalog_import.apply(catalog)
        except DomainError as exc:
            self.warn("Import annulé", f"Aucune modification n'a été faite.\n{exc}")
            return
        self.refresh()
        self.catalog_changed.emit()
        self.inform("Catalogue mis à jour", f"Catalogue version {diff.new_version} installé.")
