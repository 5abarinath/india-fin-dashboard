# India Financial & Macro Dashboard

**Live:** https://5abarinath.github.io/india-fin-dashboard/

A single-page dashboard that tracks India's monetary stance, inflation, competitiveness and sovereign risk against the United States, and turns those readings into a rules-based signal on whether now is a good time to buy or sell INR versus USD. All data comes from public FRED (St. Louis Fed) and BIS sources and is refreshed automatically by GitHub Actions.

## What's on the dashboard

**Headline tiles:** INR/USD spot, the real exchange rate, the India − US policy rate gap, the 10-year bond spread, India CPI inflation, and FX reserves excluding gold.

**Charts** (switch the window between 5Y, since 2019, since 2013 and since 2000):

| Chart | What it shows |
|---|---|
| Nominal exchange rate | Daily INR per USD; up means a weaker rupee |
| Real vs nominal exchange rate | Bilateral RER = spot × CPI(US) ÷ CPI(India), both rebased to 100 |
| Policy rates | RBI repo vs Fed target midpoint, with the gap shaded |
| 10-year yields | India G-Sec vs US Treasury, and the spread |
| Short rates & yield curve | 3M rates and the 10Y − 3M slope for both countries |
| CPI inflation | India vs US year-on-year, with the RBI 2–6% band and both targets |
| FX reserves | India's reserves ex-gold in $B, with 12-month change |

**Audit log:** every refresh records, for each series, the fetch time, HTTP status, latest observation and the exact source URL.

## The INR buy/sell signal

Five factors are each scored from −2 to +2 and weighted. A positive composite favours buying INR (selling USD); a negative one favours selling INR.

| Factor | Weight | Reads positive for INR when… |
|---|---|---|
| Real valuation | 30% | The RER is above its 5-year average (INR cheap in real terms) |
| Carry | 25% | The policy gap is wider than 150 bps and the 10Y spread is above its 5-year average |
| Trend | 20% | Spot is below its 200-day average (each 1.5% = 1 point) |
| Inflation gap | 15% | India − US CPI is below the ~2 pp long-run norm (each 1.5 pp = 1 point) |
| Reserve buffer | 10% | Reserves have risen over 12 months (each $40B = 1 point) |

Composite ≥ +0.5 reads **Lean BUY INR**, ≤ −0.5 reads **Lean SELL INR**, otherwise **Neutral**. The scoring lives in `build()` in `server.py`.

> This is a heuristic built only from the data on the page, not a forecast and not financial advice. FX moves are also driven by flows, policy surprises and global risk appetite, which these indicators don't capture.

## Data sources

| Source | Series | Used for |
|---|---|---|
| FRED | `DEXINUS` | INR/USD spot (daily) |
| FRED | `CPIAUCSL` | US CPI |
| FRED | `INDIRLTLT01STM`, `GS10` | India and US 10-year yields |
| FRED | `INDIR3TIB01STM`, `TB3MS` | India 3M interbank and US 3M T-bill |
| FRED | `TRESEGINM052N` | India reserves ex-gold (IMF IFS) |
| BIS | `WS_CBPOL` D.IN, D.US | RBI and Fed policy rates (daily) |
| BIS | `WS_LONG_CPI` M.IN.771, M.IN.628 | India CPI (YoY and index) |

Caveats: the India 10Y and 3M series are OECD data via FRED and start in late 2011; US CPI for October 2025 was not published (federal shutdown), so US YoY inflation for Oct 2025 and Oct 2026 is blank.

## Refreshing the data

**On GitHub (no setup needed):** the workflow `.github/workflows/refresh-and-deploy.yml` downloads all series, commits any new data in `data/`, and republishes the site.
- **Anytime:** Actions → *Refresh data and deploy to Pages* → **Run workflow**. The "Refresh data (GitHub)" button on the live page opens this screen. The site updates in about 2 minutes.
- **Automatically:** every day at 06:30 UTC.
- A plain push republishes the site without re-downloading.

If a source fails, that series keeps its previous data and the failure shows in the audit log.

**Locally** (Python 3.8+, standard library only, nothing to install):

```
python server.py            # serve at http://localhost:8765 with working Check / Refresh buttons
python server.py --refresh  # refresh once and exit
python server.py --check    # list series with newer data, change nothing
```

Opening `index.html` directly shows the last saved data, with refresh disabled. A local helper is needed because FRED doesn't let web pages download its data directly (no CORS), so `server.py` fetches on the page's behalf.

## Repository layout

| Path | What it is |
|---|---|
| `index.html` | The dashboard (d3 embedded, works offline) |
| `server.py` | Fetching, calculations, INR signal, audit log, local server |
| `data/dashboard_data.js` | Processed data the page reads (rebuilt on refresh) |
| `data/raw_cache.json` | Raw downloaded series, the fallback if a source fails (not published to the site) |
| `data/refresh_log.csv` | Audit log, one row per series per fetch |
| `.github/workflows/refresh-and-deploy.yml` | Scheduled / on-demand refresh and GitHub Pages deploy |

GitHub Pages must be set to **Settings → Pages → Source: GitHub Actions**.
