# Opens screenshots, selects an area and runs recognition in the background.
# Открывает снимки, выделяет область и запускает распознавание в фоне.

from concurrent.futures import ThreadPoolExecutor
from threading import Event

from PySide6.QtCore import Qt, QRect, QPoint, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPen, QPixmap, QPolygon
from PySide6.QtWidgets import QComboBox, QRubberBand, QSpinBox, QWidget

from .import_data import read_cards, read_quests
from .import_review import review_amulets, review_hive, review_quests
from .widgets import Button, Dialog, choice, label, layout, pick_file, row, scroll


WORKER = ThreadPoolExecutor(max_workers=1)


def pixels(image):
    import numpy as np
    rgb = image.convertToFormat(QImage.Format_RGB888)
    data = np.frombuffer(rgb.constBits(), np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
    return data[:, :rgb.width()*3].reshape(rgb.height(), rgb.width(), 3).copy()


def load_file(path):
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError("Cannot open image. Choose a PNG, JPEG or WebP file.")
    return image


def scan(image, kind, catalog, corners, stopped, extra=None):
    from .recognition import recognize, straighten
    if stopped.is_set():
        return
    if isinstance(image, str):
        image = load_file(image)
    if extra:
        other = load_file(extra)
        size = max(image.width(), other.width())
        height = max(image.height(), other.height())
        if size * height > 16000000:
            raise ValueError("Crop both cards before joining large screenshots.")
        joined = QImage(size*2, height, QImage.Format_RGB32)
        joined.fill(Qt.black)
        painter = QPainter(joined)
        painter.drawImage(0, 0, image)
        painter.drawImage(size, 0, other)
        painter.end()
        image = joined
    rgb = pixels(image)
    if corners:
        rgb = straighten(rgb, corners)
        image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
    return image, recognize(rgb, kind, catalog, stopped)


class AreaCapture(QWidget):
    captured = Signal(QImage)
    dismissed = Signal()

    def __init__(self, screen):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.SCREEN = screen
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self.BAND = QRubberBand(QRubberBand.Rectangle, self)
        self.START = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 65))
        painter.setPen(Qt.white)
        painter.drawText(self.rect().adjusted(20, 20, -20, -20), Qt.AlignTop | Qt.AlignHCenter,
                         "Drag to select an area   ·   Esc to cancel")
        painter.end()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def closeEvent(self, event):
        self.dismissed.emit()
        super().closeEvent(event)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            self.close()
            return
        self.START = event.position().toPoint()
        self.BAND.setGeometry(QRect(self.START, self.START))
        self.BAND.show()

    def mouseMoveEvent(self, event):
        if self.START is not None:
            self.BAND.setGeometry(QRect(self.START, event.position().toPoint()).normalized())

    def mouseReleaseEvent(self, event):
        if self.START is None:
            return
        box = QRect(self.START, event.position().toPoint()).normalized().intersected(self.rect())
        self.hide()
        if min(box.width(), box.height()) >= 24:
            def grab():
                image = self.SCREEN.grabWindow(0, box.x(), box.y(), box.width(), box.height()).toImage()
                image.setDevicePixelRatio(1)
                self.close()
                self.captured.emit(image)
            QTimer.singleShot(90, grab)
        else:
            self.close()


