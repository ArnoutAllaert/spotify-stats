import json
from contextlib import closing
from io import BytesIO
from zipfile import ZipFile

import pytest

from spotify_stats.database import connect


@pytest.fixture
def db():
    with closing(connect(":memory:")) as connection:
        yield connection


@pytest.fixture
def play():
    return {
        "ts": "2024-01-01T12:00:00Z",
        "ms_played": 30000,
        "spotify_track_uri": "spotify:track:one",
        "master_metadata_track_name": "Song",
        "master_metadata_album_artist_name": "Artist A",
        "master_metadata_album_album_name": "Album",
        "skipped": False,
        "ip_addr": "private-field-must-not-be-stored",
    }


@pytest.fixture
def archive():
    def make(*files):
        payload = BytesIO()
        with ZipFile(payload, "w") as z:
            for i, rows in enumerate(files):
                z.writestr(f"History/Streaming_History_Audio_{i}.json",
                           rows if isinstance(rows, bytes) else json.dumps(rows))
            z.writestr("Streaming_History_Video_0.json", "invalid but ignored")
            z.writestr("YourLibrary.json", "[]")
        payload.seek(0)
        return payload
    return make
