"""Streamlit UI. Run from the repository root with streamlit run app.py."""

import sqlite3
from calendar import month_name
from contextlib import closing
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

from .analytics import DAY, STREAM_MIN_SECONDS, Listening, Period, artist_names, coverage
from .database import BRUSSELS, connect
from .importer import AUDIO, HistoryError, import_history

HOUR = 3_600_000
METRICS = {"Streams": "streams", "Playback attempts": "attempts", "Listening time": "ms"}
METRIC_HELP = {
    "streams": f"Each playback lasting at least {STREAM_MIN_SECONDS} seconds counts as one stream, "
               "even if you skipped the track afterward.",
    "attempts": "Every recorded playback counts once, including skips and attempts lasting zero seconds.",
    "ms": "Total time you listened, including every millisecond played before a skip.",
    "tracks": "Distinct tracks across all attempts, including skips. Different Spotify track IDs count separately.",
    "artists": "Distinct album artist names across all attempts. The export can omit featured artists.",
    "albums": "Distinct combinations of album title and album artist across all attempts, including skips.",
}


def dates(period):
    return f"{period.start:%d %b %Y} – {period.end:%d %b %Y}"


def import_panel(db, root):
    local = root / "my_spotify_data" / "Spotify Extended Streaming History"
    count = len(list(local.glob(AUDIO)))
    source = None
    if count:
        st.caption(f"Found {count} audio history files in my_spotify_data.")
        if st.button("Import local history", type="primary"):
            source = local
    upload = st.file_uploader("Extended Streaming History ZIP", type=["zip"])
    if upload is not None and st.button("Import ZIP", type="primary"):
        source = upload
    if source is not None:
        try:
            with st.spinner("Reading music history…"):
                result = import_history(db, source)
        except (HistoryError, OSError, sqlite3.Error, NotImplementedError) as exc:
            st.error(f"Import failed. No changes saved. {exc}")
        else:
            st.success(f"{result.added:,} playbacks added · {result.files} new files")
            st.caption(f"{result.known_files} known files skipped · "
                       f"{result.overlapping:,} overlapping rows · "
                       f"{result.excluded:,} non-music or unidentified rows")
    st.caption("Stored locally in data/spotify.sqlite3. This folder may sync with OneDrive.")


def choose_period(bounds):
    choice = st.selectbox("Period", ["All time", "Year", "Month", "Last 30 days",
                                     "Last 90 days", "Custom dates"], key="period")
    if choice in ("Year", "Month"):
        year = st.selectbox("Year", range(bounds.end.year, bounds.start.year - 1, -1))
        if choice == "Year":
            return Period.year(year)
        first = bounds.start.month if year == bounds.start.year else 1
        last = bounds.end.month if year == bounds.end.year else 12
        month = st.selectbox("Month", range(last, first - 1, -1),
                             format_func=lambda m: month_name[m])
        return Period.month(year, month)
    if choice.startswith("Last"):
        st.caption("Ends on the last recorded day.")
        days = 30 if choice == "Last 30 days" else 90
        return Period(bounds.end - (days - 1) * DAY, bounds.end)
    if choice == "Custom dates":
        selected = st.date_input("Start and end", (bounds.start, bounds.end),
                                 min_value=bounds.start, max_value=bounds.end,
                                 format="DD/MM/YYYY")
        if len(selected) != 2:
            st.info("Select both dates to continue.")
            st.stop()
        return Period(*selected)
    return bounds


def duration(ms, *, signed=False):
    sign = "+" if signed else ""
    if abs(ms) < 60_000:
        return f"{ms / 1000:{sign},.3f}".rstrip("0").rstrip(".") + " s"
    if abs(ms) < HOUR:
        return f"{ms / 60_000:{sign},.1f} min"
    return f"{ms / HOUR:{sign},.1f} h"


