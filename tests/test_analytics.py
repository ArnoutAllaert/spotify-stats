from datetime import date

from spotify_stats.analytics import Listening, Period, artist_names, coverage
from spotify_stats.importer import import_history


def test_partial_plays_and_ranking_modes(db, play, archive):
    short = dict(play, ms_played=29999, spotify_track_uri="spotify:track:two",
                 master_metadata_album_artist_name="Artist B", skipped=None)
    import_history(db, archive([play, short, short]))
    stats = Listening(db, coverage(db))
    totals = stats.summary()
    assert totals["attempts"] == 3
    assert totals["streams"] == 1
    assert totals["ms"] == 89998
    assert totals["albums"] == totals["artists"] == totals["tracks"] == 2
    assert stats.ranking("Artists")[0]["name"] == "Artist A"
    assert stats.ranking("Artists", "ms")[0]["name"] == "Artist B"
    assert [row["streams"] for row in stats.ranking("Artists", "ms")] == [0, 1]
    assert list(stats.activity("Day")) == [
        {"period": "2024-01-01", "streams": 1, "attempts": 3, "ms": 89998}
    ]
    assert db.execute("SELECT COUNT(*) FROM plays WHERE skipped IS NULL").fetchone()[0] == 2


def test_skips_count_as_attempts_regardless_of_duration(db, play, archive):
    skips = [dict(play, skipped=True, ms_played=ms) for ms in (0, 29_999, 30_000)]
    import_history(db, archive(skips))
    stats = Listening(db, coverage(db))
    for row in (stats.summary(), next(stats.activity("Day")),
                *(stats.ranking(kind, "attempts")[0] for kind in ("Artists", "Tracks", "Albums"))):
        assert row["streams"] == 1
        assert row["attempts"] == 3
        assert row["ms"] == 59_999


def test_rank_by_attempts_includes_zero_duration(db, play, archive):
    instant = dict(play, skipped=True, ms_played=0, spotify_track_uri="spotify:track:two",
                   master_metadata_album_artist_name="Artist B")
    import_history(db, archive([play, instant, instant]))
    stats = Listening(db, coverage(db))
    assert [r["name"] for r in stats.ranking("Artists", "attempts")] == ["Artist B", "Artist A"]
    assert [r["name"] for r in stats.ranking("Artists", "streams")] == ["Artist A"]
    assert [r["name"] for r in stats.ranking("Artists", "ms")] == ["Artist A"]


def test_artist_selection_and_track_variants(db, play, archive):
    other = dict(play, master_metadata_album_artist_name="Artist B", spotify_track_uri=None)
    alt = dict(play, spotify_track_uri="spotify:track:alternate")
    renamed = dict(play, master_metadata_track_name="New title", ts="2024-01-03T00:00:00Z")
    import_history(db, archive([play, other, alt, renamed]))
    assert artist_names(db) == ["Artist A", "Artist B"]
    stats = Listening(db, coverage(db), artist="Artist A")
    assert stats.summary()["tracks"] == 2
    assert stats.summary()["last_play"].startswith("2024-01-03")
    assert [row["streams"] for row in stats.ranking("Tracks")] == [2, 1]
    assert stats.ranking("Albums")[0]["streams"] == 3
    assert [row["streams"] for row in stats.activity("Day")] == [2, 0, 1]
    assert [row["attempts"] for row in stats.activity("Day")] == [2, 0, 1]


def test_local_calendar_boundaries(db, play, archive):
    assert coverage(db) is None
    stamps = ["2023-12-31T22:59:59Z", "2023-12-31T23:00:00Z",
              "2024-03-31T22:00:00Z", "2024-10-27T00:30:00Z", "2024-10-27T01:30:00Z"]
    import_history(db, archive([dict(play, ts=ts) for ts in stamps]))
    assert coverage(db) == Period(date(2023, 12, 31), date(2024, 10, 27))
    assert not coverage(db).covers(Period.year(2024))
    assert Listening(db, Period.year(2024)).summary()["streams"] == 4
    assert Listening(db, Period.month(2024, 4)).summary()["streams"] == 1
    assert Listening(db, Period.month(2024, 10)).summary()["streams"] == 2
    assert Listening(db, Period.month(2024, 3)).summary()["ms"] == 0
    assert [x["streams"] for x in Listening(db, coverage(db)).activity("Year")] == [1, 4]
    assert len(list(Listening(db, Period.year(2024)).activity("Month"))) == 12


def test_comparison_periods():
    assert Period.month(2024, 3).previous() == Period.month(2024, 2)
    assert Period.year(2025).previous() == Period.year(2024)
    assert Period(date(2024, 3, 1), date(2024, 3, 2)).previous() == Period(
        date(2024, 2, 28), date(2024, 2, 29)
    )
