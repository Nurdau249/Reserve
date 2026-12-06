"""Native Qt widgets and vector icons for Reservo."""
from pathlib import Path
from PySide6.QtCore import Qt, QByteArray, QRectF, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap, QLinearGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QPushButton, QWidget, QVBoxLayout, QHBoxLayout

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'assets'
GREEN = '#214b3b'
PATHS = {
 'database': '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
 'home': '<circle cx="12" cy="12" r="9"/><path d="m16 8-3 5-5 3 3-5z"/>',
 'heart': '<path d="M20 4c-3-3-7-1-8 1-1-2-5-4-8-1-6 6 8 16 8 16S26 10 20 4z"/>',
 'calendar': '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18M7 15h3m4 0h3"/>',
 'user': '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',
 'search': '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
 'map': '<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="2.5"/>',
 'clock': '<circle cx="12" cy="12" r="9"/><path d="M12 7v6l4 2"/>',
 'refresh': '<path d="M20 10a8 8 0 0 0-14-5L3 8m0-5v5h5M4 14a8 8 0 0 0 14 5l3-3m0 5v-5h-5"/>',
 'arrow': '<path d="M5 12h14m-5-5 5 5-5 5"/>',
 'check': '<path d="m4 12 5 5L20 6"/>',
 'help': '<circle cx="12" cy="12" r="9"/><path d="M9 8a3 3 0 1 1 4 3c-1 .5-1 1-1 3m0 3h.01"/>',
 'logout': '<path d="M10 3H4v18h6m4-14 5 5-5 5m-6-5h11"/>',
 'star': '<path d="m12 3 3 6 6 1-4.5 4.5 1 6.5-5.5-3-5.5 3 1-6.5L3 10l6-1z"/>',
 'download': '<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
 'close': '<path d="m5 5 14 14M5 19 19 5"/>',
 'leaf': '<path d="M20 3C6 2 1 8 5 16s17 3 15-13zM5 20l10-12"/>',
}


def icon(name: str, color: str = GREEN, size: int = 20) -> QIcon:
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{PATHS.get(name, PATHS["home"])}</svg>'
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def text(value: str, kind: str = '', wrap: bool = True) -> QLabel:
    label = QLabel(str(value))
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(wrap)
    label.setObjectName(kind)
    return label


def button(title: str, action=None, kind: str = '', symbol: str = '') -> QPushButton:
    result = QPushButton(title)
    result.setObjectName(kind)
    result.setCursor(Qt.PointingHandCursor)
    if symbol:
        result.setIcon(icon(symbol, '#ffffff' if kind == 'primary' else GREEN))
        result.setIconSize(QSize(18, 18))
    if action:
        result.clicked.connect(lambda checked=False: action())
    return result


def line(*widgets) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(12)
    for widget in widgets:
        layout.addWidget(widget)
    return layout


class Photo(QWidget):
    def __init__(self, filename: str, height: int = 160, hero: bool = False):
        super().__init__()
        self.pixmap = QPixmap(str(ASSETS / Path(filename).name))
        self.hero = hero
        self.setFixedHeight(height)
        self.setMinimumWidth(0)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 12, 12)
        painter.setClipPath(clip)
        painter.fillRect(self.rect(), QColor(GREEN))
        if not self.pixmap.isNull():
            pixmap = self.pixmap.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            painter.drawPixmap((self.width()-pixmap.width())//2, (self.height()-pixmap.height())//2, pixmap)
        if self.hero:
            gradient = QLinearGradient(0, 0, self.width(), 0)
            gradient.setColorAt(0, QColor('#143c2d'))
            gradient.setColorAt(.37, QColor('#ee143c2d'))
            gradient.setColorAt(1, QColor('#30143c2d'))
            painter.fillRect(self.rect(), gradient)


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())
