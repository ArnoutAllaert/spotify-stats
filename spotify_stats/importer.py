"""Read Extended Streaming History without extracting ZIPs or storing raw rows."""

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

from .database import BRUSSELS

AUDIO = "Streaming_History_Audio_*.json"
MAX_FILE_BYTES = 64 * 1024 * 1024


class HistoryError(ValueError):
    """The input is not a usable Spotify history export."""


@dataclass
class ImportResult:
    added: int = 0
    overlapping: int = 0
    excluded: int = 0
    files: int = 0
    known_files: int = 0


def _files(source: Path | BinaryIO):
    if isinstance(source, Path) and source.is_dir():
        for path in sorted(source.glob(AUDIO)):
            if path.stat().st_size > MAX_FILE_BYTES:
                raise HistoryError("Audio JSON exceeds the 64 MiB per-file limit.")
            yield path.name, path.read_bytes()
        return

    with ZipFile(source) as archive:
        for member in archive.infolist():
            path = PurePosixPath(member.filename.replace("\\", "/"))
            if "__MACOSX" in path.parts or not fnmatchcase(path.name, AUDIO):
                continue
            if member.file_size > MAX_FILE_BYTES or member.flag_bits & 1:
                raise HistoryError("Audio JSON is encrypted or exceeds 64 MiB.")
            yield path.name, archive.read(member)


def _records(rows, file_id, result):
    # Match the nth occurrence across files, preserving repeated rows in one file.
    occurrences = Counter()
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise HistoryError(f"Row {number} is not a JSON object.")
        if any(row.get(k) for k in ("episode_name", "spotify_episode_uri",
                                    "audiobook_uri", "audiobook_title", "audiobook_chapter_uri")):
            result.excluded += 1
            continue

        uri = row.get("spotify_track_uri") or None
        track = row.get("master_metadata_track_name") or None
        artist = row.get("master_metadata_album_artist_name") or None
        album = row.get("master_metadata_album_album_name") or None
        if not (uri or track):
            if "ts" not in row or "ms_played" not in row:
                raise HistoryError(f"Row {number} is missing playback fields.")
            result.excluded += 1
            continue
        if any(x is not None and not isinstance(x, str) for x in (uri, track, artist, album)):
            raise HistoryError(f"Invalid track metadata at row {number}.")

        ms = row.get("ms_played")
        skipped = row.get("skipped")
        if type(ms) is not int or not 0 <= ms <= 2**63 - 1:
            raise HistoryError(f"Invalid ms_played at row {number}.")
        if skipped is not None and type(skipped) is not bool:
            raise HistoryError(f"Invalid skipped flag at row {number}.")
        try:
            timestamp = datetime.fromisoformat(row.get("ts"))
            if timestamp.tzinfo is None:
                raise ValueError
            utc = timestamp.astimezone(UTC).isoformat(timespec="microseconds")
            day = timestamp.astimezone(BRUSSELS).date().isoformat()
        except (ValueError, TypeError, OverflowError) as exc:
            raise HistoryError(f"Invalid timestamp at row {number}.") from exc

        key = uri or "metadata:" + json.dumps([track, artist, album])
        identity = (utc, key, ms)
        occurrences[identity] += 1
        yield (file_id, number, utc, day, ms, skipped, uri, track, artist, album,
               key, occurrences[identity])


def _import_file(db, filename, content, result):
    digest = sha256(content).hexdigest()
    if db.execute("SELECT 1 FROM imports WHERE sha256 = ?", (digest,)).fetchone():
        result.known_files += 1
        return
    try:
        rows = json.loads(content)
    except (ValueError, RecursionError) as exc:
        raise HistoryError("Invalid JSON.") from exc
    if not isinstance(rows, list):
        raise HistoryError("Expected a JSON array.")

    file_id = db.execute(
        "INSERT INTO imports (sha256, filename, rows_read) VALUES (?, ?, ?)",
        (digest, filename, len(rows)),
    ).lastrowid
    before = result.excluded
    inserted = db.executemany(
        """INSERT INTO plays
           (import_id, row_number, played_at_utc, local_day, ms_played, skipped,
            track_uri, track, artist, album, track_key, occurrence)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(played_at_utc, track_key, ms_played, occurrence) DO NOTHING""",
        _records(rows, file_id, result),
    ).rowcount
    excluded = result.excluded - before
    overlap = len(rows) - excluded - inserted
    db.execute("UPDATE imports SET excluded = ?, overlapping = ? WHERE id = ?",
               (excluded, overlap, file_id))
    result.files += 1
    result.added += inserted
    result.overlapping += overlap


def import_history(db: sqlite3.Connection, source: Path | BinaryIO) -> ImportResult:
    """Import an entire ZIP or an audio JSON directory in one transaction."""
    result = ImportResult()
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            for filename, content in _files(source):
                try:
                    _import_file(db, filename, content, result)
                except HistoryError as exc:
                    raise HistoryError(f"{filename} — {exc}") from exc
            if not (result.files or result.known_files):
                raise HistoryError(f"No {AUDIO} files found. Choose Extended Streaming History.")
    except BadZipFile as exc:
        raise HistoryError("Invalid or damaged ZIP file.") from exc
    return result
