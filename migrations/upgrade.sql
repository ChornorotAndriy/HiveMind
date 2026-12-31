-- Updates older databases while keeping player data.
-- Обновляет старые базы с сохранением данных игрока.
ALTER TABLE history RENAME TO legacy_records;
ALTER TABLE profiles ADD COLUMN data TEXT NOT NULL DEFAULT '{}';

UPDATE profiles SET data = (
    SELECT data FROM legacy_records
    WHERE profile = profiles.id AND version = profiles.version
);

INSERT INTO drafts (profile, base, hive)
SELECT d.profile, json_extract(r.data, '$.hive'), d.hive
FROM old_drafts d LEFT JOIN legacy_records r
ON r.profile = d.profile AND r.version = d.version;

INSERT INTO profile_catalogs (profile, catalog, last_used)
SELECT profile, json_extract(data, '$.catalog_version'), MAX(version)
FROM legacy_records
WHERE json_extract(data, '$.catalog_version') IS NOT NULL
GROUP BY profile, json_extract(data, '$.catalog_version');

DROP TABLE old_drafts;
