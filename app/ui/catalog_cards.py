"""Vue « Cartes » de la page Catalogue : grille d'opérateurs et panneau de détail.

Les images sont celles de l'utilisateur (ou un monogramme) : aucune illustration du jeu n'est fournie.
La vue n'écrit rien elle-même : elle émet des signaux que la page Catalogue traite.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QIcon, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QSplitter, QVBoxLayout, QWidget)

from ..domain.models import ATTACHMENT_CATEGORIES, DATA_STATUS_LABELS
from ..infra.db import fold
from ..services.catalog_service import CatalogEntry
from .images import Pictures, monogram, on_backdrop

CARD_IMAGE = 96           # taille de vignette en cache (images.thumbs)
DETAIL_IMAGE = 160
DETAIL_SHOWN = 116       # affichée un peu plus petite pour laisser la place aux armes
WEAPON_IMAGE = 64
WEAPON_TILE = QSize(112, 56)    # visuels d'armes : formats larges, posés sur un fond clair
OP_ROLE = Qt.UserRole
STATUS_ROLE = Qt.UserRole + 1
SEARCH_ROLE = Qt.UserRole + 2
SIDE_ROLE = Qt.UserRole + 3
WEAPON_ROLE = Qt.UserRole + 4


def _label(text: str, name: str, wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


def _grid(icon: int, cell: QSize) -> QListWidget:
    grid = QListWidget()
    grid.setObjectName("cardGrid")
    grid.setViewMode(QListView.IconMode)
    grid.setIconSize(QSize(icon, icon))
    grid.setGridSize(cell)
    grid.setResizeMode(QListView.Adjust)
    grid.setMovement(QListView.Static)
    grid.setWordWrap(True)
    grid.setTextElideMode(Qt.ElideNone)
    return grid


def _card(grid: QListWidget, pixmap: QPixmap, text: str) -> QListWidgetItem:
    """Carte : image nette même sélectionnée (pas de teinte de sélection), taille fixe dans sa cellule."""
    icon = QIcon()
    for mode in (QIcon.Normal, QIcon.Selected, QIcon.Active):
        icon.addPixmap(pixmap, mode)
    item = QListWidgetItem(icon, text)
    cell = grid.gridSize()
    item.setSizeHint(QSize(cell.width() - 10, cell.height() - 10))
    item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
    return item


class CatalogCardsView(QWidget):
    image_requested = Signal(str, int)          # (« operator » | « weapon », identifiant)
    image_removal_requested = Signal(str, int)
    new_preset_requested = Signal(int)          # identifiant d'opérateur

    def __init__(self, pictures: Pictures, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pictures = pictures
        self._entries: dict[int, CatalogEntry] = {}
        self._op_images: dict[int, str] = {}
        self._weapon_images: dict[int, str] = {}
        self._attachments: dict = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Horizontal)
        self.grid = _grid(CARD_IMAGE, QSize(140, 164))
        self.grid.currentItemChanged.connect(lambda *_: self._show_detail())
        splitter.addWidget(self.grid)
        detail_scroll = QScrollArea()           # fenêtre basse : le détail défile au lieu de se chevaucher
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.NoFrame)
        detail_scroll.setWidget(self._build_detail())
        splitter.addWidget(detail_scroll)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter)

    # --- Construction ------------------------------------------------------------------------

    def _build_detail(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("cardDetail")
        frame.setMinimumWidth(360)
        box = QVBoxLayout(frame)
        box.setSpacing(8)
        head = QHBoxLayout()
        self.detail_image = QLabel()
        self.detail_image.setObjectName("cardImage")
        self.detail_image.setFixedSize(DETAIL_SHOWN + 8, DETAIL_SHOWN + 8)
        self.detail_image.setAlignment(Qt.AlignCenter)
        head.addWidget(self.detail_image, alignment=Qt.AlignTop)
        titles = QVBoxLayout()
        self.detail_side = _label("", "eyebrow")
        self.detail_name = _label("Choisis un opérateur", "title")
        self.detail_meta = _label("", "muted")
        self.detail_sources = _label("", "meta")
        self.detail_sources.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for widget in (self.detail_side, self.detail_name, self.detail_meta, self.detail_sources):
            titles.addWidget(widget)
        titles.addStretch()
        row = QHBoxLayout()
        self.create_btn = QPushButton("Créer un preset")
        self.create_btn.setObjectName("primary")
        self.create_btn.setToolTip("Ouvre l'éditeur de la Bibliothèque avec cet opérateur")
        self.create_btn.clicked.connect(self._request_preset)
        row.addWidget(self.create_btn)
        self.op_image_btn = QPushButton("Image…")
        self.op_image_btn.setToolTip("Choisir une image pour cet opérateur (PNG, JPEG ou WebP)")
        self.op_image_btn.clicked.connect(lambda: self._request("operator", self.image_requested))
        self.op_remove_btn = QPushButton("Retirer")
        self.op_remove_btn.clicked.connect(lambda: self._request("operator", self.image_removal_requested))
        row.addWidget(self.op_image_btn)
        row.addWidget(self.op_remove_btn)
        row.addStretch()
        titles.addLayout(row)
        head.addLayout(titles, 1)
        box.addLayout(head)

        box.addWidget(_label("ARMES", "eyebrow"))
        self.weapon_grid = _grid(WEAPON_IMAGE, QSize(128, 122))
        self.weapon_grid.setIconSize(WEAPON_TILE)
        self.weapon_grid.setFixedHeight(138)      # une rangée visible, les suivantes défilent
        frame.setMinimumHeight(380)
        self.weapon_grid.currentItemChanged.connect(lambda *_: self._update_buttons())
        box.addWidget(self.weapon_grid)
        self.weapon_detail = _label("", "meta")
        box.addWidget(self.weapon_detail)
        row = QHBoxLayout()
        self.weapon_image_btn = QPushButton("Image de l'arme…")
        self.weapon_image_btn.clicked.connect(lambda: self._request("weapon", self.image_requested))
        self.weapon_remove_btn = QPushButton("Retirer")
        self.weapon_remove_btn.clicked.connect(lambda: self._request("weapon", self.image_removal_requested))
        row.addWidget(self.weapon_image_btn)
        row.addWidget(self.weapon_remove_btn)
        row.addStretch()
        box.addLayout(row)
        box.addStretch()
        return frame

    # --- Données -----------------------------------------------------------------------------

    def populate(self, entries: list[CatalogEntry], op_images: dict[int, str], weapon_images: dict[int, str],
                 attachments: dict) -> None:
        keep = self.selected_operator_id()
        self._entries = {e.operator.id: e for e in entries}
        self._op_images, self._weapon_images, self._attachments = op_images, weapon_images, attachments
        self.grid.blockSignals(True)
        self.grid.clear()
        for entry in entries:
            op = entry.operator
            active = [w for w in entry.weapons if w.is_active]
            status = op.data_status if op.is_active else "retired"
            suffix = f"{len(active)} arme(s)" if op.is_active else "retiré"
            item = _card(self.grid, self.pictures.pixmap_or_monogram(op_images.get(op.id), op.name, CARD_IMAGE),
                         f"{op.name}\n{suffix}")
            item.setData(OP_ROLE, op.id)
            item.setData(STATUS_ROLE, status)
            item.setData(SIDE_ROLE, op.side)
            item.setData(SEARCH_ROLE, fold(" ".join([op.name, *(w.name for w in entry.weapons)])))
            item.setToolTip(f"{op.name} · {op.side} · {DATA_STATUS_LABELS.get(op.data_status, op.data_status)}")
            if not op.is_active:
                item.setForeground(QBrush(Qt.gray))
            self.grid.addItem(item)
        self.grid.blockSignals(False)
        self._select(keep)

    def apply_filter(self, needle: str, status: str | None, side: str | None) -> None:
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            visible = ((not needle or needle in item.data(SEARCH_ROLE))
                       and (status is None or item.data(STATUS_ROLE) == status)
                       and (side is None or item.data(SIDE_ROLE) == side))
            item.setHidden(not visible)
        current = self.grid.currentItem()
        if current is None or current.isHidden():
            self._select(None)

    def visible_operator_names(self) -> list[str]:
        return [self._entries[self.grid.item(i).data(OP_ROLE)].operator.name
                for i in range(self.grid.count()) if not self.grid.item(i).isHidden()]

    def selected_operator_id(self) -> int | None:
        item = self.grid.currentItem()
        return item.data(OP_ROLE) if item is not None and not item.isHidden() else None

    def select_operator(self, operator_id: int) -> bool:
        return self._select(operator_id, exact=True)

    def selected_weapon_id(self) -> int | None:
        item = self.weapon_grid.currentItem()
        return item.data(WEAPON_ROLE) if item is not None else None

    def _select(self, operator_id: int | None, exact: bool = False) -> bool:
        target = None
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            if item.isHidden():
                continue
            if item.data(OP_ROLE) == operator_id:
                target = item
                break
            if target is None and not exact:
                target = item
        self.grid.setCurrentItem(target)
        if target is None:
            self._show_detail()
        return target is not None

    # --- Détail ------------------------------------------------------------------------------

    def _show_detail(self) -> None:
        op_id = self.selected_operator_id()
        entry = self._entries.get(op_id) if op_id is not None else None
        self.weapon_grid.blockSignals(True)     # vidée puis remplie : un seul calcul des boutons, à la fin
        try:
            self._fill_detail(entry)
        finally:
            self.weapon_grid.blockSignals(False)
        self._update_buttons()

    def _fill_detail(self, entry: CatalogEntry | None) -> None:
        self.weapon_grid.clear()
        if entry is None:
            self.detail_image.clear()
            self.detail_side.setText("")
            self.detail_name.setText("Aucun opérateur" if self.grid.count() else "Aucun catalogue")
            self.detail_meta.setText("Modifie la recherche ou les filtres." if self.grid.count() else "")
            self.detail_sources.setText("")
            self.weapon_detail.setText("")
            return
        op = entry.operator
        self.detail_image.setPixmap(self.pictures.pixmap_or_monogram(self._op_images.get(op.id), op.name,
                                                                     DETAIL_IMAGE).scaled(
            DETAIL_SHOWN, DETAIL_SHOWN, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.detail_side.setText(op.side.upper())
        self.detail_name.setText(op.name)
        state = DATA_STATUS_LABELS.get(op.data_status, op.data_status)
        if not op.is_active:
            state += "  ·  retiré du catalogue"
        self.detail_meta.setText(state)
        self.detail_sources.setText("Sources : " + ", ".join(s.name for s in entry.sources) if entry.sources
                                    else "Sources : non précisées")
        self.detail_sources.setToolTip("\n".join(f"{s.name} — {s.url}" for s in entry.sources))
        for weapon in entry.weapons:
            attachments = self._attachments.get((op.id, weapon.id), [])
            lines = [weapon.name, weapon.slot + ("" if weapon.is_active else " · retirée")]
            picture = self.pictures.pixmap(self._weapon_images.get(weapon.id), DETAIL_IMAGE)
            if picture is not None:
                pixmap = on_backdrop(picture, WEAPON_TILE.width(), WEAPON_TILE.height())
            else:
                pixmap = monogram(weapon.name, WEAPON_TILE.height())
            item = _card(self.weapon_grid, pixmap, "\n".join(lines))
            item.setData(WEAPON_ROLE, weapon.id)
            tooltip = [f"{weapon.name} · {DATA_STATUS_LABELS.get(weapon.data_status, weapon.data_status)}"]
            tooltip += [f"{ATTACHMENT_CATEGORIES[a.category]} : {a.name}" for a in attachments]
            item.setToolTip("\n".join(tooltip))
            if not weapon.is_active:
                item.setForeground(QBrush(Qt.gray))
            self.weapon_grid.addItem(item)
        if self.weapon_grid.count():
            self.weapon_grid.setCurrentRow(0)

    def _update_buttons(self) -> None:
        op_id = self.selected_operator_id()
        entry = self._entries.get(op_id) if op_id is not None else None
        weapon_id = self.selected_weapon_id()
        self.op_image_btn.setEnabled(entry is not None)
        self.op_remove_btn.setEnabled(entry is not None and op_id in self._op_images)
        self.weapon_image_btn.setEnabled(weapon_id is not None)
        self.weapon_remove_btn.setEnabled(weapon_id is not None and weapon_id in self._weapon_images)
        self.create_btn.setEnabled(entry is not None and entry.operator.is_active)
        weapon = next((w for w in entry.weapons if w.id == weapon_id), None) if entry is not None else None
        if weapon is not None:
            attachments = self._attachments.get((op_id, weapon_id), [])
            self.weapon_detail.setText(
                f"{weapon.name} : {len(attachments)} accessoire(s) connu(s)" if attachments
                else f"{weapon.name} : aucun accessoire connu pour cet opérateur.")
        elif entry is not None:
            self.weapon_detail.setText("Aucune arme.")

    def _request(self, kind: str, signal) -> None:
        entity = self.selected_operator_id() if kind == "operator" else self.selected_weapon_id()
        if entity is not None:
            signal.emit(kind, entity)

    def _request_preset(self) -> None:
        op_id = self.selected_operator_id()
        if op_id is not None:
            self.new_preset_requested.emit(op_id)
