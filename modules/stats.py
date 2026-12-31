# Records honey earnings and shows them on a chart.
# Записывает добычу мёда и показывает её на графике.
from datetime import datetime

from PySide6.QtCore import Qt, QPointF, QRectF, QDate
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDateEdit, QLineEdit, QSpinBox, QWidget

from .analysis import amount, honey_stats, short
from .models import HoneyEntry
from .widgets import Button, Dialog, form, label, panel, row, scroll


class HoneyChart(QWidget):
    def __init__(self, points, detail):
        super().__init__()
        self.POINTS = points
        self.DETAIL = detail
        self.setMinimumHeight(176)
        self.setMouseTracking(True)
        self.INDEX = len(points) - 1
        self.select(self.INDEX)

    def select(self, index):
        self.INDEX = index
        name, honey, avg = self.POINTS[index]
        value = f"{honey:,}" if honey is not None else "No entry"
        self.DETAIL.setText(f"{name}    ·    {value}    ·    Average   {short(avg)}")
        self.update()

    def mouseMoveEvent(self, event):
        pos = (event.position().x() - 65) / max(1, self.width() - 75)
        if 0 <= pos < 1:
            self.select(int(pos * len(self.POINTS)))

    def mousePressEvent(self, event):
        self.mouseMoveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top = max(1, max(v or 0 for name, v, avg in self.POINTS))
        h = self.height() - 44
        w = (self.width() - 75) / len(self.POINTS)
        for step in range(3):
            y = 15 + step * h / 2
            p.setPen(QColor("#303036"))
            p.drawLine(QPointF(65, y), QPointF(self.width() - 10, y))
            p.setPen(QColor("#ababba"))
            p.drawText(QRectF(0, y - 10, 60, 20), Qt.AlignVCenter, short(top * (2 - step) / 2))
        previous = None
        for i, (key, value, avg) in enumerate(self.POINTS):
            x = 65 + w * (i + .5)
            if value is not None:
                height = max(2, h * value / top)
                p.fillRect(QRectF(x - .32 * w, 15 + h - height, .64 * w, height),
                           QColor("#ae7216" if i == self.INDEX else "#684915"))
            if i % max(1, int(70 / w) + 1) == 0:
                p.setPen(QColor("#ababba"))
                p.drawText(QRectF(x - 36, h + 22, 72, 20), Qt.AlignCenter, key)
            if avg is None:
                previous = None
                continue
            point = QPointF(x, 15 + h * (1 - avg / top))
            p.setPen(QPen(QColor("#f7b243"), 2))
            if previous is not None:
                p.drawLine(previous, point)
            p.setBrush(QColor("#f7b243"))
            p.drawEllipse(point, 2.5, 2.5)
            previous = point
        p.end()


def edit_entry(window, entry=None):
    entries = window.STORE.PROFILE.entries.copy()
    current = entry.hour.astimezone() if entry else datetime.now().astimezone()
    latest = max(entries, key=lambda e: e.hour).session if entries else "Session 1"
    dialog = Dialog(window, "Edit Entry" if entry else "Add Entry")
    grid = form(dialog.BOX)
    session = QLineEdit(entry.session if entry else latest)
    day = QDateEdit(QDate(current.year, current.month, current.day))
    day.setDisplayFormat("yyyy-MM-dd")
    hour = QSpinBox()
    hour.setRange(0, 23)
    hour.setValue(current.hour)
    hour.setSuffix(":00")
    honey = QLineEdit(str(entry.honey) if entry else "")
    honey.setPlaceholderText("e.g. 1.25B")
    minutes = QSpinBox()
    minutes.setRange(0, 60)
    minutes.setValue(entry.minutes if entry else 60)
    for title, item in (("Session", session), ("Date", day), ("Local hour", hour), ("Honey earned", honey), ("Minutes farmed", minutes)):
        grid.addRow(title, item)
    def save():
        time = datetime.combine(day.date().toPython(), datetime.min.time()).replace(hour=hour.value()).astimezone()
        item = HoneyEntry(session=session.text(), hour=time, honey=amount(honey.text()), minutes=minutes.value())
        if any(e is not entry and e.hour == item.hour for e in entries):
            raise ValueError("This hour already has an entry. Edit the existing entry instead.")
        if entry:
            entries[entries.index(entry)] = item
        else:
            entries.append(item)
        window.change(entries=entries)
    dialog.actions("Save Entry", save)
    dialog.exec()


def render_stats(window, parent):
    profile = window.STORE.PROFILE
    bar = row(parent, 0)
    periods = {"Session": "Honey this session", "Today": "Honey today", "7 days": "Honey in 7 days"}
    def switch(name):
        window.PERIOD = name
        window.render()
    for name in periods:
        bar.addWidget(Button(name, lambda p=name: switch(p), name == window.PERIOD), 1)
    bar.addSpacing(14)
    bar.addWidget(Button("Add Entry", lambda: edit_entry(window), True))
    cards = scroll(parent)
    total, minutes, rate, points = honey_stats(profile.entries, window.PERIOD)
    summary = panel(cards)
    summary.addWidget(label(periods[window.PERIOD], "muted"))
    main = row(summary)
    main.addWidget(label(short(total) if points else "—", "title"), 1)
    main.addWidget(label(f"Per hour   {short(rate)}      Farmed   {minutes // 60} h {minutes % 60} m" if points else "No records for this period", "muted"))
    unit = "day" if window.PERIOD == "7 days" else "hour"
    chart = panel(cards, f"Honey per {unit}")
    if points:
        chart.addWidget(label(f"▰  Each {unit}        ━  3-{unit} average", "gold"))
        detail = label("", "muted")
        chart.addWidget(HoneyChart(points, detail))
        chart.addWidget(detail)
    else:
        chart.addWidget(label("Add an hourly entry to start tracking honey and time farmed.", "muted"))
    if profile.entries:
        entries = panel(cards, "All entries")
        for entry in sorted(profile.entries, key=lambda e: e.hour, reverse=True):
            line = row(entries)
            line.addWidget(label(f"{entry.hour.astimezone():%Y-%m-%d  %H:%M}     {entry.session}", "muted", True), 1)
            line.addWidget(label(f"{short(entry.honey)}    ·    {entry.minutes} min"))
            line.addWidget(Button("Edit", lambda e=entry: edit_entry(window, e)))
    cards.addStretch()
