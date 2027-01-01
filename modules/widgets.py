# Defines the buttons, menus and dialogs used throughout the app.
# Задаёт вид и поведение кнопок, меню и окон приложения.
import re
from functools import lru_cache

from PySide6.QtCore import Qt, QEvent, QVariantAnimation, QLocale, QRectF, QDir
from PySide6.QtGui import QColor, QFontDatabase, QFontMetricsF, QPixmap, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QVBoxLayout, QWidget, QFileDialog
)

from .models import BUNDLED, IMAGES, LOCAL_ASSETS, ROOT


STYLE = """
QWidget { color: #EBEBEE; font: 14px "Segoe UI"; }
QWidget#window, QScrollArea, QScrollArea > QWidget > QWidget { background: #08080A; }
QFrame#side { background: #0C0C0E; border-right: 1px solid #2C2C32; }
QFrame#box, QDialog { background: #111114; border: 1px solid #2C2C32; }
QLabel { background: transparent; }
QLabel#title { font-size: 26px; }
QLabel#brand { font-size: 21px; }
QLabel#heading { font-size: 17px; }
QLabel#muted { color: #a1a1aa; }
QLabel#gold { color: #f7b243; }
QLabel#error { color: #fc8686; }
QLineEdit, QComboBox, QSpinBox, QDateEdit, QPlainTextEdit, QListView, QTreeView,
QHeaderView::section, QToolButton, QPushButton {
    border: 1px solid #2c2c32; background: #18181C; padding: 6px 9px;
    selection-background-color: #70171a; selection-color: #ffffff;
}
QComboBox, QSpinBox, QDateEdit { padding-right: 24px; }
QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button, QDateEdit::up-button, QDateEdit::down-button {
    subcontrol-origin: padding; border: none; background: transparent; width: 22px;
}
QComboBox::drop-down:hover, QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDateEdit::up-button:hover, QDateEdit::down-button:hover { background: #381012; }
QComboBox::down-arrow, QSpinBox::down-arrow, QDateEdit::down-arrow { image: url(hiveui:down.svg); }
QSpinBox::up-arrow, QDateEdit::up-arrow { image: url(hiveui:up.svg); }
QComboBox QLineEdit { border: none; }
QComboBox QAbstractItemView { background: #18181c; outline: none; }
QComboBox QAbstractItemView::item { min-height: 25px; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus,
QPushButton:hover, QToolButton:hover { border-color: #dc2626; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #55555e; background: #18181c; }
QCheckBox::indicator:checked { background: #dc2626; border: 1px solid #dc2626; }
QScrollArea, QGraphicsView { border: none; }
QScrollBar:vertical { background: #101014; width: 9px; }
QScrollBar::handle:vertical { background: #38383f; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #18181c; color: #ebebee; border: 1px solid #38383e; padding: 4px; }
"""


@lru_cache
def app_style():
    QDir.setSearchPaths("hiveui", [str(ROOT / "assets" / "ui")])
    if QFontDatabase.addApplicationFont(str(LOCAL_ASSETS / "fonts" / "Outfit.ttf")) < 0:
        return STYLE
    return STYLE + """
QWidget { font: 15px "Outfit", "Segoe UI"; }
QLabel#title, QLabel#brand, QLabel#heading { font-weight: 500; }
"""


def soft_breaks(text):
    def split(match):
        word = match.group()
        return "\u200b".join(word[i:i + 12] for i in range(0, len(word), 12))
    return re.sub(r"\S{24,}", split, text)


def label(text, role="", wrap=False):
    item = QLabel()
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(role)
    item.setText(soft_breaks(str(text)) if wrap else str(text))
    item.setWordWrap(wrap)
    return item


def layout(parent=None, horizontal=False, margin=0, gap=10):
    box = QHBoxLayout(parent) if horizontal else QVBoxLayout(parent)
    box.setContentsMargins(margin, margin, margin, margin)
    box.setSpacing(gap)
    return box


def row(parent, gap=10):
    line = layout(horizontal=True, gap=gap)
    parent.addLayout(line)
    return line


def panel(parent, heading="", stretch=0):
    frame = QFrame()
    frame.setObjectName("box")
    parent.addWidget(frame, stretch)
    box = layout(frame, margin=17, gap=12)
    if heading:
        box.addWidget(label(heading, "heading"))
    return box


def scroll(parent):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    content = QWidget()
    area.setWidget(content)
    parent.addWidget(area, 1)
    return layout(content, gap=14)


def choice(values, current=None):
    combo = QComboBox()
    combo.addItems(list(values))
    if current is not None:
        combo.setCurrentText(current)
    combo.setMaxVisibleItems(14)
    return combo


def form(parent):
    grid = QFormLayout()
    grid.setVerticalSpacing(10)
    grid.setHorizontalSpacing(16)
    grid.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    parent.addLayout(grid)
    return grid


