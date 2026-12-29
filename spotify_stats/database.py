"""SQLite storage for Spotify Extended Streaming History."""

import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

BRUSSELS = ZoneInfo("Europe/Brussels")

SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY,
    sha256 TEXT UNIQUE NOT NULL,
    filename TEXT NOT NULL,
    imported_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rows_read INTEGER NOT NULL,
    excluded INTEGER NOT NULL DEFAULT 0,
    overlapping INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS plays (
    id INTEGER PRIMARY KEY,
    import_id INTEGER NOT NULL REFERENCES imports(id),
    row_number INTEGER NOT NULL,
    played_at_utc TEXT NOT NULL,
    local_day TEXT NOT NULL,
    ms_played INTEGER NOT NULL CHECK (ms_played >= 0),
    skipped INTEGER CHECK (skipped IN (0, 1)),
    track_uri TEXT,
    track TEXT,
    artist TEXT,
    album TEXT,
    track_key TEXT NOT NULL,
    occurrence INTEGER NOT NULL,
    UNIQUE (played_at_utc, track_key, ms_played, occurrence)
);

CREATE INDEX IF NOT EXISTS plays_by_day ON plays(local_day);
CREATE INDEX IF NOT EXISTS plays_by_artist ON plays(artist, local_day);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db
