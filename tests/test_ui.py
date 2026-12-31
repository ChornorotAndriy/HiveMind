# Checks how buttons, forms and windows work.
# Проверяет работу кнопок, форм и окон.
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit, QSpinBox, QPlainTextEdit, QLabel
import pytest

from modules.app import Window
from modules.hive import HiveMap
from modules.models import BEES
from modules.storage import Store
from modules.widgets import Button, app_style, picture


@pytest.fixture
def window(qtbot, tmp_path, qapp):
    qapp.setStyle("Fusion")
    qapp.setStyleSheet(app_style())
    store = Store(tmp_path / "profile.db")
    win = Window(store)
    win.setAttribute(Qt.WA_DontShowOnScreen)
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(20)
    yield win
    store.DB.close()


def button(parent, text):
    return next(b for b in parent.findChildren(Button) if b.isVisible() and b.text().startswith(text))


def submit(window, title, fill):
    completed = []
    def handle():
        dialog = QApplication.activeModalWidget()
        try:
            fill(dialog)
            completed.append(True)
        finally:
            if dialog.isVisible():
                dialog.reject()
    QTimer.singleShot(0, handle)
    button(window, title).click()
    assert completed
    QApplication.processEvents()


@pytest.mark.parametrize("text,width", [("Edit Bee", 83), ("×", 36)])
def test_button_border(qtbot, text, width):
    control = Button(text, lambda: None, True)
    qtbot.addWidget(control)
    control.setFixedSize(width, 34)
    image = control.grab().toImage()
    w, h = image.width(), image.height()
    for x, y in ((0, 4), (w - 1, 4), (4, 0), (4, h - 1)):
        assert image.pixelColor(x, y).name() == "#dc2626"
    for x, y in ((1, 4), (w - 2, 4), (4, 1), (4, h - 2)):
        assert image.pixelColor(x, y).name() == "#381012"


def test_profiles_and_cells(window, qtbot):
    if picture("music").isNull():
        from modules.models import IMAGES
        assert not (IMAGES / "music.png").exists()
    else:
        assert all(not picture(key).isNull() for key in BEES)
    view = window.findChild(HiveMap)
    assert len(view.HIVE.cells) == 50
    qtbot.mouseClick(view.viewport(), Qt.LeftButton, pos=view.geometry_for_cell(12).boundingRect().center().toPoint())
    assert window.INDEX == 12

    def fill(dialog):
        species = dialog.findChildren(QComboBox)[1]
        species.setCurrentText("Music Bee")
        dialog.findChild(QSpinBox).setValue(15)
        button(dialog, "Save").click()

    submit(window, "Add Bee", fill)
    bee = window.STORE.PROFILE.hive.cells[12].bee
    assert bee.species == "music" and bee.level == 15
    assert not any("Slot" in item.text() for item in window.findChildren(QLabel) if item.isVisible())
    levels = next(c for c in window.findChildren(QCheckBox) if c.isVisible() and c.text() == "Levels")
    levels.click()
    for i in (1, 2, 3, 4, 0):
        window.open_page(i)
        qtbot.wait(5)
        assert window.STORE.PROFILE.hive.cells[12].bee == bee
        assert window.STORE.VERSION == 3
        assert window.minimumSizeHint().width() <= 1280
    assert not window.STORE.PROFILE.levels


def test_quests_and_return(window, qtbot):
    window.open_page(1)
    def fill(dialog):
        items = dialog.findChildren(QLineEdit)
        for item, value in zip(items, ("Gummy Bear", "Catch", "Lobs", "499", "500")):
            item.setText(value)
        combo = dialog.findChild(QComboBox)
        combo.setCurrentIndex(combo.findData("bubblegum-grenades"))
        button(dialog, "Save Quest").click()
    submit(window, "Add Quest", fill)
    qtbot.wait(10)
    assert button(window, "Smart Quest").text().endswith("1")
    button(window, "Bubblegum").click()
    button(window, "View Hive").click()
    assert len(window.HIGHLIGHTS) == 4
    button(window, "Back to Quest").click()
    qtbot.wait(5)
    assert window.PAGE == 1
    def finish(dialog):
        dialog.findChildren(QLineEdit)[3].setText("500")
        button(dialog, "Save Quest").click()
    submit(window, "Edit Quest", finish)
    assert button(window, "Smart Quest").text().endswith("0")


