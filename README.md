# Spotify Stats

A personal, local-first dashboard for exploring Spotify listening history on
Windows 11. The first release will use Python, SQLite and Streamlit so you can
explore an export offline without a Spotify API connection.

**Status** — Planning. There is no importer, dashboard or test suite to run yet.

## Prepare a local workspace

With Python installed, run these commands in PowerShell from the repository root.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
New-Item -ItemType Directory -Path .\data -Force
```

Keep the original **Spotify Extended Streaming History** ZIP in `data/`.
The planned importer will read the music records from
`Streaming_History_Audio_*.json` directly inside the ZIP. The separate
**Spotify Account Data** export is for later library features.

Spotify exports can contain IP addresses and other personal details. Git ignores
`data/`, extracted `my_spotify_data/` folders, local databases and credentials.
Check `git status --short` before committing. If the project is in OneDrive,
ignored files can still sync. Keep private files outside synced folders if you
want them to stay on one device.

## First milestone

- Import history into SQLite. Importing the same ZIP twice should leave totals
  unchanged while preserving genuine repeat listens.
- Show listening time, qualifying plays and distinct tracks, artists and albums.
- Rank artists, tracks and albums by play count or listening time. Filter charts
  by date and open an artist's page to see top tracks and monthly activity.

Each recorded playback contributes its `ms_played` to listening time. A
**qualifying play** requires at least 30 seconds by default. This configurable
threshold is a project convention, separate from Spotify's own stream counts.
The dashboard will store times in UTC, use `Europe/Brussels` for date filters
and flag periods the export covers only partially.

## Roadmap

Later milestones cover discovery, concert tracking, Liked Songs rankings and
playlist generation.
