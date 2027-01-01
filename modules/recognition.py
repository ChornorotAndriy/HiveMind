# Finds hive cells, bee icons and text in a screenshot on this computer.
# Находит соты, иконки пчёл и текст на снимке прямо на компьютере.

import json
from dataclasses import dataclass
from functools import lru_cache
from statistics import median

import cv2
import numpy as np

from .import_data import CellGuess, Line, detect_kind
from .models import IMAGES


@dataclass
class Reading:
    kind: str
    lines: list
    hives: list


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1)


def text_lines(image):
    scale = min(1, 2000 / max(image.shape[:2]))
    frame = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image
    rows, _ = engine()(cv2.cvtColor(frame, cv2.COLOR_RGB2BGR), use_cls=False, text_score=.4)
    result = []
    for points, text, score in rows or []:
        x, y, w, h = cv2.boundingRect(np.rint(np.asarray(points) / scale).astype("int32"))
        result.append(Line(text, x, y, w, h, score))
    return result


def straighten(image, corners):
    points = np.float32(corners)
    lengths = np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1)
    w, h = int(max(lengths[1::2])), int(max(lengths[::2]))
    if min(w, h) < 24 or not cv2.isContourConvex(points) or cv2.contourArea(points, oriented=True) <= 0:
        raise ValueError("Select four corners clockwise, starting at the top left.")
    target = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    return cv2.warpPerspective(image, cv2.getPerspectiveTransform(points, target), (w, h))


