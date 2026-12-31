# Opens the main window and switches between pages and profiles.
# Открывает главное окно и переключает разделы и профили.
import os
import sqlite3
import sys
from pathlib import Path
from typing import get_args

from pydantic import ValidationError
from PySide6.QtCore import Qt, QLocale, QSettings, QTimer
from PySide6.QtGui import QCursor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QKeySequenceEdit, QLineEdit, QSpinBox, QWidget, QComboBox

from .amulets import render_amulets
from .hive import quest_warning, render_hive
from .catalog_dialog import game_data
from .combos import render_combo
from .matches import layouts, quest_conflicts
from .models import Goal, Profile
from .quests import render_quests
from .screenshots import AreaCapture, Screenshot
from .stats import render_stats
from .storage import Store
from .widgets import Button, Dialog, app_style, choice, form, label, layout, message, pick_file, row


PAGES = ("Hive Analyzer", "Smart Quest Assistant", "Hive Combo Helper", "Amulet Analyzer", "Stats")


class Window(QWidget):
    def __init__(self, store):
        super().__init__()
        self.STORE = store
        self.setWindowTitle("HiveMind")
        self.setObjectName("window")
        self.setMinimumSize(1080, 640)
        size = self.screen().availableGeometry()
        self.resize(min(1280, size.width() - 16), min(720, size.height() - 44))
        self.setAcceptDrops(True)
        self.BOX = layout(self, horizontal=True, gap=0)
        self.REFERENCE = None
        self.CAPTURE = None
        self.SETTINGS = QSettings("HiveMind", "HiveMind")
        self.CAPTURE_KEY = QShortcut(QKeySequence(self.SETTINGS.value("capture", "Ctrl+Shift+S")), self)
        self.CAPTURE_KEY.activated.connect(self.capture)
        self.reset()
        QShortcut(QKeySequence.Paste, self, activated=self.paste_image)

    def reset(self):
        self.UNDO_IMPORT = None
        self.QUEUE = []
        self.PAGE = self.INDEX = 0
        combos = self.STORE.CATALOG.combos
        self.COMBO = "bubblegum-grenades" if "bubblegum-grenades" in combos else next(iter(combos))
        self.COMBO_POSITIONS = None
        self.QUEST_LINK = None
        self.HIGHLIGHTS = []
        self.PERIOD = "Today"
        if self.REFERENCE:
            self.REFERENCE.close()
            self.REFERENCE = None
        self.render()

    def open_page(self, index, linked=False):
        if not linked:
            self.HIGHLIGHTS = []
        if index != 1 and not linked and index != 2:
            self.QUEST_LINK = None
        self.PAGE = index
        self.render()

    def switch_profile(self, key):
        self.STORE.load(key)
        self.reset()

    def change(self, *, discard=False, **changes):
        profile = self.STORE.PROFILE.model_copy(update=changes)
        step = None
        if changes and changes.keys() <= {"amulets", "equipped_amulets", "priority", "goal"}:
            plan, stale = self.STORE.plan()
            if plan and not stale:
                step = (plan, plan)
        self.STORE.save(profile, discard=discard, step=step)
        self.render()

    def refresh_highlights(self, hive):
        if not self.HIGHLIGHTS:
            return
        if self.COMBO_POSITIONS is None:
            self.HIGHLIGHTS = []
            return
        options = layouts(hive, self.STORE.CATALOG.combos[self.COMBO])
        if not any(p.positions == self.COMBO_POSITIONS for p in options):
            self.COMBO_POSITIONS = options[0].positions if options else None
        self.HIGHLIGHTS = list(self.COMBO_POSITIONS or ())

    def save_hive(self, updated, *, discard=False):
        profile = self.STORE.PROFILE
        combos = profile.checked_combos(updated, self.STORE.CATALOG)
        warnings = quest_conflicts(profile, self.STORE.CATALOG, updated)
        if warnings and not quest_warning(self, self.STORE, warnings, "Save Anyway"):
            self.render()
            return False
        self.refresh_highlights(updated)
        self.change(discard=discard, hive=updated, combos=combos)
        return True

    def render(self):
        if self.BOX.count():
            old = self.BOX.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        page = QWidget()
        self.BOX.addWidget(page)
        body = layout(page, horizontal=True, gap=0)
        menu = QFrame()
        menu.setObjectName("side")
        menu.setFixedWidth(244)
        body.addWidget(menu)
        sidebar = layout(menu, margin=14, gap=9)
        sidebar.addWidget(label("  HiveMind", "brand"))
        sidebar.addSpacing(15)
        profile = self.STORE.PROFILE
        for i, title in enumerate(PAGES):
            if i == 1:
                title += f"     {sum(q.active(profile.combos) for q in profile.quests)}"
            sidebar.addWidget(Button(title, lambda p=i: self.open_page(p), self.PAGE == i, True))
        sidebar.addStretch()
        sidebar.addWidget(Button("Settings", self.settings, nav=True))
        main = layout(margin=22, gap=14)
        body.addLayout(main, 1)
        header = row(main)
        header.addWidget(label(PAGES[self.PAGE], "title"), 1)
        if self.UNDO_IMPORT and self.UNDO_IMPORT[:2] == (self.STORE.ID, self.STORE.VERSION):
            header.addWidget(Button("Undo Import", self.undo_import))
        capture = Button("Capture Area", self.capture)
        capture.setToolTip(self.CAPTURE_KEY.key().toString())
        header.addWidget(capture)
        header.addWidget(Button("Add Screenshot", self.pick_image))
        bar = row(main, 9)
        profiles = QComboBox()
        for key, name in self.STORE.profiles():
            profiles.addItem(name, key)
        profiles.setCurrentIndex(profiles.findData(self.STORE.ID))
        profiles.setFixedWidth(163)
        profiles.activated.connect(lambda i: self.switch_profile(profiles.itemData(i)))
        goal = choice(get_args(Goal), profile.goal)
        goal.activated.connect(lambda: self.change(goal=goal.currentText()))
        for title, item in (("Profile", profiles), ("Goal", goal)):
            bar.addWidget(label(title, "muted"))
            bar.addWidget(item)
            bar.addSpacing(7)
        bar.addStretch()
        section = layout(gap=14)
        main.addLayout(section, 1)
        (render_hive, render_quests, render_combo, render_amulets, render_stats)[self.PAGE](self, section)
        page.show()

    def settings(self):
        dialog = Dialog(self, "Settings")
        profile = self.STORE.PROFILE
        grid = form(dialog.BOX)
        name = QLineEdit(profile.name)
        grid.addRow("Profile name", name)
        stock = QSpinBox()
        stock.setRange(-1, 99999)
        stock.setSpecialValueText("Unknown")
        stock.setValue(-1 if profile.swappers is None else profile.swappers)
        grid.addRow("Slot-Swapper stock", stock)
        shortcut = QKeySequenceEdit(self.CAPTURE_KEY.key())
        shortcut.setMaximumSequenceLength(1)
        grid.addRow("Capture shortcut", shortcut)
        grid.addRow("Language", label("English"))
        grid.addRow("Catalog", label(f"{len(self.STORE.CATALOG.combos)} reported layouts"))

        def manage_data():
            if game_data(dialog, self.STORE):
                dialog.accept()
                combos = self.STORE.CATALOG.combos
                if self.COMBO not in combos:
                    self.COMBO = next(iter(combos))
                    self.COMBO_POSITIONS = None
                    self.HIGHLIGHTS = []
                else:
                    self.refresh_highlights(self.STORE.PROFILE.hive)
                self.render()

        dialog.BOX.addWidget(Button("Game Data", manage_data))

        def create():
            child = Dialog(dialog, "New Profile")
            new_name = QLineEdit()
            new_name.setPlaceholderText("Profile name")
            child.BOX.addWidget(new_name)
            def save():
                self.STORE.create(Profile(name=new_name.text()))
                self.reset()
            child.actions("Create Profile", save)
            if child.exec():
                dialog.accept()

        dialog.BOX.addWidget(Button("New Profile", create))
        def save():
            key = shortcut.keySequence()
            if key.isEmpty() or key.matches(QKeySequence("Ctrl+V")) == QKeySequence.ExactMatch:
                raise ValueError("Choose another shortcut, for example Ctrl+Shift+S.")
            self.CAPTURE_KEY.setKey(key)
            self.SETTINGS.setValue("capture", key.toString())
            self.change(name=name.text(), swappers=None if stock.value() == -1 else stock.value())
        dialog.actions("Save Settings", save)
        dialog.exec()

    def pick_image(self):
        files = pick_file(self, "Add Screenshot", "Images (*.png *.jpg *.jpeg *.webp)", multiple=True)
        if files:
            self.open_images(files)

    def open_images(self, files):
        if self.REFERENCE:
            self.REFERENCE.close()
        self.QUEUE = list(files[1:])
        self.read_image(files[0])

    def capture(self):
        if self.CAPTURE and self.CAPTURE.isVisible():
            return
        self.CAPTURE = AreaCapture(QApplication.screenAt(QCursor.pos()) or self.screen())
        self.CAPTURE.captured.connect(self.show_image)
        self.CAPTURE.dismissed.connect(self.show)
        self.hide()
        self.CAPTURE.show()
        self.CAPTURE.activateWindow()

    def undo_import(self):
        if self.UNDO_IMPORT and self.UNDO_IMPORT[:2] == (self.STORE.ID, self.STORE.VERSION):
            if message(self, "Undo Import", "Restore the profile from before the last import?", "Undo Import"):
                self.STORE.save(self.UNDO_IMPORT[2])
                self.UNDO_IMPORT = None
                self.HIGHLIGHTS = []
                self.render()

    def read_image(self, path):
        self.show_image(str(path))

    def paste_image(self):
        image = QApplication.clipboard().image()
        if not image.isNull():
            self.show_image(image)

    def dragEnterEvent(self, event):
        if event.mimeData().hasImage() or any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.open_images(paths)
        elif event.mimeData().hasImage():
            self.show_image(event.mimeData().imageData())
        else:
            return
        event.acceptProposedAction()

    def show_image(self, image):
        if not isinstance(image, str) and image.isNull():
            message(self, "Add Screenshot", "Cannot open image. Choose a PNG, JPEG or WebP file.")
            return
        if self.REFERENCE:
            self.REFERENCE.close()
        dialog = Screenshot(self, image)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        def finished(result):
            if self.REFERENCE is dialog:
                self.REFERENCE = None
            if result and self.QUEUE:
                QTimer.singleShot(0, self.next_image)
            else:
                self.QUEUE = []
        dialog.finished.connect(finished)
        self.REFERENCE = dialog
        if self.QUEUE:
            dialog.setWindowTitle(f"Import Screenshot · {len(self.QUEUE)+1} remaining")
        dialog.show()

    def next_image(self):
        if self.QUEUE and not self.REFERENCE:
            self.read_image(self.QUEUE.pop(0))


