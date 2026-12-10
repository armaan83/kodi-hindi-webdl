# Hindi WEB-DL 1080p/720p feed + Kodi addon
#
# This repo is published to GitHub Pages at:
#   https://armaan83.github.io/kodi-hindi-webdl/
#
# It auto-refreshes every 6 hours via a GitHub Action that re-scrapes
# 1TamilMV for high-quality Hindi WEB-DL/BluRay 1080p/720p releases
# (no HDTC / DVDrip / PreDVDRip), regenerates the feed JSON + the
# HTML page, and commits the new data.

## What's here
- `index.html`        -> the GitHub Pages page (live feed, rendered cards)
- `feed.json`         -> machine-readable feed (magnets + posters per title)
- `build_hindi_feed.py` -> the scraper that regenerates both
- `hindi-webdl-*.zip` -> the Kodi video addon (installable on Fire Stick)
- `.github/workflows/refresh.yml` -> the every-6h refresh job

## Kodi (Fire Stick) install
1. Install Elementum + Torrest (arm64) for magnet playback.
2. Install the `hindi-webdl-*.zip` addon from the repo.
3. In the addon settings, set **Feed JSON URL** to:
   https://armaan83.github.io/kodi-hindi-webdl/feed.json
   so the stick always plays the freshest data.

## Quality filter
KEEPS: WEB-DL / WebRip / BluRay / Remux  (1080p / 720p / 4k)
DROPS: HDTC / DVDrip / PreDVDRip / CAM / TS / HDTV