@lru_cache(maxsize=46)
def load_picture(file):
    return QPixmap(str(IMAGES / file))


def picture(bee, catalog=BUNDLED):
    return load_picture(catalog.bees[bee].file)


def portrait(bee, width=104, height=76, catalog=BUNDLED):
    item = label("")
    pix = picture(bee, catalog)
    if not pix.isNull():
        item.setPixmap(pix.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    else:
        item.setText(catalog.bees[bee].name)
    item.setAlignment(Qt.AlignCenter)
    return item


def mix(start, end, value):
    a, b = QColor(start), QColor(end)
    return QColor.fromRgbF(*(x + (y - x) * value for x, y in zip(a.getRgbF(), b.getRgbF())))


class Button(QPushButton):
    def __init__(self, text, callback, active=False, nav=False):
        super().__init__(text)
        self.NAV = nav
        self.ACTIVE = active
        self.HOVER = 0
        self.setMinimumHeight(42 if nav else 34)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoDefault(False)
        self.clicked.connect(lambda: callback())
        self.ANIMATION = QVariantAnimation(self)
        self.ANIMATION.setDuration(120)
        self.ANIMATION.valueChanged.connect(self.shade)

    def shade(self, value):
        self.HOVER = value
        self.update()

    def fade(self, end):
        self.ANIMATION.stop()
        self.ANIMATION.setStartValue(float(self.HOVER))
        self.ANIMATION.setEndValue(end)
        self.ANIMATION.start()

    def enterEvent(self, event):
        self.fade(1.0)

    def leaveEvent(self, event):
        self.fade(0.0)

    def paintEvent(self, event):
        painter = QPainter(self)
        base = "#0c0c0e" if self.NAV else "#18181c"
        border = base if self.NAV else "#2c2c32"
        bg = mix("#381012" if self.ACTIVE else base, "#4a1518" if self.ACTIVE else "#251719", self.HOVER)
        edge = mix(border, "#dc2626", 1 if self.ACTIVE or self.hasFocus() else self.HOVER)
        pixel = 1 / self.devicePixelRatioF()
        painter.fillRect(self.rect(), edge)
        painter.fillRect(QRectF(self.rect()).adjusted(pixel, pixel, -pixel, -pixel), bg)
        ink = "#a1a1aa" if self.NAV and not self.ACTIVE and not self.HOVER else "#ebebee"
        font = self.font()
        metrics = QFontMetricsF(font)
        x = 12 if self.NAV else (self.width() - metrics.horizontalAdvance(self.text())) / 2
        y = (self.height() + metrics.ascent() - metrics.descent()) / 2
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        path.addText(x, y, font, self.text())
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillPath(path, QColor(ink if self.isEnabled() else "#777780"))
        painter.end()

    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(self.fontMetrics().horizontalAdvance(self.text()) + 28)
        return size


class Dialog(QDialog):
    def __init__(self, parent, title, width=440):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.BOX = layout(self, margin=20, gap=15)
        bar = row(self.BOX)
        bar.addWidget(label(title, "heading"), 1)
        bar.addWidget(Button("×", self.reject))
        self.ERROR = label("", "error", True)
        self.ERROR.hide()

    def eventFilter(self, obj, event):
        # Let the list scroll without changing the value under the cursor.
        if event.type() == QEvent.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event):
        if event.position().y() < 57 and self.windowHandle():
            self.windowHandle().startSystemMove()

    def actions(self, name, save, cancel="Cancel"):
        self.BOX.addWidget(self.ERROR)
        buttons = row(self.BOX)
        buttons.addStretch()
        if cancel:
            buttons.addWidget(Button(cancel, self.reject))
        action = Button(name, lambda: self.submit(save), True)
        buttons.addWidget(action)
        return action

    def submit(self, save):
        try:
            save()
        except (ValueError, OSError) as error:
            self.ERROR.setText(soft_breaks(str(error)[:250]))
            self.ERROR.show()
            self.adjustSize()
            return
        self.accept()


def message(parent, title, text, confirm=None):
    dialog = Dialog(parent, title)
    dialog.BOX.addWidget(label(text, "", True))
    dialog.actions(confirm or "OK", lambda: None, "Cancel" if confirm else None)
    return dialog.exec() == QDialog.Accepted


def pick_file(parent, title, pattern, saving=False, filename="", multiple=False):
    dialog = QFileDialog(parent, title, "", pattern)
    dialog.setOption(QFileDialog.DontUseNativeDialog)
    dialog.setLocale(QLocale(QLocale.English))
    if saving:
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setDefaultSuffix("json")
        dialog.selectFile(filename)
    else:
        dialog.setFileMode(QFileDialog.ExistingFiles if multiple else QFileDialog.ExistingFile)
    if dialog.exec():
        return dialog.selectedFiles() if multiple else dialog.selectedFiles()[0]