def hexagons(image):
    edge = cv2.Canny(cv2.GaussianBlur(image, (3, 3), 0), 35, 105)
    closed = cv2.morphologyEx(edge, cv2.MORPH_CLOSE, np.ones((3, 3), "uint8"))
    contours = cv2.findContours(edge, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    contours += cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    boxes = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if min(w, h) < 16 or not .85 < w / h < 1.55 or not .56 < cv2.contourArea(c) / (w * h) < .86:
            continue
        poly = cv2.approxPolyDP(c, .035 * cv2.arcLength(c, True), True)
        if len(poly) == 6 and cv2.isContourConvex(poly):
            boxes.append((x + w / 2, y + h / 2, w, h))
    unique = []
    for box in sorted(boxes, key=lambda b: -b[2]):
        if not any(abs(box[0]-x) < w*.35 and abs(box[1]-y) < h*.35 for x,y,w,h in unique):
            unique.append(box)
    return unique


def cell_groups(cells, distance):
    while cells:
        group = [cells.pop()]
        for cx, cy, w, h in group:
            for other in cells[:]:
                x, y, width, height = other
                if (.65 < width / w < 1.55 and .65 < height / h < 1.55
                        and np.hypot((x-cx) / w, (y-cy) / h) < distance):
                    group.append(other)
                    cells.remove(other)
        if len(group) >= 3:
            yield group


def game_grid(image, group, scale, gold):
    width, height = np.median([b[2:] for b in group], axis=0)
    steps = [(x-cx, y-cy) for cx,cy,_,_ in group for x,y,_,_ in group
             if abs(x-cx) < .32 * width and .9 * height < y-cy < 1.55 * height]
    if not steps:
        return
    dx, dy = np.median(steps, axis=0)
    columns = []
    for x,y,w,h in sorted(group, key=lambda b: b[0] - dx/dy*b[1]):
        cx = x - dx/dy*y
        if not columns or cx - median(b[0] for b in columns[-1]) > .45 * width:
            columns.append([])
        columns[-1].append((cx, x, y))
    if len(columns) < 5:
        return
    start = max(range(len(columns)-4), key=lambda i: sum(len(c) for c in columns[i:i+5]))
    columns = columns[start:start+5]
    centers = [median(b[0] for b in col) for col in columns]
    if not all(.65 * dy < d < 1.55 * dy for d in np.diff(centers)):
        return

    # Fit the staggered grid to visible faces, ignoring stickers and broken rims.
    # Подгоняем сетку по видимым сотам, отбрасывая наклейки и обрывы рамок.
    offsets = [b[2]-a[2] for left,right in zip(columns, columns[1:])
               for a in left for b in right if 0 < abs(b[2]-a[2]) < dy]
    rise = median(d - dy/2 if d > 0 else d + dy/2 for d in offsets) if offsets else 0
    origin = columns[2][len(columns[2])//2][2]
    cells, points = [], []
    for i, column in enumerate(columns):
        shift = (i % 2) / 2
        for _, x, y in column:
            row = round((y - origin - rise*(i-2)) / dy + shift)
            cells.append((i, row - shift))
            points.append((x, y))
    matrix, mask = cv2.findHomography(np.float32(cells), np.float32(points), cv2.RANSAC, dy*.1)
    if matrix is None or mask.sum() < 10:
        return
    visible = [(i, round(r + (i % 2)/2)) for (i,r), ok in zip(cells, mask.ravel()) if ok]
    first = min(row for i, row in visible)
    last = max(row for i, row in visible)
    if last - first >= 10:
        return
    rows = [[(i, row - (i % 2)/2) for i in range(5)] for row in range(first, first+11)]
    grid = cv2.perspectiveTransform(np.float32(rows), matrix)
    top_column = max(i for i, row in visible if row == first)
    boxes = []
    for j, line in enumerate(grid[:-1]):
        row = []
        w = (line[4,0] - line[0,0]) / 4
        for i, (x, y) in enumerate(line):
            h = grid[j+1,i,1] - y
            row.append(None)
            if not (.65*dy < h < 1.45*dy and .7*dy < w < 1.4*dy):
                continue
            if not 0 <= x < image.shape[1] or not 0 <= y < image.shape[0]:
                continue
            if j == 0 and i > top_column and y > .5*h and x > .2*w:
                left, right = round(x-.2*w), round(x+.2*w)
                rim = gold[round(y-.49*h):round(y-.4*h), left:right]
                center = gold[round(y-.16*h):round(y+.16*h), left:right]
                if rim.size and center.size and rim.mean() > .8 and center.mean() < .25:
                    top_column = i
            level = image[max(0,round(y-.18*h)):round(y+.18*h), max(0,round(x-.62*w)):round(x-.16*w)]
            face = image[max(0,round(y-.25*h)):round(y+.25*h), max(0,round(x-.25*w)):round(x+.25*w)]
            if not level.size or level.std() < 23 or face.std() < 12:
                continue
            left, top = max(0, round((x-w*2/3)/scale)), max(0, round((y-h/2)/scale))
            right = round(min(image.shape[1], x+w*2/3)/scale)
            bottom = round(min(image.shape[0], y+h/2)/scale)
            row[i] = (left, top, right-left, bottom-top)
        if first+j > last and sum(bool(b) for b in row) < 4:
            break
        boxes = row + boxes
    if sum(bool(b) for b in boxes) < len(visible) * .7:
        return
    # Keep the last outlined cell even when its face or level is covered.
    last_outline = len(boxes) - 5 + top_column
    while len(boxes) > last_outline + 1 and not boxes[-1]:
        boxes.pop()
    # One step between centers is 96 pixels on the straightened board.
    # На выровненном снимке между центрами соседних рядов 96 пикселей.
    matrix[:2] /= scale
    transform = matrix @ np.array([[1/96, 0, -1], [0, 1/96, first-1.25], [0, 0, 1]])
    return boxes, transform


def gold_cells(hsv, hue):
    gold = cv2.inRange(hsv, (11, 116, 75), (hue, 255, 255))
    gold = cv2.morphologyEx(gold, cv2.MORPH_CLOSE, np.ones((3, 3), "uint8"))
    cells = []
    contours, hierarchy = cv2.findContours(gold, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    for i, c in enumerate(contours):
        if hierarchy[0,i,3] < 0:
            continue
        x, y, w, h = cv2.boundingRect(c)
        if h >= 14 and 1.02 < w/h < 1.8 and .4 < cv2.contourArea(c)/(w*h) < .93:
            cells.append((x + w/2, y + h/2, w, h))
    return cells


def game_grids(image):
    scale = min(1, 1400 / max(image.shape[:2]))
    frame = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image
    hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    gold = cv2.inRange(hsv, (10, 85, 64), (34, 255, 255)) > 0
    grids = []
    for hue in (29, 27):
        cells = gold_cells(hsv, hue)
        groups = [g for g in cell_groups(cells.copy(), 1.68) if len(g) >= 10]
        # An obstruction across a row can split one hive into two groups.
        if len(groups) > 1:
            groups = [g for g in cell_groups(cells, 1.88) if len(g) >= 10]
        for group in groups:
            grid = game_grid(gray, group, scale, gold)
            if grid:
                grids.append(grid)
        if grids:
            break
    return grids


def outline_grids(image):
    results = []
    for group in cell_groups(hexagons(image), 1.38):
        columns = []
        width = median(b[2] for b in group)
        height = median(b[3] for b in group)
        slopes = [(x-cx)/(y-cy) for cx,cy,_,_ in group for x,y,_,_ in group
                  if abs(x-cx) < .35 * width and .75 * height < y-cy < 1.45 * height]
        tilt = median(slopes) if slopes else 0
        centers = []
        for x, y, w, h in group:
            box = (int(x-w/2), int(y-h/2), w, h)
            centers.append((x - tilt*y, y + tilt*x, box))
        for cell in sorted(centers):
            if not columns or cell[0] - median(b[0] for b in columns[-1]) > .4 * width:
                columns.append([])
            columns[-1].append(cell)
        if len(columns) > 5:
            continue
        for column in columns:
            column.sort(key=lambda c: c[1])
        distances = [b[1]-a[1] for col in columns for a,b in zip(col,col[1:])
                     if .75 * height < b[1]-a[1] < 1.45 * height]
        pitch = median(distances) if distances else height
        first = columns[0][0][0]
        offsets = [round((median(c[0] for c in col)-first)/(.84*width)) for col in columns]
        if len(set(offsets)) != len(columns) or max(offsets) > 4:
            offsets = list(range(len(columns)))
        top = min(col[0][1] - (i % 2) * pitch / 2 for i, col in zip(offsets, columns))
        slots = {}
        for i, column in zip(offsets, columns):
            for x, y, box in column:
                row = round((y - top) / pitch - (i % 2) / 2)
                if 0 <= row < 10:
                    slots[row * 5 + i] = box
        if len(slots) >= 3:
            results.append([slots.get(i) for i in range(max(slots) + 1)])
    return results


def find_hives(image):
    grids = game_grids(image) or [(boxes, None) for boxes in outline_grids(image)]
    return sorted(grids, key=lambda item: next(b[0] for b in item[0] if b))


def hive_grids(image):
    return [boxes for boxes, _ in find_hives(image)]


@lru_cache(maxsize=2)
def icons(files):
    templates = []
    for species, filename in files:
        path = IMAGES / filename
        if not path.is_file():
            continue
        icon = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
        if icon is None or icon.ndim != 3 or icon.shape[2] != 4:
            continue
        for width in (20, 24, 28):
            h = round(width * icon.shape[0] / icon.shape[1])
            tile = cv2.resize(icon, (width, h), interpolation=cv2.INTER_AREA)
            yy, xx = np.nonzero(tile[:, :, 3] > 200)
            if len(xx):
                templates.append((species, yy+(32-h)//2, xx+(32-width)//2, tile[yy, xx, 2::-1].astype(np.int16)))
    return templates


def has_star(cell):
    h, w = cell.shape[:2]
    corner = cell[:h//2, :w//2]
    bright = cv2.inRange(corner, (210, 210, 210), (255, 255, 255))
    for contour in cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        _, _, width, height = cv2.boundingRect(contour)
        if min(width, height) < 8 or not .75 < width / height < 1.35:
            continue
        polygon = cv2.approxPolyDP(contour, .025 * cv2.arcLength(contour, True), True)
        if len(polygon) == 10 and len(cv2.convexHull(polygon)) == 5:
            return True
    return False


def read_bee(image, box, templates, lines):
    if not box:
        return CellGuess()
    x,y,w,h = box
    cell = image[y:y+h, x:x+w]
    tile = cv2.resize(cell, (32, 32), interpolation=cv2.INTER_AREA).astype(np.int16)
    errors = {}
    for species, yy, xx, colors in templates:
        distance = np.abs(tile[yy, xx] - colors).mean()
        errors[species] = min(distance, errors.get(species, 256))
    choices = sorted(errors, key=errors.get)[:3]
    name = ""
    if len(choices) > 1 and errors[choices[0]] < 29 and errors[choices[1]] - errors[choices[0]] > 4:
        name = choices[0]
    level = None
    gifted = True if has_star(cell) else None
    for line in lines:
        if x <= line.x + line.width/2 <= x+w and y <= line.y + line.height/2 <= y+h:
            if line.text.strip() in ("★", "☆"):
                gifted = True
            if line.text.isdecimal() and 1 <= int(line.text) <= 99 and line.confidence >= .85:
                level = int(line.text)
    return CellGuess(name, level, gifted, tuple(choices), box)


@lru_cache(maxsize=1)
def face_templates():
    path = IMAGES.parent / "bee_faces.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    return {key: np.float32(samples) for key, samples in rows.items()}


def face_signature(face):
    tile = cv2.resize(face, (24, 24), interpolation=cv2.INTER_AREA)
    shape = np.array([cv2.dct(channel)[:5,:5] for channel in cv2.split(tile.astype(np.float32))])
    shape[:,0,0] = 0
    color = tile.mean((0,1))
    color /= max(color.max(), 1)
    return np.rint(np.r_[color*160, shape.ravel()*100/max(np.linalg.norm(shape), 1)])


def face_details(samples):
    # Ignore the horizontal and vertical lighting gradients in each color channel.
    result = np.array(samples, dtype=np.float32, copy=True)
    shape = result[:,3:]
    channels = shape.reshape(-1, 3, 5, 5)
    channels[:,:,0,1] = channels[:,:,1,0] = 0
    shape *= 100 / np.maximum(np.linalg.norm(shape, axis=1, keepdims=True), 1)
    return result


def rank_faces(signatures, faces, details=False):
    if details:
        signatures = face_details(signatures)
    errors = {}
    for key, samples in faces.items():
        if details:
            samples = face_details(samples)
        distance = np.linalg.norm(signatures[:,None] - samples, axis=2)
        # A second crop should support a match when lighting is ambiguous.
        errors[key] = np.sort(distance.min(axis=1))[:2].mean() if details else distance.min()
    choices = tuple(sorted(errors, key=errors.get)[:3])
    best = errors[choices[0]]
    return choices, best, errors[choices[1]] - best


def read_face(cell, box, faces):
    if not box:
        return CellGuess()
    if len(faces) < 2:
        return CellGuess(options=tuple(faces), box=box)
    signatures = np.float32([face_signature(cell[y:y+46, x:x+46])
                             for y in range(37, 54, 4) for x in range(60, 77, 4)])
    choices, error, gap = rank_faces(signatures, faces)
    if error < 98 and gap > 12:
        return CellGuess(choices[0], options=choices, box=box)
    other, score, lead = rank_faces(signatures, faces, details=True)
    if score < 98 and lead > 10:
        return CellGuess(other[0], options=other, box=box)
    if choices[0] == other[0] and error < 98 and gap > 6 and gap + lead > 10:
        return CellGuess(choices[0], options=choices, box=box)
    # A larger face can lose its eyebrows or mouth in the first crop.
    wide = np.float32([face_signature(cell[y:y+54, x:x+54])
                       for y in range(29, 54, 4) for x in range(49, 74, 4)])
    names, error, gap = rank_faces(wide, faces)
    if names[0] in choices and error < 70 and gap > 12:
        detail, score, lead = rank_faces(wide, faces, details=True)
        if detail[0] == names[0] and score < 70 and lead > 12:
            return CellGuess(names[0], options=names, box=box)
    return CellGuess(options=choices, box=box)


@lru_cache(maxsize=1)
def digit_templates():
    path = IMAGES.parent / "level_digits.json"
    digits = json.loads(path.read_text(encoding="utf-8"))
    return [cv2.idct(np.pad(np.float32(d), ((0,16), (0,12)))) for d in digits]


def read_level(cell):
    gray = cv2.cvtColor(cell, cv2.COLOR_RGB2GRAY).astype(np.float32)
    field = (gray - cv2.GaussianBlur(gray, (0,0), 4))[27:109, 3:93]
    scores = []
    for digit in digit_templates():
        match = cv2.matchTemplate(field, digit, cv2.TM_CCORR_NORMED)
        scores.append(cv2.dilate(match, None))
    scores = np.asarray(scores)
    # Compare a single digit with two digits centered on the same point.
    # Сравниваем одну и две цифры с общим центром надписи.
    single = scores[1:,:,11:-11]
    tens, units = scores[1:,:,:-22], scores[:,:,22:]
    pair = (tens.max(0) + units.max(0)) / 2 + .2
    if abs(single.max() - pair.max()) < .01:
        return
    if single.max() > pair.max():
        digit,y,x = np.unravel_index(single.argmax(), single.shape)
        if single[digit,y,x] > .62:
            return int(digit) + 1
        return
    y,x = np.unravel_index(pair.argmax(), pair.shape)
    left, right = tens[:,y,x], units[:,y,x]
    if min(left.max(), right.max()) > .4:
        return (int(left.argmax())+1)*10 + int(right.argmax())


def read_levels(image, hive):
    visible = [guess for guess in hive if guess.box and not guess.level]
    if not visible:
        return
    images = []
    for guess in visible:
        x,y,w,h = guess.box
        level = image[y+round(h*.3):y+round(h*.7), x+round(w*.02):x+round(w*.37)]
        images.append(cv2.cvtColor(level, cv2.COLOR_RGB2BGR))
    rows, _ = engine().text_rec(images)
    levels = [text if score >= .95 and text.isdecimal() and 1 <= int(text) <= 99 else ""
              for text, score, *_ in rows]
    # A faint first digit can turn 14 into a confident 4.
    # Из-за бледной первой цифры вместо 14 можно уверенно получить 4.
    endings = {text[-1] for text in levels if len(text) == 2}
    endings.update(str(g.level)[-1] for g in hive if g.level and g.level >= 10)
    for guess, text in zip(visible, levels):
        if text and text not in endings:
            guess.level = int(text)


@lru_cache(maxsize=1)
def rim_samples():
    # Scan from the face to the outer frame on each side of a 176 × 136 cell.
    corners = np.float32([(-1,-1), (1,-1), (2,0), (1,1), (-1,1), (-2,0), (-1,-1)])
    corners[:, 0] *= 2/3
    along = np.linspace(.08, .92, 21, dtype=np.float32)
    rays = corners[:-1, None] + along[:, None] * np.diff(corners, axis=0)[:, None]
    radius = np.arange(21, 50, dtype=np.float32)
    return np.float32([88, 68]) + rays.reshape(-1, 1, 2) * radius[:, None]


def rim_colors(cell):
    samples = cv2.remap(cell, rim_samples(), None, cv2.INTER_LINEAR)
    return cv2.split(samples.astype(np.float32))


def yellow_peaks(red, green, blue):
    # Pure yellow has little blue and nearly equal red and green.
    yellow = np.minimum(red, green) - blue - 1.5*np.abs(red-green)
    pairs = np.minimum(yellow[:, :-1], yellow[:, 1:])
    rim = np.percentile(pairs[:, 9:22].max(axis=1), 95)
    edge = np.percentile(pairs[:, 22:].max(axis=1), 95)
    face = np.percentile(pairs[:, :6].max(axis=1), 75)
    return rim, edge, face


def game_gifted(cell, reference=None):
    red, green, blue = rim_colors(cell)
    gold = (red > 100) & (green > .46*red) & (green < .86*red) & (blue < .52*red)
    frame = gold[:, 16:]
    light = np.percentile(np.where(frame, red[:, 16:], 0), 85)
    # Photos of a monitor can give both the gold frame and the yellow stripe a blue cast.
    cast = np.median(blue[:, 16:][frame]) if frame.any() else 0
    bright = np.minimum(red, green) > max(145, .82*light)
    yellow = bright & (red > .89*green) & (green > .91*red - .05*cast) & (blue < .4*green + .5*cast)

    # Look for at least two adjacent yellow pixels across the rim.
    band = yellow[:, 9:23]
    hits = (band[:, :-1] & band[:, 1:]).any(axis=1)
    sides = hits.reshape(6, -1).mean(axis=1)
    glow = np.sort(sides)[-3:].mean()
    background = yellow[:, :7].mean()
    # Linear SVM fitted on eight calibration hives. Leave weak readings unknown.
    score = 1.086 * glow + 1.810 * sides.max() - .677 * background - 1.241
    visible = (frame.reshape(6, -1).mean(axis=1) > .14).sum()
    strong = (sides > .30).sum()
    if score > .35 and background < .82 and strong >= (2 if visible >= 2 else 4):
        # A flat yellow face or a brighter outer reflection can imitate a stripe.
        if visible >= 3 and (background > .35 or yellow[:, 23:].mean() > .05):
            rim, edge, face = yellow_peaks(red, green, blue)
            if rim < edge - 20 and edge < 200:
                return False
            if background > .35 and 180 < face < 250 and rim == face and rim > edge + 20:
                return False
        return True
    if score < -.45 and visible >= 3:
        return False
    if reference is None or visible < 2 or background >= .5:
        return None

    # A reflection on the outer frame can be just as bright as the stripe.
    rim, edge, face = yellow_peaks(red, green, blue)
    if rim >= reference - 25 and rim > edge + 20:
        return True
    if rim <= reference - 40 and rim <= max(edge, face) + 40:
        return False
    return None


def read_gifted(cells):
    gifted = []
    uncertain = []
    for guess, cell in cells:
        guess.gifted = game_gifted(cell)
        if guess.gifted:
            gifted.append(cell)
        elif guess.gifted is None:
            uncertain.append((guess, cell))

    if not uncertain or len(gifted) < 5:
        return
    reference = median(yellow_peaks(*rim_colors(cell))[0] for cell in gifted)
    if reference > 65:
        for guess, cell in uncertain:
            guess.gifted = game_gifted(cell, reference)


def read_game_hive(image, boxes, transform, faces, cancelled):
    board = cv2.warpPerspective(image, transform, (672, 1104), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    hive = []
    visible = []
    for i, box in enumerate(boxes):
        if cancelled.is_set():
            return
        x = 96 + i%5*96
        y = 120 + ((len(boxes)-1)//5 - i//5)*96 - (i%5%2)*48
        cell = board[y-68:y+68, x-88:x+88]
        guess = read_face(cell, box, faces)
        if box:
            guess.level = read_level(cell)
            visible.append((guess, cell))
        hive.append(guess)
    read_gifted(visible)
    if cancelled.is_set():
        return
    read_levels(image, hive)
    return hive


def recognize(image, kind, catalog, cancelled):
    grids = find_hives(image) if kind in ("Auto", "Hive") else []
    game = grids and grids[0][1] is not None
    if cancelled.is_set():
        return
    lines = [] if game else text_lines(image)
    if cancelled.is_set():
        return
    if kind == "Auto":
        kind = "Hive" if grids else detect_kind(lines, catalog)
    hives = []
    if kind == "Hive":
        if game:
            faces = {k:v for k,v in face_templates().items() if k in catalog.bees}
        else:
            templates = icons(tuple((k,b.file) for k,b in catalog.bees.items()))
        for boxes, transform in grids:
            if cancelled.is_set():
                return
            if game:
                hive = read_game_hive(image, boxes, transform, faces, cancelled)
                if hive is None:
                    return
            else:
                hive = [read_bee(image, box, templates, lines) for box in boxes]
            hives.append(hive)
    return Reading(kind, lines, hives)
