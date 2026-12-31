# Shows game data updates and lets you restore an earlier version.
# Показывает обновления игровых данных и позволяет вернуть прежнюю версию.
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPlainTextEdit
from pydantic import ValidationError

from .catalog_update import preview_update
from .widgets import Button, Dialog, choice, label, message, pick_file, row


def prepare(parent, store, source):
    busy = Dialog(parent, "Checking Game Data")
    busy.BOX.addWidget(label("Validating the catalog and recalculating this profile…", "muted"))
    busy.BOX.addWidget(Button("Cancel", busy.reject))
    cancelled = Event()
    profile, current = store.PROFILE, store.CATALOG

    def calculate():
        raw = source.read_bytes() if isinstance(source, Path) else source
        return preview_update(profile, current, raw, cancelled)

    worker = ThreadPoolExecutor(max_workers=1)
    future = worker.submit(calculate)
    timer = QTimer(busy)
    timer.timeout.connect(lambda: busy.accept() if future.done() else None)
    timer.start(40)
    accepted = busy.exec()
    timer.stop()
    cancelled.set()
    worker.shutdown(wait=False, cancel_futures=True)
    if accepted:
        return future.result()


def review(parent, store, result, expected, rollback):
    package, edits, effects = result
    store.check_update(package)
    dialog = Dialog(parent, "Review Catalog Changes", 670)
    dialog.BOX.addWidget(label(store.PROFILE.name, "heading", True))
    dialog.BOX.addWidget(label(
        f"{len(package.bees)} bees     {len(package.combos)} combos     {len(package.fields)} fields     "
        f"{len(package.season.quests)} quests     {len(package.book.amulets)} amulet variants", "muted", True))
    details = QPlainTextEdit()
    details.setReadOnly(True)
    details.setPlainText("\n".join([
        "Impact on this profile", *(effects or ["No changes to current results."]),
        "", f"Catalog changes ({len(edits)})", *(edits or ["No changes to game data."])
    ]))
    dialog.BOX.addWidget(details, 1)
    dialog.BOX.addWidget(label("Only this profile will change. Your hive and progress will be kept.", "muted", True))
    def apply():
        try:
            store.apply_catalog(package, expected)
        except sqlite3.Error as error:
            raise ValueError("Could not save the catalog. Your current catalog is still active.") from error

    dialog.actions("Roll Back" if rollback else "Apply Update", apply)
    dialog.resize(740, 510)
    return dialog.exec()


def game_data(parent, store):
    dialog = Dialog(parent, "Game Data", 500)
    dialog.BOX.addWidget(label(store.PROFILE.name, "heading", True))
    dialog.BOX.addWidget(label("Import one catalog JSON file. You can review changes before applying them.", "muted", True))

    def handle(source=None):
        expected = store.ID, store.VERSION
        try:
            if source:
                data = store.catalog(source).to_json()
            else:
                path = pick_file(dialog, "Import Catalog", "Catalog (*.json)")
                if not path:
                    return
                data = Path(path)
            result = prepare(dialog, store, data)
            if result and review(dialog, store, result, expected, bool(source)):
                dialog.accept()
        except ValidationError as error:
            message(dialog, "Catalog Not Applied", error.errors(include_input=False)[0]["msg"])
        except ValueError as error:
            message(dialog, "Catalog Not Applied", str(error)[:300])
        except (OSError, sqlite3.Error):
            message(dialog, "Catalog Not Applied", "Cannot read the file or update the profile database.")

    def export():
        path = pick_file(dialog, "Export Catalog", "Catalog (*.json)", True, "HiveMind-catalog.json")
        if path:
            try:
                Path(path).write_text(store.CATALOG.to_json(indent=2), encoding="utf-8")
            except OSError:
                message(dialog, "Export Catalog", "Cannot write this file. Check the path and permissions.")
                return
            message(dialog, "Export Catalog", "Catalog exported.")

    actions = row(dialog.BOX)
    actions.addWidget(Button("Import Catalog", handle, True))
    actions.addWidget(Button("Export Catalog", export))
    versions = store.catalog_versions()
    dialog.BOX.addWidget(label("Previous catalogs", "heading"))
    if versions:
        line = row(dialog.BOX)
        picker = choice(["Most recent" if i == 0 else f"{i + 1} catalogs ago" for i in range(len(versions))])
        line.addWidget(picker, 1)
        line.addWidget(Button("Review Rollback", lambda: handle(versions[picker.currentIndex()])))
    else:
        dialog.BOX.addWidget(label("No previous catalog for this profile.", "muted"))
    return dialog.exec()
