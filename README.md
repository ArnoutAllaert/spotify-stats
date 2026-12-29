# Spotify Stats

A local Streamlit dashboard for exploring Spotify Extended Streaming History.
Compare listening habits across years, rank tracks by any of three metrics,
and explore an artist's history. Once installed, the dashboard works offline
with a SQLite database. No Spotify login or API key is required.

## Run on Windows

Use Python 3.11 or newer (tested on 3.13). From the repository root in
PowerShell, skip the first command if you already have a virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open [127.0.0.1:8501](http://127.0.0.1:8501) or the address shown in the
terminal. Stop the server with Ctrl+C. To run again without activating the
environment, use `.\.venv\Scripts\python.exe -m streamlit run app.py`.

## Import music history

1. Open **Import history** in the sidebar. Select your **Extended Streaming
   History** ZIP and click **Import ZIP**. If the audio JSON files are already
   in `my_spotify_data/Spotify Extended Streaming History/`, click **Import
   local history** instead.
2. Review the counts of added, overlapping and excluded rows. The importer
   reads `Streaming_History_Audio_*.json` files up to 64 MiB each. Video files,
   podcast episodes, audiobooks and rows without a track URI or title are
   excluded. The separate Spotify Account Data ZIP cannot supply this history.
3. Choose a year, month, rolling window or custom dates. Select an artist to
   see their first and last recorded playback in the period and top tracks.

The database persists across sessions. Import another export to update it.
Identical JSON files are skipped by checksum. Across overlapping files, the
importer matches the UTC timestamp, track identity and milliseconds played.
If the same record appears twice in one file and three times in another,
the database keeps three occurrences. Identical events split across files
cannot always be distinguished from overlaps.

## Reading the numbers

Choose **Rank and chart by** to switch between the three metrics.

| Metric | What counts |
| --- | --- |
| Streams | One per music record with at least 30,000 milliseconds played, even if skipped afterward. |
| Playback attempts | Every recorded music playback, including skips and zero-duration records. |
| Listening time | The sum of all `ms_played` values, including time spent listening before a skip. |

For example, skipping after 12 seconds adds one attempt and 12 seconds of
listening time. Skipping after 30 seconds also counts as a stream. The dashboard
uses the duration rule described by [Spotify for Artists](https://support.spotify.com/us/artists/article/how-your-streams-are-counted/).
Totals calculated from your export may differ from Spotify's reported counts.

- **Distinct counts** include tracks, artists and albums from all attempts.
- **Tracks** use Spotify URIs when available, falling back to title, artist and
  album. Artist names come from the export's album artist field, which may omit
  collaborators. Albums are grouped by artist and album name.
- **Dates** are inclusive in Europe/Brussels. Timestamps are stored in UTC.
  Rolling windows end on the last recorded day. Comparisons use the preceding
  calendar year, month or equal-length window. Coverage warnings use the first
  and last recorded days and cannot detect gaps inside an export.

## Privacy and tests

The server binds to this computer. The importer stores listening metadata,
source filenames and row numbers in `data/spotify.sqlite3` and discards IP
addresses. Keep private exports in `data/` or outside the repository. Git
ignore rules do not prevent OneDrive from syncing the project folder.

Run `python -m pytest -q` in the activated environment. The tests use synthetic
exports and temporary databases.
