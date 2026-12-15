"""Widgets réutilisables."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QWidget

from ..domain.models import DATA_STATUS_LABELS, CompatibleAttachment

ORIGIN_HINTS = {"catalog": "Catalogue sourcé", "user": "Validé par toi"}


class AttachmentField(QComboBox):
    """Champ d'accessoire : saisie libre, avec les accessoires connus pour l'opérateur + arme en suggestion.

    Expose la même interface qu'un QLineEdit (text, setText, clear) ; set_suggestions remplace la liste
    sans toucher au texte saisi.
    """

    def __init__(self, placeholder: str, max_length: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.lineEdit().setMaxLength(max_length)
        self.lineEdit().setPlaceholderText(placeholder)
        self.lineEdit().setClearButtonEnabled(True)
        self.completer().setCaseSensitivity(Qt.CaseInsensitive)
        self.completer().setFilterMode(Qt.MatchContains)

    def text(self) -> str:
        return self.currentText()

    def setText(self, text: str) -> None:  # noqa: N802 — même nom que QLineEdit
        self.setEditText(text)

    def clear(self) -> None:
        self.setEditText("")

    def set_suggestions(self, items: list[CompatibleAttachment], icons: dict[int, QIcon] | None = None) -> None:
        text = self.currentText()
        self.blockSignals(True)
        QComboBox.clear(self)
        self.setIconSize(QSize(28, 28))
        for item in items:
            icon = (icons or {}).get(item.id)
            if icon is not None:
                self.addItem(icon, item.name, item.id)
            else:
                self.addItem(item.name, item.id)
            origin = ORIGIN_HINTS.get(item.origin, item.origin)
            status = DATA_STATUS_LABELS.get(item.data_status, item.data_status)
            hint = origin if item.origin == "user" else f"{origin} — {status}"
            self.setItemData(self.count() - 1, hint, Qt.ToolTipRole)
        self.setEditText(text)
        self.blockSignals(False)

    def suggestion_names(self) -> list[str]:
        return [self.itemText(i) for i in range(self.count())]
