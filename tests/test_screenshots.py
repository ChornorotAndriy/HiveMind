# Checks local recognition, import review and cancellation.
# Проверяет распознавание, просмотр изменений и отмену импорта.

from threading import Event

import numpy as np
import pytest
from PySide6.QtCore import Qt, QPoint, QUrl, QMimeData
from PySide6.QtGui import QDropEvent, QImage
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox

from modules.import_data import read_cards
from modules.models import BUNDLED
from modules.recognition import Reading, hive_grids, icons, read_bee, recognize, straighten
from sample_images import amulet_image, boards, game_board, quest_image
from test_ui import button, submit, window


def wait_for_review(window, qtbot):
    qtbot.waitUntil(lambda: bool(window.REFERENCE and not window.REFERENCE.JOB), timeout=35000)
    dialog = window.REFERENCE
    assert dialog.CHANGES, dialog.STATUS.text()
    return dialog


def approve(dialog):
    submit(dialog, "Review Changes", lambda review: button(review, "Save Changes").click())


def test_cards_local_ocr():
    image = np.asarray(amulet_image())
    result = recognize(image, "Auto", BUNDLED, Event())
    assert result.kind == "Amulets"
    a, b = read_cards(result.lines, image.shape[1], BUNDLED)
    assert (a.family, a.tier, a.role) == ("Star", "Supreme", "Current")
    assert "Passive: Pop Star" in a.stats and "Passive: Star Saw" in b.stats


def test_queue_and_undo(window, qtbot, tmp_path):
    paths = []
    for value in ("200M", "300M"):
        path = tmp_path / f"{value}.png"
        quest_image(value).save(path)
        paths.append(str(path))
    window.open_images(paths)
    first = wait_for_review(window, qtbot)
    assert not window.STORE.PROFILE.quests
    approve(first)
    assert window.STORE.PROFILE.quests[0].goals[0].current == 200_000_000
    second = wait_for_review(window, qtbot)
    assert second is not first
    approve(second)
    quests = window.STORE.PROFILE.quests
    assert len(quests) == 1 and len(quests[0].goals) == 2
    assert quests[0].goals[0].current == 300_000_000
    submit(window, "Undo Import", lambda d: button(d, "Undo Import").click())
    assert window.STORE.PROFILE.quests[0].goals[0].current == 200_000_000


def test_stop_and_profile_change(window, qtbot, monkeypatch):
    started, released = Event(), Event()
    def waiting(image, kind, catalog, corners, stopped, extra):
        started.set()
        try:
            assert stopped.wait(5)
            return image, Reading("Quests", [], [])
        finally:
            released.set()
    monkeypatch.setattr("modules.screenshots.scan", waiting)
    data = QImage(180, 150, QImage.Format_RGB32)
    data.fill(Qt.black)
    window.show_image(data)
    dialog = window.REFERENCE
    qtbot.waitUntil(started.is_set, timeout=10000)
    button(dialog, "Stop").click()
    qtbot.waitUntil(released.is_set)
    assert dialog.JOB is None and not dialog.SAVE.isEnabled()
    window.reset()
    assert not window.REFERENCE and not window.STORE.PROFILE.quests


def test_choose_grid_and_preserve_hidden_cell():
    image = np.asarray(boards((37, 37), [(1, 15)]))
    grids = hive_grids(image)
    assert [len(g) for g in grids] == [37, 37]
    assert grids[1][15] is None
    templates = icons(tuple((k, b.file) for k, b in BUNDLED.bees.items()))
    assert not read_bee(image, grids[1][15], templates, []).species
    assert read_bee(image, grids[0][0], templates, []).species == list(BUNDLED.bees)[0]