def metrics(current, previous):
    counts = {"Tracks": "tracks", "Artists": "artists", "Albums": "albums"}
    for col, (label, field) in zip(st.columns(3) + st.columns(3), (METRICS | counts).items()):
        amount = current[field]
        change = amount - previous[field] if previous else None
        if field == "ms":
            value = duration(amount)
            delta = duration(change, signed=True) if previous else None
        else:
            value = f"{amount:,}"
            delta = f"{change:+,}" if previous else None
        help_text = METRIC_HELP[field]
        if field == "ms":
            help_text += f"\n\nYou listened for {amount:,} milliseconds in this period."
        col.metric(label, value, delta, border=label in METRICS, help=help_text)


def display_metric(frame, metric):
    if metric == "ms":
        if frame.ms.max() < 60_000:
            return "Listening time (s)", frame.ms / 1000
        return "Listening time (h)", frame.ms / HOUR
    label = "Streams" if metric == "streams" else "Playback attempts"
    return label, frame[metric]


def activity_chart(frame, interval, metric):
    # The query already supplies every calendar bucket in chronological order.
    # Keep these as categories so the browser cannot add ticks or shift dates.
    label, values = display_metric(frame, metric)
    frame = frame.copy()
    frame[label] = values
    pattern = {"Day": "%d %b", "Month": "%b %Y", "Year": "%Y"}[interval]
    if interval == "Day" and frame.period.iloc[0][:4] != frame.period.iloc[-1][:4]:
        pattern = "%d %b %Y"
    frame[interval] = pd.to_datetime(frame.period).dt.strftime(pattern)
    axis = alt.Axis(title=None, labelAngle=0, labelOverlap="greedy", labelSeparation=16,
                    labelPadding=10, ticks=False)
    chart = alt.Chart(frame).encode(
        x=alt.X(interval, type="ordinal", sort=None, axis=axis),
        y=alt.Y(label, type="quantitative", scale=alt.Scale(zero=True),
                axis=alt.Axis() if metric == "ms" else alt.Axis(tickMinStep=1)),
        tooltip=[alt.Tooltip(interval, type="ordinal"),
                 alt.Tooltip(label, type="quantitative", format=",.3f" if metric == "ms" else ",.0f")],
    ).properties(height=250)
    if interval == "Day" and len(frame) > 80:
        return chart.mark_line(color="#48DC99", strokeWidth=2)
    return chart.mark_bar(color="#48DC99", cornerRadiusTopLeft=3, cornerRadiusTopRight=3,
                          width=alt.ExprRef(expr=f"min(96, width * 0.7 / {len(frame)})"))


def show_all_years():
    st.session_state.period = "All time"


def activity(stats, metric, bounds):
    heading, selector = st.columns([3, 2])
    heading.subheader("Listening over time")
    default = "Day" if (stats.period.end - stats.period.start).days < 62 else "Month"
    interval = selector.segmented_control("Group activity by", ["Day", "Month", "Year"],
                                          default=default, key="interval",
                                          label_visibility="collapsed") or default
    period = stats.period
    frame = pd.DataFrame(stats.activity(interval))
    if interval == "Year" and (period.start.year > bounds.start.year or period.end.year < bounds.end.year):
        selector.button("Show all years", on_click=show_all_years,
                        help="Set the dashboard period to All time.")
    if len(frame) == 1:
        row = frame.iloc[0]
        if metric == "ms":
            total = duration(row.ms)
        else:
            unit = "stream" if metric == "streams" else "playback attempt"
            total = f"{row[metric]:,} {unit}" + ("" if row[metric] == 1 else "s")
        heading.write(f"**{total}** · {dates(period)}")
        if interval != "Day":
            heading.caption(f"The selected dates fall within one {interval.lower()}. "
                            "Choose a shorter interval to see the trend.")
        return
    st.caption(f"{dates(period)} · Grouped by {interval.lower()}")
    st.altair_chart(activity_chart(frame, interval, metric), width="stretch")