def explain(error):
    if isinstance(error, ValidationError):
        first = error.errors(include_input=False)[0]
        field = ".".join(map(str, first["loc"])) or "Profile"
        return f"{field} · {first['msg']}"
    if isinstance(error, OSError):
        return "Cannot access this file. Check the path and permissions."
    if isinstance(error, sqlite3.Error):
        return "Could not read or save the profile database."
    return str(error)[:280]


def run():
    QLocale.setDefault(QLocale(QLocale.English, QLocale.UnitedStates))
    if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM", "windows") == "windows":
        os.environ["QT_QPA_PLATFORM"] = "windows:fontengine=freetype"
    app = QApplication(sys.argv)
    app.setApplicationName("HiveMind")
    app.setStyle("Fusion")
    app.setStyleSheet(app_style())
    font = app.font()
    font.setHintingPreference(QFont.PreferNoHinting)
    font.setStyleStrategy(QFont.PreferAntialias | QFont.NoSubpixelAntialias)
    app.setFont(font)
    data = Path(os.environ.get("HIVEMIND_HOME", Path(os.environ["LOCALAPPDATA"]) / "HiveMind"))
    try:
        store = Store(data / "profiles.sqlite3")
        window = Window(store)
    except (sqlite3.Error, OSError, ValueError) as error:
        message(None, "Cannot open HiveMind", explain(error))
        return
    window.show()
    app.exec()
    store.DB.close()
