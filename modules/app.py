import os
import sqlite3
import sys
from pathlib import Path
from typing import get_args

from pydantic import ValidationError
from PySide6.QtCore import Qt, QLocale
from PySide6.QtGui import QFont, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QLineEdit, QSpinBox, QWidget, QComboBox

from .analysis import placement
from .amulets import render_amulets
from .hive import render_hive
from .catalog_dialog import game_data
from .combos import render_combo
from .matches import layouts
from .models import Goal, Profile
from .quests import render_quests
from .stats import render_stats
from .storage import Store
from .widgets import Button, Dialog, app_style, choice, form, label, layout, message, pick_file, row, scroll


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
        self.reset()
        QShortcut(QKeySequence.Paste, self, activated=self.paste_image)

    def reset(self):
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

    def change(self, action, discard=False, **changes):
        profile = self.STORE.PROFILE.model_copy(update=changes)
        self.STORE.save(profile, action, discard=discard)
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

    def save_hive(self, updated, action, discard=False):
        profile = self.STORE.PROFILE
        combos = profile.checked_combos(updated, self.STORE.CATALOG)
        warnings = []
        for quest in profile.quests:
            for goal in quest.goals:
                if not goal.combo or not goal.left:
                    continue
                combo = self.STORE.CATALOG.combos[goal.combo]
                old = placement(profile.hive, combo)
                new = placement(updated, combo)
                if old and all(s == "Matches" for _, s in old) and not (new and all(s == "Matches" for _, s in new)):
                    warnings.append(f"{quest.name} · {combo.name} · {goal.left:,} left")
        if warnings and not message(self, "Quest conflict", "This change breaks a possible match.\n\n" +
                                    "\n".join(warnings), "Save Anyway"):
            self.render()
            return False
        self.refresh_highlights(updated)
        self.change(action, discard=discard, hive=updated, combos=combos)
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
                title += f"     {sum(q.active for q in profile.quests)}"
            sidebar.addWidget(Button(title, lambda p=i: self.open_page(p), self.PAGE == i, True))
        sidebar.addStretch()
        for title, callback in (("History", self.history), ("Backup", self.backup), ("Settings", self.settings)):
            sidebar.addWidget(Button(title, callback, nav=True))

        main = layout(margin=22, gap=14)
        body.addLayout(main, 1)
        header = row(main)
        header.addWidget(label(PAGES[self.PAGE], "title"), 1)
        header.addWidget(Button("Add Screenshot", self.pick_image))
        bar = row(main, 9)
        profiles = QComboBox()
        for key, name in self.STORE.profiles():
            profiles.addItem(name, key)
        profiles.setCurrentIndex(profiles.findData(self.STORE.ID))
        profiles.setFixedWidth(163)
        profiles.activated.connect(lambda i: self.switch_profile(profiles.itemData(i)))
        goal = choice(get_args(Goal), profile.goal)
        goal.activated.connect(lambda: self.change("Changed goal", goal=goal.currentText()))
        for title, item in (("Profile", profiles), ("Goal", goal)):
            bar.addWidget(label(title, "muted"))
            bar.addWidget(item)
            bar.addSpacing(7)
        bar.addStretch()
        bar.addWidget(label(f"Data   {self.STORE.CATALOG.version}", "muted", True))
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
            self.change("Updated settings", name=name.text(), swappers=None if stock.value() == -1 else stock.value())
        dialog.actions("Save Settings", save)
        dialog.exec()

    def history(self):
        dialog = Dialog(self, "History", 550)
        records = scroll(dialog.BOX)
        for version, created, action, catalog in self.STORE.history():
            records.addWidget(label(f"v{version}     {created} UTC     Data {catalog}\n{action}", "", True))
        records.addStretch()
        if self.STORE.previous() is not None:
            def undo():
                self.STORE.undo()
                self.reset()
            dialog.actions("Undo Last Change", undo)
        dialog.resize(550, 440)
        dialog.exec()

    def backup(self):
        dialog = Dialog(self, "Backup")
        dialog.BOX.addWidget(label("Export the saved profile. Import creates a separate profile and keeps the current one.", "muted", True))
        def transfer(saving):
            title = "Export Profile" if saving else "Import Profile"
            selected = pick_file(dialog, title, "Profile (*.json)", saving)
            if not selected:
                return
            path = Path(selected)
            try:
                if saving:
                    self.STORE.export_file(path)
                else:
                    if not message(dialog, title, f"Create a profile from {path.name}?", "Import"):
                        return
                    self.STORE.import_file(path)
                    self.reset()
            except (OSError, ValueError) as error:
                message(dialog, title, explain(error))
                return
            dialog.accept()
            if saving:
                message(self, title, "Profile exported.")
        dialog.BOX.addWidget(Button("Export JSON", lambda: transfer(True)))
        dialog.BOX.addWidget(Button("Import JSON", lambda: transfer(False)))
        dialog.exec()

    def pick_image(self):
        path = pick_file(self, "Add Screenshot", "Images (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.read_image(path)

    def read_image(self, path):
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        image = reader.read()
        self.show_image(image)

    def paste_image(self):
        image = QApplication.clipboard().image()
        if not image.isNull():
            self.show_image(image)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.read_image(event.mimeData().urls()[0].toLocalFile())
        event.acceptProposedAction()

    def show_image(self, image):
        if image.isNull():
            message(self, "Add Screenshot", "Cannot open image. Choose a PNG, JPEG or WebP file.")
            return
        if self.REFERENCE:
            self.REFERENCE.close()
        dialog = Dialog(self, "Screenshot · manual reference", 420)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.finished.connect(lambda: setattr(self, "REFERENCE", None))
        self.REFERENCE = dialog
        picture = label("")
        picture.setAlignment(Qt.AlignCenter)
        picture.setPixmap(QPixmap.fromImage(image).scaled(700, 430, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        dialog.BOX.addWidget(picture)
        dialog.BOX.addWidget(label("Enter the details manually. This image stays in memory only.", "muted"))
        dialog.show()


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