@pytest.mark.parametrize("count", [42, 45, 48])
def test_game_hive_starts_at_bottom_left(count):
    grid, = hive_grids(game_board(count, [17]))
    assert len(grid) == count
    assert [i for i, box in enumerate(grid) if not box] == [17]
    for i, box in enumerate(grid):
        if box:
            x, y, w, h = box
            assert abs(x + w/2 - (100 + i%5*90)) < 5
            assert abs(y + h/2 - (840 - i//5*84 - (i%5%2)*42)) < 5


def test_yellow_faces_do_not_merge_with_the_rim():
    image = game_board(30)
    image[(image == [90, 240, 255]).all(2)] = [255, 246, 0]
    grid, = hive_grids(image)
    assert len(grid) == 30 and all(grid)


def test_sloping_rows_keep_their_neighbors():
    import cv2
    image = game_board(42)
    matrix = np.float32([[1, 0, 0], [-.25, 1, 140]])
    tilted = cv2.warpAffine(image, matrix, (560, 1040))
    grid, = hive_grids(tilted)
    assert len(grid) == 42 and all(grid)
    for i, (x,y,w,h) in enumerate(grid):
        center = matrix @ (100 + i%5*90, 840 - i//5*84 - (i%5%2)*42, 1)
        assert np.allclose((x+w/2, y+h/2), center, atol=5)


def test_shifted_face_uses_best_sample_per_species():
    from modules.recognition import face_signature, read_face
    cell = np.zeros((136, 176, 3), np.uint8)
    cell[37:83, 76:122] = (220, 170, 40)
    cell[50:66, 85:96] = (30, 35, 50)
    signature = face_signature(cell[37:83, 76:122])
    faces = {"basic": [signature+50, signature], "music": [signature+25]}
    guess = read_face(cell, (10, 20, 80, 60), faces)
    assert guess.species == "basic" and guess.options == ("basic", "music")


def test_face_needs_a_clear_match():
    from modules.recognition import face_signature, read_face
    image = game_board()
    box = (40, 798, 120, 84)
    cell = image[764:900, 12:188]
    signature = face_signature(cell[45:91, 68:114])
    faces = {"basic": [signature], "music": [signature + 30]}
    assert read_face(cell, box, faces).species == "basic"
    faces["music"] = [signature + .5]
    guess = read_face(cell, box, faces)
    assert not guess.species and guess.options == ("basic", "music")
    assert not read_face(cell, None, faces).box


def test_game_digits_can_read_one_or_two_digits(monkeypatch):
    import cv2
    from modules.recognition import read_level
    digits = np.full((10, 32, 22), 210, np.uint8)
    for i, tile in enumerate(digits):
        cv2.putText(tile, str(i), (1, 26), cv2.FONT_HERSHEY_SIMPLEX, 1, 15, 3)
    templates = [t.astype(np.float32) - cv2.GaussianBlur(t, (0,0), 4) for t in digits]
    monkeypatch.setattr("modules.recognition.digit_templates", lambda: templates)
    cell = np.full((136, 176, 3), 210, np.uint8)
    assert read_level(cell) is None
    cell[48:80, 32:54] = digits[4,:,:,None]
    assert read_level(cell) == 4
    cell[48:80, 10:32] = digits[1,:,:,None]
    assert read_level(cell) == 14


def test_read_levels_on_the_left_of_each_cell(monkeypatch):
    class Reader:
        def text_rec(self, images):
            assert len(images) == 44
            rows = [("13", .99), ("10", .55), ("111", .99), ("14", .98), ("4", .999), ("9", .98)]
            return rows + [("12", .98)] * 38, 0

    monkeypatch.setattr("modules.recognition.read_level", lambda cell: None)
    monkeypatch.setattr("modules.recognition.engine", lambda: Reader())
    result = recognize(game_board(45, [1]), "Auto", BUNDLED, Event())
    assert result.kind == "Hive"
    hive, = result.hives
    assert [b.level for b in hive[:7]] == [13, None, None, None, 14, None, 9]
    assert not hive[1].box


def test_map_matches_game_rows(qtbot):
    from modules.hive import HiveMap
    from modules.models import Hive
    view = HiveMap(Hive(), False, None)
    qtbot.addWidget(view)
    centers = [view.geometry_for_cell(i).boundingRect().center() for i in range(6)]
    assert centers[0].x() < centers[1].x() and centers[0].x() == centers[5].x()
    assert centers[0].y() > centers[1].y() > centers[5].y()


def test_touching_cells_keep_their_positions():
    import cv2
    image = np.full((720, 400, 3), (139, 86, 51), np.uint8)
    points = np.array([(-40, 0), (-20, -35), (20, -35), (40, 0), (20, 35), (-20, 35)])
    colors = [(235, 223, 196), (210, 250, 255), (240, 90, 40)]
    centers = []
    for i in range(45):
        x = 80 + i%5*60
        y = 60 + i//5*70 + (i%5%2)*35
        centers.append((x, y))
        cv2.fillConvexPoly(image, points + (x, y), colors[i%3])
        cv2.polylines(image, [points + (x, y)], True, (206, 159, 25), 2)
        cv2.circle(image, (x, y), 9, (40, 40, 40), -1)

    grid, = hive_grids(image)
    assert len(grid) == 45
    for (x, y, w, h), (cx, cy) in zip(grid, centers):
        assert abs(x + w/2 - cx) <= 3 and abs(y + h/2 - cy) <= 3


def test_small_hive_keeps_all_cells():
    image = np.asarray(boards((45,)).resize((176, 340)))
    grid, = hive_grids(image)
    assert len(grid) == 45 and all(grid)


def test_tilted_hive_keeps_the_gap():
    import cv2
    image = np.asarray(boards((45,), [(0, 21)]))
    rotation = cv2.getRotationMatrix2D((220, 420), 6, 1)
    tilted = cv2.warpAffine(image, rotation, (440, 850))
    grid, = hive_grids(tilted)
    assert len(grid) == 45
    assert [i for i, box in enumerate(grid) if not box] == [21]
    for i, box in enumerate(grid):
        if box:
            x, y, w, h = box
            center = rotation @ (80 + i%5*67, 70 + i//5*78 + (i%5%2)*39, 1)
            assert np.allclose((x + w/2, y + h/2), center, atol=2)


def test_full_hive(window, qtbot, tmp_path):
    path = tmp_path / "two.png"
    boards((37, 37), [(1, 15)]).save(path)
    window.read_image(path)
    dialog = wait_for_review(window, qtbot)
    selection = next(c for c in dialog.findChildren(QComboBox) if c.findText("Hive 2 · 37 cells") >= 0)
    selection.setCurrentIndex(1)
    QApplication.processEvents()
    next(c for c in dialog.findChildren(QCheckBox) if c.isVisible() and c.text().startswith("This is")).setChecked(True)
    button(dialog, "Review Changes").click()
    assert dialog.ERROR.isVisible() and len(window.STORE.PROFILE.hive.cells) == 50
    selection.setCurrentIndex(0)
    QApplication.processEvents()
    next(c for c in dialog.findChildren(QCheckBox) if c.isVisible() and c.text().startswith("This is")).setChecked(True)
    approve(dialog)
    assert len(window.STORE.PROFILE.hive.cells) == 37


def test_join_screenshots(window, qtbot, tmp_path):
    img = amulet_image()
    paths = []
    for i in range(2):
        path = tmp_path / f"card{i}.png"
        img.crop((520*i, 0, 520*(i+1), 430)).save(path)
        paths.append(str(path))
    window.open_images(paths)
    dialog = wait_for_review(window, qtbot)
    button(dialog, "Read Next Card").click()
    wait_for_review(window, qtbot)
    assert not window.QUEUE
    approve(dialog)
    pair = window.STORE.PROFILE.amulets
    assert not pair.complete and not pair.equipped
    assert "Pop Star" in pair.current and "Star Saw" in pair.proposed


def test_perspective():
    image = np.asarray(quest_image("200M"))
    warped = straighten(image, [(0, 0), (510, 5), (500, 405), (20, 420)])
    assert warped.shape == (420, 510, 3)
    with pytest.raises(ValueError):
        straighten(image, [(0, 0), (510, 5), (20, 420), (500, 405)])


def test_gifted_symbol_is_not_a_negative_when_missing():
    from PIL import ImageDraw
    board = boards((5,))
    draw = ImageDraw.Draw(board)
    star = [(int(60 + (11 if i % 2 == 0 else 5)*np.sin(i*np.pi/5)),
             int(50 - (11 if i % 2 == 0 else 5)*np.cos(i*np.pi/5))) for i in range(10)]
    draw.polygon(star, fill="white")
    image = np.asarray(board)
    assert read_bee(image, (40, 35, 81, 71), [], []).gifted is True
    assert read_bee(image, (107, 74, 81, 71), [], []).gifted is None


def test_several_quests_one_confirmation(window, qtbot, monkeypatch, tmp_path):
    from modules.import_data import Line
    text = ["Bee Bear: Blue Quest", "Blue Pollen 1/2", "Bee Bear: Red Quest", "Red Pollen 2/3"]
    lines = [Line(value, 5, 30*i, 200, 25, .99) for i, value in enumerate(text)]
    def read(image, *args):
        from modules.screenshots import load_file
        return load_file(image), Reading("Quests", lines, [])
    monkeypatch.setattr("modules.screenshots.scan", read)
    path = tmp_path / "two.png"
    quest_image("200M").save(path)
    window.read_image(path)
    dialog = wait_for_review(window, qtbot)
    approve(dialog)
    assert [q.name for q in window.STORE.PROFILE.quests] == ["Blue Quest", "Red Quest"]
    assert window.STORE.VERSION == 2


def test_review_includes_removed_bees(window, qtbot, monkeypatch, tmp_path):
    from modules.import_data import CellGuess
    from modules.models import Bee, Cell
    from modules.screenshots import load_file
    hive = window.STORE.PROFILE.hive.model_copy(deep=True)
    hive.cells[-1] = Cell(state="Occupied", bee=Bee(species="music", gifted=True))
    window.change(hive=hive)
    def read(image, *args):
        return load_file(image), Reading("Hive", [], [[CellGuess("basic") for i in range(37)]])
    monkeypatch.setattr("modules.screenshots.scan", read)
    path = tmp_path / "hive.png"
    boards((37,)).save(path)
    window.read_image(path)
    dialog = wait_for_review(window, qtbot)
    for check in dialog.findChildren(QCheckBox):
        if check.text().startswith(("This is the", "Replace conflicting")):
            check.setChecked(True)
    updates, summary = dialog.CHANGES()
    assert len(updates["hive"].cells) == 37
    assert any("Music Bee" in s and "Removed" in s for s in summary)
    assert window.STORE.PROFILE.hive == hive
    dialog.reject()


def test_cancel_capture(window, qtbot):
    window.capture()
    assert window.CAPTURE.isVisible()
    qtbot.keyClick(window.CAPTURE, Qt.Key_Escape)
    qtbot.waitUntil(window.isVisible)
    assert not window.REFERENCE and not window.CAPTURE.isVisible()


def test_drop_rotate_crop_and_reset(window, qtbot, tmp_path, monkeypatch):
    from modules.screenshots import load_file
    def scan(image, *_):
        return load_file(image) if isinstance(image, str) else image, Reading("Quests", [], [])
    monkeypatch.setattr("modules.screenshots.scan", scan)
    path = tmp_path / "example.png"
    quest_image("300M").save(path)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    event = QDropEvent(QPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    window.dropEvent(event)
    assert event.isAccepted()
    d = wait_for_review(window, qtbot)
    initial = d.IMAGE.size()
    button(d, "Rotate").click()
    wait_for_review(window, qtbot)
    assert d.IMAGE.size() == initial.transposed()
    center = d.VIEW.target().center()
    qtbot.mousePress(d.VIEW, Qt.LeftButton, pos=center-QPoint(70, 60))
    qtbot.mouseRelease(d.VIEW, Qt.LeftButton, pos=center+QPoint(70, 60))
    button(d, "Crop").click()
    wait_for_review(window, qtbot)
    assert 24 < d.IMAGE.width() < initial.width()
    button(d, "Reset").click()
    wait_for_review(window, qtbot)
    assert d.IMAGE.size() == initial and window.STORE.VERSION == 1
    d.close()


def test_paste_without_modifying_system_clipboard(window, qtbot, monkeypatch):
    class Clipboard:
        def image(self):
            frame = QImage(300, 230, QImage.Format_RGB32)
            frame.fill(Qt.white)
            return frame
    monkeypatch.setattr(QApplication, "clipboard", lambda: Clipboard())
    monkeypatch.setattr("modules.screenshots.scan", lambda image, *_: (image, Reading("Amulets", [], [])))
    window.paste_image()
    d = wait_for_review(window, qtbot)
    assert d.IMAGE.width() == 300
    window.change(goal="Blue")
    button(d, "Review Changes").click()
    assert "profile changed" in d.ERROR.text().lower()
    assert window.STORE.PROFILE.amulets is None
    d.close()
