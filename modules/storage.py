# Saves and loads profiles, hive drafts and swap plans.
# Сохраняет и загружает профили, черновики улья и планы перестановок.
import json
import sqlite3
from pathlib import Path

from .catalog import CatalogError, Package
from .models import BUNDLED, ROOT, Hive, Profile
from .planner import Plan, verify


def migrate(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > 4:
        raise ValueError("This database requires a newer release of HiveMind.")
    if version == 4:
        return
    folder = ROOT / "migrations"
    statements = ["BEGIN IMMEDIATE;"]
    if version:
        statements.append("ALTER TABLE drafts RENAME TO old_drafts;")
    if version == 3:
        statements.append("ALTER TABLE plans RENAME TO old_plans;")
    statements.append((folder / "004.sql").read_text(encoding="utf-8"))
    if version:
        statements.append((folder / "upgrade.sql").read_text(encoding="utf-8"))
    if version == 3:
        statements.append("INSERT INTO plans SELECT profile, version, data FROM old_plans; DROP TABLE old_plans;")
    statements.append("PRAGMA user_version = 4; COMMIT;")
    with db:
        db.executescript("\n".join(statements))


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.DB = sqlite3.connect(path)
        self.DB.execute("PRAGMA foreign_keys = ON")
        migrate(self.DB)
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
            raise CatalogError("The requested catalog is unavailable.")
        package = Package.from_json(row[0])
        if package.version != version:
            raise CatalogError("The saved catalog does not match the requested data.")
        return package

    def _remember(self, catalog):
        result = self.DB.execute("INSERT OR IGNORE INTO catalogs VALUES (?, ?)",
                                 (catalog.version, catalog.to_json()))
        if not result.rowcount and self.catalog(catalog.version) != catalog:
            raise CatalogError("This catalog already exists with different data.")

    def catalog_versions(self):
        return [row[0] for row in self.DB.execute("""
            SELECT catalog FROM profile_catalogs WHERE profile=? AND catalog<>?
            ORDER BY last_used DESC""", (self.ID, self.CATALOG.version))]

    def check_update(self, catalog):
        if self.CATALOG.version == catalog.version:
            raise CatalogError("Choose a different catalog.")
        if self.DB.execute("SELECT 1 FROM catalogs WHERE version=?", (catalog.version,)).fetchone():
            if self.catalog(catalog.version) != catalog:
                raise CatalogError("This catalog already exists with different data.")
        self._check_draft(catalog)
        return self.PROFILE.for_catalog(catalog)

    def apply_catalog(self, package, expected):
        if expected != (self.ID, self.VERSION):
            raise CatalogError("Profile changed. Preview the catalog again.")
        catalog = Package.from_json(package.to_json())
        profile = self.check_update(catalog)
        self.save(profile, catalog=catalog)

    def _check_draft(self, catalog):
        row = self.DB.execute("SELECT hive FROM drafts WHERE profile=?", (self.ID,)).fetchone()
        if row:
            try:
                Hive.model_validate_json(row[0]).check_catalog(catalog)
            except ValueError as error:
                raise CatalogError(f"Draft is incompatible. {error}") from error

    def create(self, profile: Profile):
        profile = Profile.model_validate(profile, context=BUNDLED)
        with self.DB:
            key = self.DB.execute("INSERT INTO profiles(name, version, data) VALUES (?, 1, ?)",
                                  (profile.name, profile.model_dump_json())).lastrowid
        self.load(key)

    def load(self, key):
        version, data = self.DB.execute("SELECT version, data FROM profiles WHERE id=?", (key,)).fetchone()
        catalog = self.catalog(json.loads(data)["catalog_version"])
        profile = Profile.model_validate_json(data, context=catalog)
        with self.DB:
            self.DB.execute("UPDATE profiles SET selected = 0 WHERE selected = 1")
            self.DB.execute("UPDATE profiles SET selected = 1 WHERE id = ?", (key,))
        self.ID, self.VERSION, self.PROFILE, self.CATALOG = key, version, profile, catalog

    def save(self, profile, *, discard=False, catalog=None, step=None):
        profile = Profile.model_validate(profile, context=catalog or self.CATALOG)
        with self.DB:
            result = self.DB.execute("""UPDATE profiles SET version = version + 1, name = ?, data = ?
                WHERE id = ? AND version = ?""", (profile.name, profile.model_dump_json(), self.ID, self.VERSION))
            if result.rowcount != 1:
                raise ValueError("Profile changed in another window. Reopen it to reload.")
            if catalog is not None:
                self._check_draft(catalog)
                self._remember(catalog)
                self.DB.execute("""INSERT INTO profile_catalogs(profile, catalog, last_used) VALUES(?,?,?)
                    ON CONFLICT(profile, catalog) DO UPDATE SET last_used=excluded.last_used""",
                    (self.ID, self.CATALOG.version, self.VERSION))
            if discard:
                self.DB.execute("DELETE FROM drafts WHERE profile=?", (self.ID,))
            if step is not None:
                old, new = step
                if new is None:
                    result = self.DB.execute("DELETE FROM plans WHERE profile=? AND version=? AND data=?",
                                             (self.ID, self.VERSION, old.model_dump_json()))
                else:
                    result = self.DB.execute("""UPDATE plans SET version=?, data=?
                        WHERE profile=? AND version=? AND data=?""",
                        (self.VERSION + 1, new.model_dump_json(), self.ID, self.VERSION, old.model_dump_json()))
                if result.rowcount != 1:
                    raise ValueError("Plan changed. Reopen the plan before confirming.")
        self.PROFILE = profile
        if catalog is not None:
            self.CATALOG = catalog
        self.VERSION += 1

    def draft(self):
        row = self.DB.execute("SELECT hive, base FROM drafts WHERE profile=?", (self.ID,)).fetchone()
        if row:
            draft = Hive.model_validate_json(row[0])
            draft.check_catalog(self.CATALOG)
            return draft, Hive.model_validate_json(row[1]) != self.PROFILE.hive
        return None, False

    def save_draft(self, hive):
        hive.check_catalog(self.CATALOG)
        with self.DB:
            self.DB.execute("""INSERT INTO drafts(profile, base, hive) VALUES (?, ?, ?)
                ON CONFLICT(profile) DO UPDATE SET base=excluded.base, hive=excluded.hive""",
                (self.ID, self.PROFILE.hive.model_dump_json(), Hive.model_validate(hive).model_dump_json()))

    def discard_draft(self):
        with self.DB:
            self.DB.execute("DELETE FROM drafts WHERE profile=?", (self.ID,))

    def plan(self):
        row = self.DB.execute("SELECT version, data FROM plans WHERE profile=?", (self.ID,)).fetchone()
        if not row:
            return None, False
        plan = Plan.model_validate_json(row[1])
        return plan, row[0] != self.VERSION or plan.at(plan.done) != self.PROFILE.hive

    def keep_plan(self, plan, expected):
        if expected != (self.ID, self.VERSION):
            raise ValueError("Profile changed. Recalculate the plan.")
        verify(plan, self.PROFILE, self.CATALOG)
        with self.DB:
            result = self.DB.execute("""INSERT INTO plans (profile, version, data)
                SELECT id, version, ? FROM profiles WHERE id=? AND version=?
                ON CONFLICT(profile) DO UPDATE SET version=excluded.version, data=excluded.data""",
                (plan.model_dump_json(), self.ID, self.VERSION))
            if not result.rowcount:
                raise ValueError("Profile changed in another window. Reopen the profile.")

    def stop_plan(self, plan, discard=False):
        with self.DB:
            if discard:
                self.DB.execute("DELETE FROM plans WHERE profile=? AND data=?", (self.ID, plan.model_dump_json()))
            else:
                paused = plan.model_copy(update={"paused": True})
                self.DB.execute("UPDATE plans SET data=? WHERE profile=? AND data=?",
                                (paused.model_dump_json(), self.ID, plan.model_dump_json()))

    def confirm_swap(self, plan):
        saved, stale = self.plan()
        if stale or saved != plan or plan.paused or plan.done >= len(plan.steps):
            raise ValueError("Plan is outdated or paused. Check the hive and recalculate.")
        stock = self.PROFILE.swappers
        if stock is not None and stock < len(plan.steps) - plan.done:
            raise ValueError("Insufficient Slot-Swapper stock for the remaining steps.")
        updated = plan.at(plan.done + 1)
        combos = self.PROFILE.checked_combos(updated, self.CATALOG)
        if any(combos[k].active != self.PROFILE.combos[k].active for k in plan.required):
            raise ValueError("A required combo would be broken.")
        profile = self.PROFILE.model_copy(update={"hive": updated, "combos": combos,
                                                 "swappers": stock - 1 if stock is not None else None})
        next_step = plan.model_copy(update={"done": plan.done + 1})
        if plan.returning and next_step.done == len(plan.steps):
            next_step = None
        self.save(profile, step=(plan, next_step))
        return next_step