def test_stats_and_amulets(window):
    window.open_page(4)
    def enter(dialog):
        next(e for e in dialog.findChildren(QLineEdit) if e.placeholderText()).setText("5B")
        button(dialog, "Save Entry").click()
    submit(window, "Add Entry", enter)
    submit(window, "Edit", enter)
    assert len(window.STORE.PROFILE.entries) == 1
    window.open_page(3)
    def compare(dialog):
        for item, value in zip(dialog.findChildren(QPlainTextEdit), ("+10% Pollen", "+15% Pollen")):
            item.setPlainText(value)
        button(dialog, "Compare").click()
    submit(window, "Compare Amulets", compare)
    assert any(item.text() == "+5 pp" for item in window.findChildren(QLabel))
    assert window.STORE.PROFILE.amulets.equipped is None
    button(window, "I Equipped").click()
    assert window.STORE.PROFILE.amulets.equipped == "Current"


def test_draft_swap(window):
    from modules.models import Bee, Cell, Hive
    hive = Hive()
    hive.cells[1] = Cell(state="Occupied", bee=Bee(species="music", level=9))
    hive.cells[2] = Cell(state="Occupied", bee=Bee(species="baby", level=15))
    window.change(hive=hive)
    def swap(dialog):
        draft = dialog.findChildren(HiveMap)[1]
        draft.swap.emit(1, 2)
        button(dialog, "Keep Draft").click()
    submit(window, "Preview Changes", swap)
    draft, stale = window.STORE.draft()
    assert not stale and draft.cells[1].bee.level == 15
    assert window.STORE.PROFILE.hive.cells[1].bee.level == 9
    submit(window, "Preview Changes", lambda d: button(d, "Apply Changes").click())
    assert window.STORE.PROFILE.hive.cells[1].bee.level == 15
    assert window.STORE.draft() == (None, False)


def test_image_reference(window, tmp_path):
    from PySide6.QtGui import QImage
    image = QImage(120, 120, QImage.Format_RGB32)
    image.fill(Qt.black)
    for ext in ("png", "jpg", "webp"):
        path = str(tmp_path / f"image.{ext}")
        assert image.save(path)
        window.read_image(path)
        assert window.REFERENCE.isVisible()
        window.REFERENCE.close()
    assert window.STORE.VERSION == 1


def test_gummy_template(window):
    window.open_page(1)
    def choose(dialog):
        picker = dialog.findChild(QComboBox)
        picker.setCurrentIndex(picker.findText("Gummy Bear", Qt.MatchStartsWith))
        def confirm():
            editor = QApplication.activeModalWidget()
            try:
                goals = [e for e in editor.findChildren(QLineEdit) if e.placeholderText() == "Target"]
                assert len(goals) == 13
                assert goals[0].text() == "1T"
                button(editor, "Save Quest").click()
            finally:
                if editor.isVisible():
                    editor.reject()
        QTimer.singleShot(0, confirm)
        button(dialog, "Review Objectives").click()
    submit(window, "Beesmas 2026", choose)
    quest = window.STORE.PROFILE.quests[0]
    assert quest.npc == "Gummy Bear" and quest.goals[0].target == 10**12
    assert quest.goals[3].combo == "bubblegum-grenades"
    assert quest.goals[3].left == 500
    button(window, "Bubblegum Grenades").click()
    assert window.COMBO == "bubblegum-grenades"


def test_reference_views_do_not_change_profile(window):
    from modules.models import Bee, Cell, Hive
    hive = Hive()
    hive.cells[0] = Cell(state="Occupied", bee=Bee(species="windy", gifted=True))
    window.change(hive=hive)
    def check(dialog, needle):
        assert any(needle in item.text() for item in dialog.findChildren(QLabel))
        dialog.reject()
    submit(window, "Details", lambda d: check(d, "Boosts From Clouds"))
    window.open_page(1)
    submit(window, "Field Guide", lambda d: check(d, "Pine Tree Forest"))
    window.open_page(2)
    picker = next(c for c in window.findChildren(QComboBox) if c.isVisible() and c.isEditable())
    assert picker.itemData(picker.findText("Quick Converters")) == "quick-converters"
    assert picker.itemData(picker.findText("Quick Converters → Hive Hustle")) == "hive-hustle"
    window.open_page(3)
    def show_star(dialog):
        dialog.findChild(QComboBox).setCurrentText("Supreme Star")
        check(dialog, "Star Saw")
    submit(window, "Stat Ranges", show_star)
    assert window.STORE.VERSION == 2


def test_sidebar_and_catalog_caption(window, qtbot):
    from modules.app import PAGES
    for i in range(len(PAGES)):
        window.open_page(i)
        qtbot.wait(5)
        actions = [b.text() for b in window.findChildren(Button) if b.NAV and b.isVisible()]
        assert len(actions) == len(PAGES) + 1 and actions[-1] == "Settings"
        assert not any(window.STORE.CATALOG.version in label.text() for label in window.findChildren(QLabel)
                       if label.isVisible())
