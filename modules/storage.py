import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .analysis import compare
from .catalog import CatalogError, Package, unique_keys
from .models import BUNDLED, ROOT, Hive, Profile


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
        with self.DB:
            self._remember(BUNDLED)
        active = self.DB.execute("SELECT id FROM profiles WHERE selected = 1").fetchone()
        if active:
            self.load(active[0])
        else:
            self.create(Profile())

    def profiles(self):
        return self.DB.execute("SELECT id, name FROM profiles ORDER BY id").fetchall()

    def catalog(self, version):
        row = self.DB.execute("SELECT package FROM catalogs WHERE version=?", (version,)).fetchone()
        if not row:
            raise CatalogError(f"Unknown catalog_version: {version}")
        package = Package.from_json(row[0])
        if package.version != version:
            raise CatalogError("Stored catalog version does not match the record.")
        return package

    def _remember(self, catalog):
        result = self.DB.execute("INSERT OR IGNORE INTO catalogs VALUES (?, ?)",
                                 (catalog.version, catalog.to_json()))
        if not result.rowcount and self.catalog(catalog.version) != catalog:
            raise CatalogError(f"Version {catalog.version} already exists with different data.")

    def catalog_versions(self):
        return [row[0] for row in self.DB.execute("""
            SELECT json_extract(data, '$.catalog_version') AS catalog
            FROM history WHERE profile=? GROUP BY catalog ORDER BY MAX(version) DESC
        """, (self.ID,)) if row[0] != self.CATALOG.version]

    def check_update(self, catalog):
        if self.CATALOG.version == catalog.version:
            raise CatalogError("Choose a different catalog version.")
        if self.DB.execute("SELECT 1 FROM catalogs WHERE version=?", (catalog.version,)).fetchone():
            if self.catalog(catalog.version) != catalog:
                raise CatalogError(f"Version {catalog.version} already exists with different data.")
        profile = self.PROFILE.model_copy(update={"catalog_version": catalog.version})
        self._check_draft(catalog)
        return Profile.model_validate(profile, context=catalog)

    def apply_catalog(self, package, expected):
        if expected != (self.ID, self.VERSION):
            raise CatalogError("Profile changed. Preview the catalog again.")
        catalog = Package.from_json(package.to_json())
        profile = self.check_update(catalog)
        self.save(profile, f"Catalog {self.CATALOG.version} → {catalog.version}", catalog=catalog)

    def _check_draft(self, catalog):
        row = self.DB.execute("SELECT hive FROM drafts WHERE profile=?", (self.ID,)).fetchone()
        if row:
            try:
                Hive.model_validate_json(row[0]).check_catalog(catalog)
            except ValueError as error:
                raise CatalogError(f"Draft is incompatible. {error}") from error

    def create(self, profile: Profile, catalog=BUNDLED):
        profile = Profile.model_validate(profile, context=catalog)
        with self.DB:
            self._remember(catalog)
            key = self.DB.execute("INSERT INTO profiles(name, version) VALUES (?, 1)", (profile.name,)).lastrowid
            self.DB.execute("INSERT INTO history(profile, version, action, data) VALUES (?, 1, ?, ?)",
                            (key, "Profile created", profile.model_dump_json()))
        self.load(key)

    def load(self, key):
        row = self.DB.execute("""SELECT p.version, h.data FROM profiles p JOIN history h
            ON p.id = h.profile AND p.version = h.version WHERE p.id = ?""", (key,)).fetchone()
        version, data = row
        catalog = self.catalog(json.loads(data)["catalog_version"])
        profile = Profile.model_validate_json(data, context=catalog)
        with self.DB:
            self.DB.execute("UPDATE profiles SET selected = 0 WHERE selected = 1")
            self.DB.execute("UPDATE profiles SET selected = 1 WHERE id = ?", (key,))
        self.ID, self.VERSION, self.PROFILE, self.CATALOG = key, version, profile, catalog

    def save(self, profile, action, undo=False, discard=False, catalog=None):
        profile = Profile.model_validate(profile, context=catalog or self.CATALOG)
        previous = self.VERSION
        if undo:
            previous = self.DB.execute("SELECT previous FROM history WHERE profile=? AND version=?",
                                       (self.ID, self.previous())).fetchone()[0]
        with self.DB:
            result = self.DB.execute("""UPDATE profiles SET version = version + 1, name = ?
                WHERE id = ? AND version = ?""", (profile.name, self.ID, self.VERSION))
            if result.rowcount != 1:
                raise ValueError("Profile changed in another window. Reopen it to reload.")
            if catalog is not None:
                self._check_draft(catalog)
                self._remember(catalog)
            self.DB.execute("INSERT INTO history(profile, version, previous, action, data) VALUES(?,?,?,?,?)",
                            (self.ID, self.VERSION + 1, previous, action, profile.model_dump_json()))
            if discard:
                self.DB.execute("DELETE FROM drafts WHERE profile=?", (self.ID,))
        self.PROFILE = profile
        if catalog is not None:
            self.CATALOG = catalog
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
        catalog = self.catalog(json.loads(data)["catalog_version"])
        self.save(Profile.model_validate_json(data, context=catalog),
                  f"Restored version {previous}", undo=True, catalog=catalog)

    def history(self):
        return self.DB.execute("""SELECT version, created, action, json_extract(data, '$.catalog_version') FROM history
            WHERE profile=? ORDER BY version DESC""", (self.ID,)).fetchall()

    def draft(self):
        row = self.DB.execute("""SELECT d.hive, h.data FROM drafts d JOIN history h
            ON d.profile=h.profile AND d.version=h.version WHERE d.profile=?""", (self.ID,)).fetchone()
        if row:
            draft = Hive.model_validate_json(row[0])
            draft.check_catalog(self.CATALOG)
            return draft, Hive.model_validate(json.loads(row[1])["hive"]) != self.PROFILE.hive
        return None, False

    def save_draft(self, hive):
        hive.check_catalog(self.CATALOG)
        with self.DB:
            self.DB.execute("""INSERT INTO drafts VALUES (?, ?, ?)
                ON CONFLICT(profile) DO UPDATE SET hive=excluded.hive""",
                (self.ID, self.VERSION, Hive.model_validate(hive).model_dump_json()))

    def discard_draft(self):
        with self.DB:
            self.DB.execute("DELETE FROM drafts WHERE profile=?", (self.ID,))

    def import_file(self, path):
        raw = json.loads(path.read_bytes(), object_pairs_hook=unique_keys)
        if not isinstance(raw, dict):
            raise ValueError("Expected a profile object.")
        for name in ("schema_version", "catalog_version", "name", "hive"):
            if name not in raw:
                raise ValueError(f"Missing field: {name}")
        if not isinstance(raw["catalog_version"], str):
            raise ValueError("Invalid catalog_version.")
        if "catalog" in raw:
            catalog = Package.from_json(json.dumps(raw.pop("catalog")))
        else:
            catalog = self.catalog(raw["catalog_version"])
        data = Profile.model_validate(raw, context=catalog)
        if "cells" not in data.hive.model_fields_set:
            raise ValueError("Missing field: hive.cells")
        if data.amulets:
            compare(data.amulets)
        self.create(data, catalog)

    def export_file(self, path):
        data = self.PROFILE.model_dump(mode="json")
        if self.CATALOG.version != BUNDLED.version:
            data["catalog"] = json.loads(self.CATALOG.to_json())
        path.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
