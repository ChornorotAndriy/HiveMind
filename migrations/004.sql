-- Creates the tables that store HiveMind data.
-- Создаёт таблицы для хранения данных HiveMind.
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    selected INTEGER NOT NULL DEFAULT 0,
    data TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS current_profile ON profiles(selected) WHERE selected = 1;

CREATE TABLE IF NOT EXISTS catalogs (
    version TEXT PRIMARY KEY,
    package TEXT NOT NULL
);

CREATE TABLE profile_catalogs (
    profile INTEGER NOT NULL REFERENCES profiles(id),
    catalog TEXT NOT NULL,
    last_used INTEGER NOT NULL,
    PRIMARY KEY (profile, catalog)
);

CREATE TABLE drafts (
    profile INTEGER PRIMARY KEY REFERENCES profiles(id),
    base TEXT NOT NULL,
    hive TEXT NOT NULL
);

CREATE TABLE plans (
    profile INTEGER PRIMARY KEY REFERENCES profiles(id),
    version INTEGER NOT NULL,
    data TEXT NOT NULL
);
