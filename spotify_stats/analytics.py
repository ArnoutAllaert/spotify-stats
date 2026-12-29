"""Listening statistics over inclusive Brussels calendar dates."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

DAY = timedelta(days=1)
STREAM_MIN_SECONDS = 30

# Use the same definitions in the overview, rankings and timeline. A skip
# can still be a stream, so the skipped flag never filters these aggregates.
METRICS_SQL = """
    COUNT(*) FILTER (WHERE ms_played >= :threshold) AS streams,
    COUNT(*) AS attempts,
    COALESCE(SUM(ms_played), 0) AS ms
"""


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise ValueError("End date must be on or after start date.")

    @classmethod
    def year(cls, year):
        return cls(date(year, 1, 1), date(year, 12, 31))

    @classmethod
    def month(cls, year, month):
        return cls(date(year, month, 1), date(year, month, monthrange(year, month)[1]))

    def previous(self):
        if self == Period.year(self.start.year):
            return Period.year(self.start.year - 1)
        if self == Period.month(self.start.year, self.start.month):
            last = self.start - DAY
            return Period.month(last.year, last.month)
        return Period(self.start - (self.end - self.start) - DAY, self.start - DAY)

    def covers(self, other):
        return self.start <= other.start and self.end >= other.end


def coverage(db):
    first, last = db.execute("SELECT MIN(local_day), MAX(local_day) FROM plays").fetchone()
    if first:
        return Period(date.fromisoformat(first), date.fromisoformat(last))
    return None


class Listening:
    def __init__(self, db, period, *, artist=None):
        self.db = db
        self.period = period
        self.where = "local_day BETWEEN :start AND :end"
        self.params = dict(start=period.start.isoformat(), end=period.end.isoformat(),
                           threshold=STREAM_MIN_SECONDS * 1000)
        if artist is not None:
            self.where += " AND artist = :artist"
            self.params["artist"] = artist

    def summary(self):
        return dict(self.db.execute(f"""
            SELECT {METRICS_SQL},
                   COUNT(DISTINCT track_key) AS tracks,
                   COUNT(DISTINCT artist) AS artists,
                   COUNT(DISTINCT CASE WHEN album IS NOT NULL
                                       THEN json_array(artist, album) END) AS albums,
                   MIN(played_at_utc) AS first_play, MAX(played_at_utc) AS last_play
            FROM plays WHERE {self.where}
        """, self.params).fetchone())

    def ranking(self, kind, metric="streams", limit=10):
        fields, group, present = {
            "Artists": ("artist AS name", "artist", "artist IS NOT NULL"),
            "Tracks": ("COALESCE(track, track_uri) AS name, artist, track_uri",
                       "track_key", "1"),
            "Albums": ("album AS name, artist", "artist, album", "album IS NOT NULL"),
        }[kind]
        order = {
            "streams": "streams DESC, ms DESC",
            "attempts": "attempts DESC, streams DESC, ms DESC",
            "ms": "ms DESC, streams DESC",
        }[metric]
        # MAX(id) makes SQLite take the display metadata from one consistent
        # row when a track URI has more than one spelling in the export.
        rows = self.db.execute(f"""
            SELECT {fields}, MAX(id) AS record_id, {METRICS_SQL}
            FROM plays WHERE {self.where} AND {present}
            GROUP BY {group} HAVING {metric} > 0
            ORDER BY {order}, name, record_id LIMIT :limit
        """, {**self.params, "limit": limit})
        return [dict(row) for row in rows]

    def activity(self, interval):
        """Include zero-count buckets between the selected endpoints."""
        size = {"Day": 10, "Month": 7, "Year": 4}[interval]
        rows = self.db.execute(f"""
            SELECT substr(local_day, 1, :size) AS bucket, {METRICS_SQL}
            FROM plays WHERE {self.where}
            GROUP BY bucket
        """, {**self.params, "size": size})
        values = {bucket: (streams, attempts, ms) for bucket, streams, attempts, ms in rows}
        day = self.period.start
        while day <= self.period.end:
            label = day.isoformat()[:size]
            streams, attempts, ms = values.get(label, (0, 0, 0))
            yield {"period": label, "streams": streams, "attempts": attempts, "ms": ms}
            if interval == "Year":
                day = date(day.year + 1, 1, 1)
            elif interval == "Month":
                day = Period.month(day.year, day.month).end + DAY
            else:
                day += DAY


def artist_names(db):
    return [row[0] for row in db.execute(
        "SELECT DISTINCT artist FROM plays WHERE artist IS NOT NULL ORDER BY artist COLLATE NOCASE"
    )]