class Picture(QWidget):
    selected = Signal()

    def __init__(self, image):
        super().__init__()
        self.setMinimumSize(320, 220)
        self.setCursor(Qt.CrossCursor)
        self.load(image)

    def load(self, image):
        self.PIXMAP = QPixmap.fromImage(image)
        self.PIXMAP.setDevicePixelRatio(1)
        self.POINTS = []
        self.RECT = QRect()
        self.START = None
        self.BOXES = []
        self.PERSPECTIVE = False
        self.update()

    def target(self):
        size = self.PIXMAP.size().scaled(self.size(), Qt.KeepAspectRatio)
        return QRect((self.width()-size.width())//2, (self.height()-size.height())//2, size.width(), size.height())

    def source_point(self, pos):
        rect = self.target()
        x = (pos.x()-rect.x()) * self.PIXMAP.width() // max(1, rect.width())
        y = (pos.y()-rect.y()) * self.PIXMAP.height() // max(1, rect.height())
        return QPoint(min(max(0,x),self.PIXMAP.width()-1), min(max(0,y),self.PIXMAP.height()-1))

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        if not self.target().contains(pos) or event.button() != Qt.LeftButton:
            return
        p = self.source_point(pos)
        if self.PERSPECTIVE:
            self.POINTS.append(p)
            if len(self.POINTS) == 4:
                self.selected.emit()
        else:
            self.START = p
            self.RECT = QRect()
        self.update()

    def mouseMoveEvent(self, event):
        if self.START is not None:
            self.RECT = QRect(self.START, self.source_point(event.position().toPoint())).normalized()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.START is not None:
            self.mouseMoveEvent(event)
            self.START = None
            self.selected.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#08080A"))
        target = self.target()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(target, self.PIXMAP)
        p.translate(target.topLeft())
        p.scale(target.width()/self.PIXMAP.width(), target.height()/self.PIXMAP.height())
        pen = QPen(QColor("#f7b243"), 1)
        pen.setCosmetic(True)
        p.setPen(pen)
        for x,y,w,h in self.BOXES:
            p.drawPolygon(QPolygon([QPoint(x+int(dx*w), y+int(dy*h)) for dx,dy in
                                     ((0,.5),(.25,0),(.75,0),(1,.5),(.75,1),(.25,1))]))
        pen.setColor(QColor("#ff5a5a"))
        pen.setWidth(2)
        p.setPen(pen)
        if self.RECT.isValid():
            p.drawRect(self.RECT)
        for i, point in enumerate(self.POINTS):
            if i:
                p.drawLine(self.POINTS[i-1], point)
            p.drawEllipse(point, 4, 4)
        p.end()


class Screenshot(Dialog):
    def __init__(self, window, image):
        super().__init__(window, "Import Screenshot", 920)
        self.WINDOW = window
        self.STORE = window.STORE
        self.PROFILE = self.STORE.PROFILE
        self.EXPECTED = self.STORE.ID, self.STORE.VERSION
        self.PATH = image if isinstance(image, str) else None
        if self.PATH:
            image = QImage(1, 1, QImage.Format_RGB32)
            image.fill(Qt.black)
        self.ORIGINAL = self.IMAGE = image
        self.EXTRA = None
        self.JOB = self.CHANGES = None
        self.TIMER = QTimer(self)
        self.TIMER.timeout.connect(self.poll)
        self.finished.connect(self.cancel)
        controls = row(self.BOX)
        self.KIND = choice(["Auto", "Hive", "Quests", "Amulets"])
        controls.addWidget(self.KIND)
        self.TOOLS = []
        for title, action in (("Crop", self.crop), ("Rotate", self.rotate), ("Perspective", self.perspective),
                              ("Reset", lambda: self.restart(self.ORIGINAL))):
            button = Button(title, action)
            button.setEnabled(not self.PATH)
            controls.addWidget(button)
            self.TOOLS.append(button)
        controls.addStretch()
        self.REMAINING = label("", "muted")
        controls.addWidget(self.REMAINING)
        self.READ = Button("Recognize", self.run, True)
        controls.addWidget(self.READ)
        self.STOP = Button("Stop", self.cancel)
        controls.addWidget(self.STOP)
        self.KIND.activated.connect(self.run)
        main = row(self.BOX, 14)
        self.VIEW = Picture(image)
        self.VIEW.setEnabled(not self.PATH)
        self.VIEW.selected.connect(self.selection)
        main.addWidget(self.VIEW, 6)
        self.RIGHT = layout()
        main.addLayout(self.RIGHT, 5)
        self.STATUS = label("Drag across the image to select an area.", "muted", True)
        self.BOX.addWidget(self.STATUS)
        self.SAVE = self.actions("Review Changes", self.review)
        self.resize(min(1200, window.width()-30), min(760, window.height()-20))
        self.run()

    def clear(self):
        while self.RIGHT.count():
            item = self.RIGHT.takeAt(0).widget()
            if item:
                item.hide()
                item.deleteLater()
        self.CHANGES = None
        self.SAVE.setEnabled(False)
        self.ERROR.hide()

    def cancel(self):
        self.TIMER.stop()
        if self.JOB:
            self.STOPPED.set()
            self.JOB.cancel()
            self.JOB = None
            self.clear()
            self.EXTRA = None
        self.STOP.hide()
        self.READ.setEnabled(True)
        self.STATUS.setText("Recognition stopped. Adjust the image or try again.")

    def restart(self, image):
        self.IMAGE = image
        self.VIEW.load(image)
        self.run()

    def add_card(self):
        path = self.WINDOW.QUEUE[0] if self.WINDOW.QUEUE else pick_file(
            self, "Add Second Card", "Images (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.EXTRA = path
            self.run()

    def crop(self):
        rect = self.VIEW.RECT
        if min(rect.width(), rect.height()) < 24:
            self.STATUS.setText("Drag across the image to select a larger area first.")
            return
        self.restart(self.IMAGE.copy(rect))

    def rotate(self):
        from PySide6.QtGui import QTransform
        self.restart(self.IMAGE.transformed(QTransform().rotate(90)))

    def perspective(self):
        self.cancel()
        self.VIEW.load(self.IMAGE)
        self.VIEW.PERSPECTIVE = True
        self.STATUS.setText("Click the four corners clockwise, starting at the top left.")

    def selection(self):
        if len(self.VIEW.POINTS) == 4:
            self.run()
        elif not self.VIEW.PERSPECTIVE:
            self.STATUS.setText("Click Crop to recognize the selected area.")

    def run(self):
        self.cancel()
        self.clear()
        corners = [(p.x(), p.y()) for p in self.VIEW.POINTS]
        if len(corners) != 4:
            corners = []
        self.VIEW.load(self.IMAGE)
        self.STOPPED = Event()
        self.JOB = WORKER.submit(scan, self.PATH or self.IMAGE, self.KIND.currentText(),
                                 self.STORE.CATALOG, corners, self.STOPPED, self.EXTRA)
        self.RIGHT.addWidget(label("Reading screenshot locally…", "heading", True))
        self.STOP.show()
        self.READ.setEnabled(False)
        self.STATUS.setText("You can stop recognition or select another area. Images stay in memory.")
        self.TIMER.start(75)

    def poll(self):
        if not self.JOB or not self.JOB.done():
            return
        job = self.JOB
        self.JOB = None
        self.TIMER.stop()
        self.STOP.hide()
        self.READ.setEnabled(True)
        self.clear()
        if self.EXPECTED != (self.STORE.ID, self.STORE.VERSION):
            self.STATUS.setText("The profile changed. Open the screenshot again.")
            return
        try:
            self.IMAGE, result = job.result()
        except ValueError as error:
            self.EXTRA = None
            self.STATUS.setText(str(error) if str(error).startswith(("Select four corners", "Cannot open image", "Crop both"))
                                else "Check the image and try again.")
            return
        except Exception as error:
            self.STATUS.setText(f"Recognition failed ({type(error).__name__}). Check the local OCR files or try a smaller area.")
            return
        if self.PATH or self.EXTRA:
            self.ORIGINAL = self.IMAGE
            if self.EXTRA and self.WINDOW.QUEUE:
                self.WINDOW.QUEUE.pop(0)
            self.PATH = self.EXTRA = None
            self.VIEW.setEnabled(True)
            for button in self.TOOLS:
                button.setEnabled(True)
        self.VIEW.load(self.IMAGE)
        count = len(self.WINDOW.QUEUE)
        self.REMAINING.setText(f"{count} more" if count else "")
        self.STATUS.setText("Check the values before saving. Drag to select an area and use Crop to read it again.")
        catalog = self.STORE.CATALOG
        if not result.kind:
            text = " ".join(l.text for l in result.lines)
            warning = "Unsupported screenshot language" if any(c.isalpha() and not c.isascii() for c in text) else "Choose Hive, Quests or Amulets to try again."
            self.RIGHT.addWidget(label(warning, "gold", True))
            self.RIGHT.addWidget(label(text[:400], "muted", True))
            return
        self.KIND.setCurrentText(result.kind)
        if result.kind == "Hive":
            items = result.hives
            if not items:
                self.RIGHT.addWidget(label("No hive grid found. Crop around one hive or adjust the perspective.", "gold", True))
                return
            names = [f"Hive {i} · {len(h)} cells" for i,h in enumerate(items, 1)]
            editor = review_hive
        elif result.kind == "Quests":
            items = [read_quests(result.lines, catalog)]
            names = ["Quest progress"]
            editor = review_quests
        else:
            items = [read_cards(result.lines, self.IMAGE.width(), catalog)]
            names = ["Amulet comparison"]
            editor = review_amulets
        select = choice(names)
        self.RIGHT.addWidget(select)
        select.setVisible(len(items) > 1)
        def display(index):
            self.ERROR.hide()
            if self.RIGHT.count() > 1:
                old = self.RIGHT.takeAt(1).widget()
                old.hide()
                old.deleteLater()
            box = scroll(self.RIGHT)
            if result.kind == "Hive":
                self.VIEW.BOXES = [g.box for g in items[index] if g.box]
                self.VIEW.update()
            self.CHANGES = editor(self, box, items[index])
            for field in box.parentWidget().findChildren(QWidget):
                if isinstance(field, (QComboBox, QSpinBox)):
                    field.installEventFilter(self)
            box.addStretch()
            self.SAVE.setEnabled(True)
        select.currentIndexChanged.connect(display)
        display(0)

    def submit(self, save):
        if not self.CHANGES:
            return
        try:
            save()
        except ValueError as error:
            self.ERROR.setText(str(error)[:220])
            self.ERROR.show()

    def review(self):
        if self.EXPECTED != (self.STORE.ID, self.STORE.VERSION):
            raise ValueError("The profile changed. Open the screenshot again.")
        updates, lines = self.CHANGES()
        if all(getattr(self.PROFILE, key) == value for key, value in updates.items()):
            raise ValueError("No changes to save. Check the selected items and saved details.")
        dialog = Dialog(self, "Review Changes", 560)
        box = scroll(dialog.BOX)
        for text in lines:
            box.addWidget(label(text, "", True))
        box.addStretch()
        def save():
            if self.EXPECTED != (self.STORE.ID, self.STORE.VERSION):
                raise ValueError("The profile changed. Open the screenshot again.")
            page = {"hive": 0, "quests": 1, "amulets": 3}[next(iter(updates))]
            self.WINDOW.PAGE = page
            self.WINDOW.HIGHLIGHTS = []
            self.WINDOW.change(**updates)
            self.WINDOW.UNDO_IMPORT = self.STORE.ID, self.STORE.VERSION, self.PROFILE
            self.WINDOW.render()
        dialog.actions("Save Changes", save)
        dialog.resize(560, 430)
        if dialog.exec():
            self.accept()
