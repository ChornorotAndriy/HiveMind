import sqlite3
from datetime import datetime
from pathlib import Path

from .analysis import compare
from .models import ROOT, Hive, Profile


def migrate(db, path: Path):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    files = sorted((ROOT / "migrations").glob("*.sql"))
    if version > len(files):
        raise ValueError("This database requires a newer version of HiveMind.")
    if version < len(files) and path.stat().st_size:
        backup = path.with_suffix(f".{datetime.now():%Y%m%d-%H%M%S-%f}.bak")
        copy = sqlite3.connect(backup)
        try:
            db.backup(copy)
        finally:
            copy.close()
    for i, file in enumerate(files[version:], version + 1):
        with db:
            db.executescript(f"BEGIN;\n{file.read_text(encoding='utf-8')}\nPRAGMA user_version = {i};\nCOMMIT;")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.DB = sqlite3.connect(path)
        self.DB.execute("PRAGMA foreign_keys = ON")
        migrate(self.DB, path)
        active = self.DB.execute("SELECT id FROM profiles WHERE selected = 1").fetchone()
        if active:
            self.load(active[0])
        else:
            self.create(Profile())

    def profiles(self):
        return self.DB.execute("SELECT id, name FROM profiles ORDER BY id").fetchall()

    def create(self, profile: Profile):
        profile = Profile.model_validate(profile)
        with self.DB:
            key = self.DB.execute("INSERT INTO profiles(name, version) VALUES (?, 1)", (profile.name,)).lastrowid
            self.DB.execute("INSERT INTO history(profile, version, action, data) VALUES (?, 1, ?, ?)",
                            (key, "Profile created", profile.model_dump_json()))
        self.load(key)

    def load(self, key):
        row = self.DB.execute("""SELECT p.version, h.data FROM profiles p JOIN history h
            ON p.id = h.profile AND p.version = h.version WHERE p.id = ?""", (key,)).fetchone()
        version, data = row
        profile = Profile.model_validate_json(data)
        with self.DB:
            self.DB.execute("UPDATE profiles SET selected = 0 WHERE selected = 1")
            self.DB.execute("UPDATE profiles SET selected = 1 WHERE id = ?", (key,))
        self.ID, self.VERSION, self.PROFILE = key, version, profile

    def save(self, profile, action, undo=False, discard=False):
        profile = Profile.model_validate(profile)
        previous = self.VERSION
        if undo:
            previous = self.DB.execute("SELECT previous FROM history WHERE profile=? AND version=?",
                                       (self.ID, self.previous())).fetchone()[0]
        with self.DB:
            result = self.DB.execute("""UPDATE profiles SET version = version + 1, name = ?
                WHERE id = ? AND version = ?""", (profile.name, self.ID, self.VERSION))
            if result.rowcount != 1:
                raise ValueError("Profile changed in another window. Reopen it to reload.")
            self.DB.execute("INSERT INTO history(profile, version, previous, action, data) VALUES(?,?,?,?,?)",
                            (self.ID, self.VERSION + 1, previous, action, profile.model_dump_json()))
            if discard:
                self.DB.execute("DELETE FROM drafts WHERE profile=?", (self.ID,))
        self.PROFILE = profile
        self.VERSION += 1

    def previous(self):
        return self.DB.execute("SELECT previous FROM history WHERE profile=? AND version=?",
                               (self.ID, self.VERSION)).fetchone()[0]

    def undo(self):
        previous = self.previous()
        if previous is None:
            raise ValueError("No earlier changes.")
        data = self.DB.execute("SELECT data FROM history WHERE profile=? AND version=?",
                               (self.ID, previous)).fetchone()[0]
        self.save(Profile.model_validate_json(data), f"Restored version {previous}", undo=True)

    def history(self):
        return self.DB.execute("""SELECT version, created, action FROM history
            WHERE profile=? ORDER BY version DESC""", (self.ID,)).fetchall()

    def draft(self):
        row = self.DB.execute("""SELECT d.hive, h.data FROM drafts d JOIN history h
            ON d.profile=h.profile AND d.version=h.version WHERE d.profile=?""", (self.ID,)).fetchone()
        if row:
            return Hive.model_validate_json(row[0]), Profile.model_validate_json(row[1]).hive != self.PROFILE.hive
        return None, False

    def save_draft(self, hive):
        with self.DB:
            self.DB.execute("""INSERT INTO drafts VALUES (?, ?, ?)
                ON CONFLICT(profile) DO UPDATE SET hive=excluded.hive""",
                (self.ID, self.VERSION, Hive.model_validate(hive).model_dump_json()))

    def discard_draft(self):
        with self.DB:
            self.DB.execute("DELETE FROM drafts WHERE profile=?", (self.ID,))

    def import_file(self, path):
        raw = path.read_bytes()
        data = Profile.model_validate_json(raw)
        for name in ("schema_version", "catalog_version", "name", "hive"):
            if name not in data.model_fields_set:
                raise ValueError(f"Missing field: {name}")
        if "cells" not in data.hive.model_fields_set:
            raise ValueError("Missing field: hive.cells")
        if data.amulets:
            compare(data.amulets)
        self.create(data)

    def export_file(self, path):
        path.write_text(self.PROFILE.model_dump_json(indent=4), encoding="utf-8")
