# Makes test screenshots in memory without using a player's images.
# Создаёт тестовые снимки в памяти без изображений игрока.

from PIL import Image, ImageDraw, ImageFont

from modules.models import BUNDLED, IMAGES


def textshot(*columns):
    image = Image.new("RGB", (520 * len(columns), 430), (22, 24, 28))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arialbd.ttf", 26)
    for i, lines in enumerate(columns):
        for j, line in enumerate(lines):
            draw.text((25 + i*520, 20 + j*49), line, font=font, fill="white")
    return image


def quest_image(counter):
    return textshot(["Bee Bear: Blue Quest", "Collect Blue Pollen", counter + " / 500M", "Goo", "20 / 100"])


def amulet_image():
    return textshot(["Keep", "Supreme Star Amulet", "+25% Blue Pollen", "x2.5 Capacity", "Passive: Pop Star"],
                    ["Replace", "Supreme Star Amulet", "+55% Blue Pollen", "x2.5 Capacity", "Passive: Star Saw"])


def game_board(count=45, hidden=()):
    import cv2
    import numpy as np
    image = np.full((900, 560, 3), (40, 160, 75), np.uint8)
    points = np.array([(-60, 0), (-30, -42), (30, -42), (60, 0), (30, 42), (-30, 42)])
    for i in range(count):
        if i in hidden:
            continue
        x = 100 + i%5*90
        y = 840 - i//5*84 - (i%5%2)*42
        cv2.fillConvexPoly(image, points + (x, y), (255, 175, 5))
        cv2.fillConvexPoly(image, np.int32(points*.8) + (x, y), (90, 240, 255))
        cv2.circle(image, (x, y), 10, (20, 20, 20), -1)
        for color, thickness in [((20, 20, 20), 6), ((255, 255, 255), 3)]:
            cv2.putText(image, "13", (x-54, y+10), cv2.FONT_HERSHEY_SIMPLEX, .95, color, thickness)
    return image


def boards(counts=(37, 37), hidden=()):
    image = Image.new("RGB", (440 * len(counts), 850), (32, 32, 38))
    draw = ImageDraw.Draw(image)
    for j, n in enumerate(counts):
        for i in range(n):
            if (j, i) in hidden:
                continue
            x = 80 + j*440 + (i%5)*67
            y = 70 + i//5*78 + (i%5%2)*39
            points = [(x+dx, y+dy) for dx, dy in [(-40,0), (-20,-35), (20,-35), (40,0), (20,35), (-20,35)]]
            draw.polygon(points, fill=(228, 172, 49), outline=(245, 220, 124), width=2)
            bee = list(BUNDLED.bees.values())[i % len(BUNDLED.bees)]
            with Image.open(IMAGES / bee.file) as original:
                icon = original.convert("RGBA").resize((60, 41))
            image.paste(icon, (x-30, y-20), icon)
    return image