def rankings(stats, metric, artist):
    st.subheader("Rankings")
    left, right = st.columns([3, 1])
    options = ["Tracks", "Albums"] if artist else ["Artists", "Tracks", "Albums"]
    kind = left.segmented_control("Rank", options, default=options[0],
                                  label_visibility="collapsed") or options[0]
    limit = right.selectbox("Rows", [10, 25, 50, 100], format_func=lambda n: f"Top {n}",
                            label_visibility="collapsed")
    rows = stats.ranking(kind, metric, limit)
    if not rows:
        st.info("No results for this ranking. Try playback attempts or a different period.")
        return
    frame = pd.DataFrame(rows)
    table = pd.DataFrame({"#": range(1, len(rows) + 1), kind[:-1]: frame.name})
    if "artist" in frame and not artist:
        table["Artist"] = frame.artist
    config = {}
    for field in METRICS.values():
        label, table_values = display_metric(frame, field)
        table[label] = table_values
        if field == metric:
            config[label] = st.column_config.ProgressColumn(
                help=METRIC_HELP[field],
                min_value=0, max_value=float(table_values.max()),
                format="%.3f" if field == "ms" else "%d",
            )
        else:
            config[label] = st.column_config.NumberColumn(
                help=METRIC_HELP[field], format="%.3f" if field == "ms" else "%d",
            )
    if kind == "Tracks":
        table["URI"] = frame.track_uri
    st.dataframe(table, hide_index=True, column_config=config)
    if kind == "Artists":
        st.caption("Select an artist in the sidebar to explore their tracks and listening history.")


def dashboard(db, root):
    with st.sidebar:
        st.header("Spotify Stats")
        with st.expander("Import history", expanded=coverage(db) is None):
            import_panel(db, root)
        bounds = coverage(db)
        if not bounds:
            st.caption("Only music from Extended Streaming History is supported.")
        else:
            st.caption(f"Recorded history · {dates(bounds)}")
            artist = st.selectbox("Artist", artist_names(db), index=None, placeholder="All artists")
            period = choose_period(bounds)
            compare = period != bounds and st.checkbox("Compare with previous period")
            metric = METRICS[st.radio("Rank and chart by", list(METRICS))]

    if not bounds:
        st.title("Your listening history")
        st.write("Open **Import history** in the sidebar to get started.")
        st.info("Choose your Extended Streaming History ZIP or import the detected local files. "
                "The dashboard skips podcasts, audiobooks and video history.")
        return

    st.title("Artist details" if artist else "Listening overview")
    if artist:
        st.text(artist)
    st.caption(f"{dates(period)}  ·  Europe/Brussels")
    if not bounds.covers(period):
        st.warning(f"Partial period. Recorded history runs from {dates(bounds)}.")
    # Avoid showing days beyond the export as zero listening time.
    covered = Period(max(bounds.start, period.start), min(bounds.end, period.end))
    stats = Listening(db, covered, artist=artist)
    current = stats.summary()
    if not current["attempts"]:
        st.info("No playback records for this selection.")
        return

    previous = None
    if compare:
        prior = period.previous()
        if bounds.covers(prior):
            previous = Listening(db, prior, artist=artist).summary()
            st.caption(f"Changes compared with {dates(prior)}")
        else:
            st.warning(f"Comparison unavailable. History does not cover all of {dates(prior)}.")
    metrics(current, previous)
    if artist:
        first, last = (datetime.fromisoformat(current[key]).astimezone(BRUSSELS)
                       for key in ("first_play", "last_play"))
        st.caption(f"First recorded in selection · {first:%d %b %Y, %H:%M}   /   "
                   f"Last recorded · {last:%d %b %Y, %H:%M}")
    activity(stats, metric, bounds)
    rankings(stats, metric, artist)


def main(root):
    st.set_page_config(page_title="Spotify Stats", page_icon="🎧", layout="wide")
    folder = root / "data"
    folder.mkdir(exist_ok=True)
    with closing(connect(folder / "spotify.sqlite3")) as db:
        dashboard(db, root)
