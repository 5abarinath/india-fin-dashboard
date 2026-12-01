# India Financial & Macro Dashboard

## Open it
- **With refresh (recommended):** double-click `Start India Dashboard.bat`. It starts a small local helper and opens the dashboard at http://localhost:8765. Keep the black window open while you use it; close it to stop.
- **View only:** double-click `India_Dashboard.html`. It shows the last saved data; Refresh and Check are disabled.

Requires Python 3.8+ for refresh (standard library only, nothing to install). Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".

## Buttons
- **Check for new data:** asks FRED and BIS for each series' latest observation and compares it with the saved data. Also runs automatically when the page opens and every 6 hours while it stays open. A banner lists any series with newer data.
- **Refresh data:** downloads all 11 series in full, rebuilds `data/dashboard_data.js`, and appends one row per series to `data/refresh_log.csv`. If a source fails, that series keeps its previous data and the failure is logged.

## Why a helper?
FRED does not allow web pages to download its data directly (no CORS headers), so a plain HTML file cannot refresh itself. `server.py` makes the requests on the page's behalf.

## Automatic refresh (optional)
Windows Task Scheduler > Create Basic Task > Daily > Start a program:
- Program: `py` (or `python`)
- Arguments: `server.py --refresh`
- Start in: this folder's path

`python server.py --check` prints which series have new observations without changing anything.

## Files
| File | What it is |
|---|---|
| `India_Dashboard.html` | The dashboard (d3 embedded, works offline) |
| `server.py` | Refresh helper: fetching, calculations, INR signal, audit log |
| `data/dashboard_data.js` | Data the page reads (rebuilt on refresh) |
| `data/raw_cache.json` | Raw downloaded series (fallback if a source fails) |
| `data/refresh_log.csv` | Audit log: run_utc, source, series, HTTP status, latest observation date and value, URL |

## Series
FRED (`fred.stlouisfed.org/graph/fredgraph.csv`): DEXINUS, CPIAUCSL, INDIRLTLT01STM, GS10, INDIR3TIB01STM, TB3MS, TRESEGINM052N.
BIS (`stats.bis.org/api/v1/data`): WS_CBPOL D.IN and D.US, WS_LONG_CPI M.IN.771 and M.IN.628.

The INR buy/sell signal is a rules-based heuristic, not financial advice.

## GitHub Pages (hosted copy)
Live site: https://5abarinath.github.io/india-fin-dashboard/

The workflow `.github/workflows/refresh-and-deploy.yml` runs `python server.py --refresh` on GitHub's servers, commits any new data in `data/`, and redeploys the site.
- **Refresh anytime:** repo > Actions > "Refresh data and deploy to Pages" > Run workflow (or click "Refresh data (GitHub)" on the live page, which opens that screen). The site updates about 2 minutes later.
- **Automatic:** runs daily at 06:30 UTC.
- **After a local refresh:** commit and push; a push redeploys without re-fetching.

`raw_cache.json` stays in the repo (it's the fallback if a source fails) but is not published to the site.
