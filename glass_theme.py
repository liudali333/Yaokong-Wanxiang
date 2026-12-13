"""Translucent Qt surfaces over a soft, window-local colour field."""
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import QWidget


class GlassCanvas(QWidget):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor("#edf3ff"))
        w, h = self.width(), self.height()
        for x, y, radius, tint in (
            (.07, .12, .60, "#98ceff"),
            (.92, .04, .55, "#c6b7ff"),
            (.70, .93, .52, "#9ee6e9"),
            (.14, 1, .40, "#e7d6ff"),
        ):
            glow = QRadialGradient(w*x, h*y, max(w,h)*radius)
            color = QColor(tint)
            glow.setColorAt(0, color)
            color.setAlpha(0)
            glow.setColorAt(1, color)
            painter.fillRect(event.rect(), glow)
        painter.end()


APP_STYLE = """
QMainWindow,QDialog {background:#edf3fc;color:#152640;}
QTabWidget::pane,QScrollArea {border:0;background:transparent;}
QFrame#sidebar {background:rgba(255,255,255,125);border-right:1px solid rgba(255,255,255,220);}
QToolButton {border:0;color:#425778;font:13px 'Microsoft YaHei';}
QToolButton#navButton {background:transparent;border:1px solid transparent;border-radius:18px;padding:10px 0 2px;font-size:14px;}
QToolButton#navButton:hover {background:rgba(255,255,255,110);border-radius:18px;}
QToolButton#navButton:checked {background:rgba(255,255,255,205);border:1px solid white;color:#005eca;font-weight:700;}
QToolButton#windowMinimize {background:rgba(255,255,255,165);border-radius:15px;font-size:22px;}
QToolButton#windowMinimize:hover {background:white;}
QStatusBar {background:#f1f6ff;border-top:1px solid white;}
QStatusBar QLabel {color:#425778;font-size:12px;}
QStatusBar QFrame[frameShape="5"] {color:#c5d4e8;max-height:16px;}
QStatusBar::item {border:0;}
QLabel {color:#172841;font:13px 'Microsoft YaHei';background:transparent;}
QLabel#heading {font-size:26px;font-weight:700;}
QLabel#brand {color:#475e84;font-size:11px;font-weight:600;letter-spacing:1px;}
QLabel#section {font-size:14px;font-weight:700;color:#304666;}
QLabel#muted {font-size:12px;color:#526680;}
QLabel#cardTitle {font-size:16px;font-weight:700;}
QFrame#hero {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 rgba(22,55,111,236),stop:0.58 rgba(37,83,155,225),stop:1 rgba(72,66,157,220));border:1px solid rgba(255,255,255,190);border-radius:24px;min-height:112px;}
QLabel#heroSmall {color:#e5efff;}
QFrame#surface,QFrame#mapping {background:rgba(255,255,255,155);border:1px solid rgba(255,255,255,235);border-radius:21px;}
QFrame#mapping {border-radius:16px;}
QLabel#driverStatus {color:#465b78;font-size:12px;}
QLabel#driverStatus[installed="true"] {color:#007352;font-weight:700;}
QPushButton,QComboBox,QLineEdit {font:13px 'Microsoft YaHei';color:#1c385d;background:rgba(255,255,255,195);border:1px solid rgba(121,153,202,80);border-radius:14px;padding:6px 13px;min-height:28px;}
QPushButton:hover,QComboBox:hover {background:white;border-color:#77adf3;}
QPushButton:pressed {background:#cadeff;}
QPushButton#primary {background:#0569dc;color:white;border-color:#1979eb;font-weight:700;}
QPushButton#primary:hover {background:#0059c7;}
QPushButton#serviceStop {background:rgba(255,255,255,42);border-color:rgba(255,255,255,120);color:white;font-weight:700;}
QPushButton#serviceStop:hover {background:rgba(255,255,255,75);}
QPushButton#uninstall {color:#ae394c;}
QPushButton#keyname {background:rgba(205,227,255,180);color:#164378;font-size:12px;font-weight:700;padding:6px 1px;}
QPushButton#mappingAction {padding:3px 2px;min-height:25px;border-radius:10px;font-size:12px;}
QPushButton#mappingAction:hover,QPushButton#keyname:hover {background:#deedff;border-color:#589af2;}
QPushButton:disabled,QComboBox:disabled {color:#71839a;background:rgba(235,241,249,155);}
QComboBox QAbstractItemView,QMenu {background:#f8fbff;color:#162c48;selection-background-color:#d5e9ff;selection-color:#103d78;}
QMenu::item:selected {background:#d5e9ff;}
QTextEdit,QListWidget,QTableWidget {background:rgba(255,255,255,145);border:1px solid rgba(140,168,212,65);border-radius:13px;color:#243c59;padding:5px;selection-background-color:#cfe6ff;selection-color:#12395e;}
QScrollBar:vertical {background:transparent;width:10px;}
QScrollBar::handle:vertical {background:rgba(76,103,147,85);border-radius:5px;min-height:26px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
"""
