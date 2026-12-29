import json

import pandas as pd
from streamlit.testing.v1 import AppTest

from spotify_stats.dashboard import activity_chart


def dashboard(tmp_path):
    return AppTest.from_string(
        "from pathlib import Path\nfrom spotify_stats.dashboard import main\n"
        f"main(Path({str(tmp_path)!r}))", default_timeout=30
    ).run()


def test_dashboard_zip_reimport(tmp_path, archive, play):
    app = dashboard(tmp_path)
    payload = archive([play]).getvalue()
    app.file_uploader[0].set_value(("history.zip", payload, "application/zip")).run()
    for added in (1, 0):
        app.button[0].click().run()
        assert not app.exception
        assert app.success[0].value.startswith(f"{added} playbacks added")
        assert app.metric[0].value == "1"


def test_local_dashboard(tmp_path, play):
    folder = tmp_path / "my_spotify_data" / "Spotify Extended Streaming History"
    folder.mkdir(parents=True)
    rows = [play, dict(play, ts="2025-03-01T10:00:00Z", ms_played=15000, skipped=True)]
    (folder / "Streaming_History_Audio_0.json").write_text(json.dumps(rows))
    app = dashboard(tmp_path)
    assert not app.exception
    app.button[0].click().run()
    assert not app.exception
    assert app.metric[0].value == "1"
    assert app.dataframe[0].value["Artist"].tolist() == ["Artist A"]
    assert {m.label: m.value for m in app.metric[:3]} == {
        "Streams": "1", "Playback attempts": "2", "Listening time": "45 s"
    }

    def choose(label, value):
        dropdown = next(box for box in app.selectbox if box.label == label)
        dropdown.select(value).run()
        assert not app.exception

    choose("Period", "Year")
    assert app.metric[0].value == "0"
    assert "Partial period" in app.warning[0].value
    assert not app.number_input
    definitions = {m.label: m.help for m in app.metric}
    assert "at least 30 seconds" in definitions["Streams"]
    assert "including skips" in definitions["Playback attempts"]
    assert "15,000 milliseconds" in definitions["Listening time"]
    assert all(definitions[label] for label in ("Tracks", "Artists", "Albums"))
    choose("Artist", "Artist A")
    assert app.title[0].value == "Artist details"
    assert not app.dataframe
    app.radio[0].set_value("Playback attempts").run()
    assert not app.exception
    assert app.dataframe[0].value["Playback attempts"].tolist() == [1]
    assert app.dataframe[0].value["Listening time (s)"].tolist() == [15]
    app.radio[0].set_value("Listening time").run()
    assert not app.exception
    assert app.dataframe[0].value["Track"].tolist() == ["Song"]
    assert app.dataframe[0].value["Streams"].tolist() == [0]
    choose("Period", "Month")
    assert app.metric[0].value == "0"
    choose("Period", "Last 30 days")
    assert app.metric[0].value == "0"
    choose("Period", "Custom dates")
    assert app.metric[0].value == "1"
    assert "45,000 milliseconds" in app.metric[2].help


def test_comparison_counts_skips_separately(tmp_path, archive, play):
    rows = [play, dict(play, ts="2024-02-01T10:00:00Z", ms_played=0, skipped=True),
            dict(play, ts="2024-02-29T10:00:00Z", ms_played=15000, skipped=True)]
    app = dashboard(tmp_path)
    app.file_uploader[0].set_value(("history.zip", archive(rows).getvalue(), "application/zip")).run()
    app.button[0].click().run()
    app.selectbox(key="period").select("Month").run()
    app.checkbox[0].check().run()
    assert not app.exception
    assert [(m.value, m.delta) for m in app.metric[:3]] == [
        ("0", "-1"), ("2", "+1"), ("15 s", "-15 s")
    ]


def test_activity_axes_keep_calendar_buckets_in_order():
    months = pd.DataFrame({"period": ["2026-08", "2026-09", "2026-10", "2026-11"],
                           "streams": [2, 0, 3, 1], "attempts": [3, 2, 3, 1]})
    chart = activity_chart(months, "Month", "streams")
    spec = chart.to_dict()
    assert spec["mark"]["type"] == "bar"
    assert spec["encoding"]["x"]["type"] == "ordinal"
    assert spec["encoding"]["x"]["sort"] is None
    assert chart.data.Month.tolist() == ["Aug 2026", "Sep 2026", "Oct 2026", "Nov 2026"]
    attempts = activity_chart(months, "Month", "attempts")
    assert attempts.data["Playback attempts"].tolist() == [3, 2, 3, 1]

    daily = pd.DataFrame({"period": pd.date_range("2026-08-06", periods=90).astype(str),
                          "ms": 1800000})
    chart = activity_chart(daily, "Day", "ms")
    assert chart.to_dict()["mark"]["type"] == "line"
    assert chart.data.Day.iloc[[0, 26, -1]].tolist() == ["06 Aug", "01 Sep", "03 Nov"]
    assert chart.data["Listening time (h)"].sum() == 45

    daily["period"] = pd.date_range("2025-12-31", periods=90).astype(str)
    assert activity_chart(daily, "Day", "ms").data.Day[:2].tolist() == [
        "31 Dec 2025", "01 Jan 2026"
    ]


def test_show_all_years_from_rolling_window(tmp_path, archive, play):
    app = dashboard(tmp_path)
    rows = [play, dict(play, ts="2026-11-03T11:00:00Z")]
    app.file_uploader[0].set_value(("history.zip", archive(rows).getvalue(), "application/zip")).run()
    app.button[0].click().run()
    app.selectbox(key="period").select("Last 90 days").run()
    app.segmented_control(key="interval").set_value("Year").run()
    assert not app.exception
    assert app.metric[0].value == "1"
    assert any("within one year" in item.value for item in app.caption)
    next(b for b in app.button if b.label == "Show all years").click().run()
    assert not app.exception
    assert app.selectbox(key="period").value == "All time"
    assert app.segmented_control(key="interval").value == "Year"
    assert app.metric[0].value == "2"
    assert len(app.get("vega_lite_chart")) == 1
