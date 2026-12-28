CREATE TABLE profiles (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0,
    selected INTEGER NOT NULL DEFAULT 0
);

CREATE UNIQUE INDEX current_profile ON profiles(selected) WHERE selected = 1;

CREATE TABLE history (
    profile INTEGER NOT NULL REFERENCES profiles(id),
    version INTEGER NOT NULL,
    previous INTEGER,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    action TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (profile, version)
);

CREATE TABLE drafts (
    profile INTEGER PRIMARY KEY REFERENCES profiles(id),
    version INTEGER NOT NULL,
    hive TEXT NOT NULL
);
