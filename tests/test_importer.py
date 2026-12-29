from io import BytesIO

import pytest

from spotify_stats.importer import HistoryError, import_history


def test_reimport_and_provenance(db, play, archive):
    payload = archive([dict(play, episode_name="Podcast"), play,
                       dict(play, audiobook_uri="book"), {"ts": play["ts"], "ms_played": 1}])
    result = import_history(db, payload)
    assert (result.added, result.excluded) == (1, 3)
    assert import_history(db, payload).known_files == 1
    assert db.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 1
    row = db.execute("SELECT * FROM plays JOIN imports ON imports.id = plays.import_id").fetchone()
    assert row["filename"] == "Streaming_History_Audio_0.json"
    assert row["row_number"] == 2
    assert row["track_uri"] == play["spotify_track_uri"]
    assert row["skipped"] == 0
    assert len(row["sha256"]) == 64
    dump = "\n".join(db.iterdump())
    assert play["ip_addr"] not in dump
    assert "ip_addr" not in dump


def test_overlap_retains_repeats_and_normalizes_utc(db, play, archive):
    later = dict(play, ts="2024-01-01T12:03:00Z")
    equivalent = dict(play, ts="2024-01-01T13:00:00+01:00")
    assert import_history(db, archive([play, play])).added == 2
    result = import_history(db, archive([equivalent, equivalent, later]))
    assert (result.overlapping, result.added) == (2, 1)
    assert db.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 3


@pytest.mark.parametrize("bad", [
    b"broken json", {}, [None], [{}], [{"ts": "invalid", "spotify_track_uri": "uri", "ms_played": 1}],
    [{"ts": "2024-01-01T10:00:00", "spotify_track_uri": "uri", "ms_played": 1}],
    [{"ts": "2024-01-01T10:00:00Z", "spotify_track_uri": "uri", "ms_played": -1}],
])
def test_bad_row_or_file_rolls_back_whole_batch(db, play, archive, bad):
    import_history(db, archive([play]))
    with pytest.raises(HistoryError):
        import_history(db, archive([dict(play, ms_played=500)], bad))
    assert db.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 1


def test_wrong_archive(db, archive):
    with pytest.raises(HistoryError, match="Extended Streaming History"):
        import_history(db, archive())
    with pytest.raises(HistoryError, match="ZIP"):
        import_history(db, BytesIO(b"bad zip"))
