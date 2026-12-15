"""Thème Midnight / accent bleu électrique (repris de la V0.2, complété)."""

STYLE = """
QMainWindow,QWidget {background:#0d1422;color:#e8eef9;font-family:Segoe UI;font-size:10pt;}
QFrame#panel {background:#151f31;border:1px solid #263650;border-radius:12px;}
QLabel {background:transparent;}
QScrollArea#formScroll, QWidget#formHost {background:transparent;}
QScrollBar:vertical {background:#111b2b;width:10px;border-radius:5px;}
QScrollBar::handle:vertical {background:#30415d;border-radius:5px;min-height:24px;}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
QLabel#muted {color:#91a2bc;}
QLabel#eyebrow {color:#6e9cff;font-size:9pt;font-weight:700;letter-spacing:1px;}
QLabel#title {font-size:17pt;font-weight:700;}
QLabel#warning {background:#3a2a17;border:1px solid #7a5a26;border-radius:7px;padding:8px;color:#ffd48a;}
QLabel#empty {color:#91a2bc;padding:18px;}
QLabel#meta {color:#7f90aa;font-size:9pt;}
QLabel#imagePreview {background:#0d1524;border:1px solid #304766;border-radius:10px;}
QPushButton {background:#243550;border:1px solid #304766;border-radius:7px;padding:9px 13px;color:#edf3ff;}
QPushButton:hover {background:#30496d;}
QPushButton:disabled {background:#1a263a;color:#5d6e88;border-color:#243550;}
QPushButton#primary {background:#3979ed;border:1px solid #5790ff;font-weight:700;}
QPushButton#primary:hover {background:#4b88f5;}
QPushButton#danger {background:#482a39;border:1px solid #704056;}
QPushButton#link {background:transparent;border:none;color:#6e9cff;padding:4px;}
QPushButton#link:disabled {color:#45556f;}
QPushButton#toggle {padding:8px 12px;}
QPushButton#toggle:checked {background:#2b5fba;border:1px solid #5790ff;}
QPushButton#star {background:transparent;border:1px solid #304766;padding:6px 11px;color:#a9b8cf;}
QPushButton#star:hover {border-color:#5790ff;color:#edf3ff;}
QPushButton#star:checked {color:#ffd48a;border-color:#8a6d2e;background:#2a2618;}
QPushButton#star:disabled {color:#45556f;border-color:#243550;}
QLineEdit,QComboBox,QTextEdit,QListWidget,QTreeWidget {background:#0e1828;border:1px solid #30415d;border-radius:7px;padding:8px;selection-background-color:#3979ed;}
QLineEdit:focus,QComboBox:focus,QTextEdit:focus {border:1px solid #3979ed;}
QComboBox QAbstractItemView {background:#152238;selection-background-color:#3979ed;}
QComboBox QLineEdit {background:transparent;border:none;padding:0;}
QCheckBox {color:#a9b8cf;spacing:8px;background:transparent;}
QCheckBox::indicator {width:15px;height:15px;border:1px solid #30415d;border-radius:4px;background:#0e1828;}
QCheckBox::indicator:checked {background:#3979ed;border:1px solid #3979ed;}
QMenu {background:#152238;border:1px solid #30415d;color:#e8eef8;padding:4px;}
QMenu::item {padding:6px 18px;border-radius:4px;}
QMenu::item:selected {background:#3979ed;}
QListWidget::item {padding:7px 4px;border-bottom:1px solid #1b2840;}
QListWidget::item:selected {background:#2b5fba;color:white;border-radius:5px;}
QTreeWidget::item {padding:4px;}
QTreeWidget::item:selected {background:#2b5fba;}
QHeaderView::section {background:#152238;color:#9eafc9;border:none;padding:6px;}
QTabWidget::pane {border:1px solid #263650;border-radius:10px;background:#111b2b;}
QTabBar::tab {background:#152238;color:#9eafc9;padding:11px 20px;margin-right:5px;border-radius:7px;}
QTabBar::tab:selected {background:#2b5fba;color:white;}
QListWidget#cardGrid {background:#0f1828;padding:6px;}
QListWidget#cardGrid::item {background:#151f31;border:1px solid #263650;border-radius:10px;padding:6px 2px;color:#e8eef9;}
QListWidget#cardGrid::item:hover {border:1px solid #3e5a85;background:#18243a;}
QListWidget#cardGrid::item:selected {border:1px solid #5790ff;background:#1b2d4d;color:white;}
QFrame#cardDetail {background:#111b2b;border:1px solid #263650;border-radius:12px;}
QLabel#cardImage {background:#0d1524;border:1px solid #304766;border-radius:12px;}
QPushButton#segment {padding:7px 14px;}
QPushButton#segment:checked {background:#2b5fba;border:1px solid #5790ff;color:white;}
QPlainTextEdit#report {background:#0e1828;border:1px solid #30415d;border-radius:7px;padding:6px;color:#cfd9ea;}
QTableWidget {background:#0e1828;border:1px solid #30415d;border-radius:7px;gridline-color:#1b2840;}
"""
