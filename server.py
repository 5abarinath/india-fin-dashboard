"""India Financial & Macro Dashboard - local refresh helper.

Why this exists: FRED does not allow web pages to download its data directly (no CORS),
so the dashboard's Refresh / Check buttons call this small local server, which fetches
from FRED and BIS, rebuilds data/dashboard_data.js, and appends to data/refresh_log.csv.

Usage (Python 3.8+, standard library only):
    python server.py              # serve dashboard at http://localhost:8765 and open it
    python server.py --refresh    # refresh data once and exit (for Windows Task Scheduler)
    python server.py --check      # print which series have new observations and exit
"""
import csv
import io
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import date, datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
RAW_CACHE = DATA_DIR / "raw_cache.json"
DATA_JS = DATA_DIR / "dashboard_data.js"
LOG_CSV = DATA_DIR / "refresh_log.csv"
PORT = 8765
UA = "Mozilla/5.0 (IndiaMacroDashboard/1.0; personal research)"

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
BIS = "https://stats.bis.org/api/v1/data/{flow}/{key}?format=csv&startPeriod={start}"

# id -> (source, kind, frequency)
SERIES = {
    "DEXINUS": ("FRED", "fred", "D"),
    "CPIAUCSL": ("FRED", "fred", "M"),
    "INDIRLTLT01STM": ("FRED", "fred", "M"),
    "GS10": ("FRED", "fred", "M"),
    "INDIR3TIB01STM": ("FRED", "fred", "M"),
    "TB3MS": ("FRED", "fred", "M"),
    "TRESEGINM052N": ("FRED", "fred", "M"),
    "WS_CBPOL/D.IN": ("BIS", "bis", "D"),
    "WS_CBPOL/D.US": ("BIS", "bis", "D"),
    "WS_LONG_CPI/M.IN.771": ("BIS", "bis", "M"),
    "WS_LONG_CPI/M.IN.628": ("BIS", "bis", "M"),
}

_lock = threading.Lock()


# ----------------------------------------------------------------------------- fetching
def url_for(sid, start):
    src, kind, freq = SERIES[sid]
    if kind == "fred":
        return FRED.format(sid=sid, start=start)
    flow, key = sid.split("/")
    return BIS.format(flow=flow, key=key, start=start if freq == "D" else start[:7])


def http_get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/csv,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # network error, timeout, DNS
        return 0, str(e)


def norm_period(p, freq):
    """'2026-10-01' (FRED monthly) or '2026-10' (BIS) -> '2026-10' for monthly series."""
    return p[:7] if freq == "M" else p[:10]


def parse_fred(text, sid):
    out = []
    rdr = csv.reader(io.StringIO(text))
    head = next(rdr, None)
    if not head or len(head) < 2:
        raise ValueError("unexpected FRED response")
    for row in rdr:
        if len(row) < 2 or row[1] in ("", "."):
            continue
        out.append((norm_period(row[0], SERIES[sid][2]), float(row[1])))
    return out


def parse_bis(text, sid):
    out = []
    rdr = csv.DictReader(io.StringIO(text))
    if not rdr.fieldnames or "TIME_PERIOD" not in rdr.fieldnames:
        raise ValueError("unexpected BIS response")
    for row in rdr:
        v = row.get("OBS_VALUE", "")
        if v in ("", "NaN"):
            continue
        out.append((norm_period(row["TIME_PERIOD"], SERIES[sid][2]), float(v)))
    out.sort()
    return out


def fetch_series(sid, start):
    url = url_for(sid, start)
    status, text = http_get(url)
    obs = None
    err = None
    if status == 200:
        try:
            obs = parse_fred(text, sid) if SERIES[sid][1] == "fred" else parse_bis(text, sid)
            if not obs:
                err = "no observations"
        except Exception as e:
            err = str(e)
    else:
        err = text[:200] if status == 0 else f"HTTP {status}"
    return {"sid": sid, "url": url, "status": status, "obs": obs, "error": err}


def fetch_many(start_for):
    """Fetch all series in parallel threads. start_for(sid) -> start date string."""
    results = {}
    threads = []

    def run(s):
        results[s] = fetch_series(s, start_for(s))

    for sid in SERIES:
        t = threading.Thread(target=run, args=(sid,))
        t.start()
        threads.append(t)
        time.sleep(0.15)  # be polite to the APIs
    for t in threads:
        t.join()
    return results


# ----------------------------------------------------------------------------- cache + log
def load_cache():
    if RAW_CACHE.exists():
        return json.loads(RAW_CACHE.read_text(encoding="utf-8"))
    return {"series": {}, "last_refreshed_utc": None}


def save_cache(cache):
    DATA_DIR.mkdir(exist_ok=True)
    RAW_CACHE.write_text(json.dumps(cache), encoding="utf-8")


LOG_COLS = ["run_utc", "source", "series", "http_status", "latest_observation_date", "latest_value", "rows", "note", "url"]


def append_log(rows):
    DATA_DIR.mkdir(exist_ok=True)
    new = not LOG_CSV.exists()
    with LOG_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in LOG_COLS})


def read_log(limit=400):
    if not LOG_CSV.exists():
        return []
    with LOG_CSV.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows[-limit:]


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ----------------------------------------------------------------------------- build
def months(start, end):
    y, m = map(int, start.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= end:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def lag12(mk):
    y, m = map(int, mk.split("-"))
    return f"{y - 1:04d}-{m:02d}"


def r(x, n=3):
    return None if x is None else round(x, n)


def clamp(x, lo=-2.0, hi=2.0):
    return max(lo, min(hi, x))


def zscore(vals, x):
    if len(vals) < 2:
        return 0.0
    sd = statistics.pstdev(vals)
    return (x - statistics.mean(vals)) / sd if sd else 0.0


def build(cache):
    S = {k: [tuple(p) for p in v] for k, v in cache["series"].items()}
    d = {k: dict(v) for k, v in S.items()}

    fx_daily = [(t, v) for t, v in S["DEXINUS"] if t >= "2000-01-01"]
    fxm = {}
    for t, v in fx_daily:
        fxm.setdefault(t[:7], []).append(v)
    fxm = {k: sum(a) / len(a) for k, a in fxm.items()}
    # Seed snapshot only: exact monthly averages from the full daily file (pre-2019 daily rows were thinned).
    fxm.update(cache.get("fx_mavg_override", {}))

    cpi_us, cpi_in = d["CPIAUCSL"], d["WS_LONG_CPI/M.IN.628"]
    in_yoy = d["WS_LONG_CPI/M.IN.771"]
    in10, us10 = d["INDIRLTLT01STM"], d["GS10"]
    in3, us3 = d["INDIR3TIB01STM"], d["TB3MS"]
    res = d["TRESEGINM052N"]

    BASE = "2019-01"
    rer_raw = {mk: fxm[mk] * cpi_us[mk] / cpi_in[mk] for mk in fxm if mk in cpi_us and mk in cpi_in}
    end_m = max(fxm)
    monthly = []
    for mk in months("2000-01", end_m):
        row = {
            "month": mk,
            "fx_mavg": r(fxm.get(mk), 4),
            "fx_idx_2019": r(fxm[mk] / fxm[BASE] * 100, 2) if mk in fxm else None,
            "rer_idx_2019": r(rer_raw[mk] / rer_raw[BASE] * 100, 2) if mk in rer_raw else None,
            "cpi_in_yoy": r(in_yoy.get(mk), 2),
            "cpi_us_yoy": r((cpi_us[mk] / cpi_us[lag12(mk)] - 1) * 100, 2) if mk in cpi_us and lag12(mk) in cpi_us else None,
            "in10y": r(in10.get(mk)),
            "us10y": r(us10.get(mk)),
            "spread10y_pp": r(in10[mk] - us10[mk]) if mk in in10 and mk in us10 else None,
            "in3m": r(in3.get(mk)),
            "us3m": r(us3.get(mk)),
            "in_slope_pp": r(in10[mk] - in3[mk]) if mk in in10 and mk in in3 else None,
            "us_slope_pp": r(us10[mk] - us3[mk]) if mk in us10 and mk in us3 else None,
            "reserves_bn": r(res[mk] / 1000, 2) if mk in res else None,
            "reserves_12m_chg_bn": r((res[mk] - res[lag12(mk)]) / 1000, 2) if mk in res and lag12(mk) in res else None,
            "reserves_yoy_pct": r((res[mk] / res[lag12(mk)] - 1) * 100, 2) if mk in res and lag12(mk) in res else None,
        }
        monthly.append(row)

    # policy rates: step series at change points (either country), carried to latest date
    pin, pus = S["WS_CBPOL/D.IN"], S["WS_CBPOL/D.US"]

    def changes(series):
        out, prev = [], None
        for t, v in series:
            if v != prev:
                out.append((t, v))
                prev = v
        return out

    cin, cus = changes(pin), changes(pus)

    def step_at(series, t):
        val = None
        for st, v in series:
            if st <= t:
                val = v
            else:
                break
        return val

    pdates = sorted({t for t, _ in cin} | {t for t, _ in cus} | {pin[-1][0], pus[-1][0], "2000-01-01"})
    policy = []
    for t in pdates:
        if t < "2000-01-01":
            continue
        i, u = step_at(cin, t), step_at(cus, t)
        policy.append({"date": t, "in": i, "us": u, "diff_bps": round((i - u) * 100) if i is not None and u is not None else None})

    # ---------------- INR signal (positive = favours buying INR / selling USD)
    def last_valid(key):
        for row in reversed(monthly):
            if row[key] is not None:
                return row["month"], row[key]
        return None, None

    fx_last_date, fx_last = fx_daily[-1]
    ma200 = statistics.mean(v for _, v in fx_daily[-200:])
    fx_63 = fx_daily[-64][1]
    rer_m, rer_v = last_valid("rer_idx_2019")
    rer_hist = [row["rer_idx_2019"] for row in monthly if row["rer_idx_2019"] is not None][-61:-1]
    spr_m, spr_v = last_valid("spread10y_pp")
    spr_hist = [row["spread10y_pp"] for row in monthly if row["spread10y_pp"] is not None][-61:-1]
    inf_m, inf_in = last_valid("cpi_in_yoy")
    inf_us = next((row["cpi_us_yoy"] for row in monthly if row["month"] == inf_m), None)
    if inf_us is None:
        inf_us_m, inf_us = last_valid("cpi_us_yoy")
    res_m, res_chg = last_valid("reserves_12m_chg_bn")
    res_lvl_m, res_lvl = last_valid("reserves_bn")
    gap = policy[-1]["diff_bps"]

    comps = []
    z_rer = zscore(rer_hist, rer_v)
    comps.append({"id": "valuation", "factor": "Real valuation (bilateral RER)", "weight": 0.30, "as_of": rer_m,
                  "score": r(clamp(z_rer), 2),
                  "reading": f"RER index {rer_v:.1f} (Jan 2019 = 100), {z_rer:+.1f} sd vs prior 5Y avg",
                  "logic": "RER above its 5-year average means INR is cheap in real terms (supports buying INR)."})
    z_spr = zscore(spr_hist, spr_v)
    carry = 0.5 * clamp((gap - 150) / 100) + 0.5 * z_spr
    comps.append({"id": "carry", "factor": "Carry (policy gap + 10Y spread)", "weight": 0.25,
                  "as_of": f"{policy[-1]['date']} / {spr_m}", "score": r(clamp(carry), 2),
                  "reading": f"Policy gap {gap} bps; 10Y spread {spr_v:.2f} pp ({z_spr:+.1f} sd vs 5Y)",
                  "logic": "A wider India-US rate gap pays INR holders more (supports buying INR). Neutral gap set at 150 bps."})
    mom = (fx_last / ma200 - 1) * 100
    comps.append({"id": "momentum", "factor": "Trend (spot vs 200-day avg)", "weight": 0.20, "as_of": fx_last_date,
                  "score": r(clamp(-mom / 1.5), 2),
                  "reading": f"Spot {fx_last:.2f} vs 200-day avg {ma200:.2f} ({mom:+.1f}%); 3M change {(fx_last / fx_63 - 1) * 100:+.1f}%",
                  "logic": "Spot above its 200-day average = INR still weakening (against buying INR now). Each 1.5% = 1 pt."})
    infl_gap = inf_in - inf_us
    comps.append({"id": "inflation", "factor": "Inflation gap (India - US CPI)", "weight": 0.15, "as_of": inf_m,
                  "score": r(clamp(-(infl_gap - 2.0) / 1.5), 2),
                  "reading": f"India {inf_in:.1f}% vs US {inf_us:.1f}% = {infl_gap:+.1f} pp",
                  "logic": "Gap above the ~2 pp long-run norm erodes INR purchasing power (against INR). Each 1.5 pp = 1 pt."})
    comps.append({"id": "reserves", "factor": "FX reserve buffer (12m change)", "weight": 0.10, "as_of": res_m,
                  "score": r(clamp(res_chg / 40), 2),
                  "reading": f"Reserves ex-gold ${res_lvl:.0f}B, {res_chg:+.0f}B over 12 months",
                  "logic": "Rising reserves give the RBI more room to defend INR (supports INR). Each $40B = 1 pt."})
    composite = sum(c["score"] * c["weight"] for c in comps)
    verdict = "Lean BUY INR" if composite >= 0.5 else "Lean SELL INR" if composite <= -0.5 else "NEUTRAL"

    latest = {}
    for sid, obs in S.items():
        if obs:
            latest[sid] = {"date": obs[-1][0], "value": obs[-1][1], "source": SERIES[sid][0]}

    return {
        "last_refreshed_utc": cache.get("last_refreshed_utc"),
        "built_utc": now_utc(),
        "fx": [[t, v] for t, v in fx_daily],
        "monthly": monthly,
        "policy": policy,
        "signal": {"composite": round(composite, 2), "verdict": verdict, "components": comps},
        "latest": latest,
        "log": read_log(),
    }


def write_data_js(data):
    DATA_DIR.mkdir(exist_ok=True)
    tmp = DATA_JS.with_suffix(".tmp")
    tmp.write_text("window.DASH_DATA = " + json.dumps(data, separators=(",", ":")) + ";\n", encoding="utf-8")
    tmp.replace(DATA_JS)


# ----------------------------------------------------------------------------- operations
def do_refresh():
    """Full re-download of every series. Failed series keep their cached data (and are logged)."""
    with _lock:
        cache = load_cache()
        run = now_utc()
        results = fetch_many(lambda sid: "1999-01-01")
        log_rows, summary = [], []
        ok_count = 0
        for sid, res in results.items():
            old = cache["series"].get(sid)
            old_last = old[-1][0] if old else None
            if res["obs"]:
                cache["series"][sid] = res["obs"]
                ok_count += 1
                note = "updated" if res["obs"][-1][0] != old_last else "no new observations"
            else:
                note = f"FAILED ({res['error']}); kept cached data"
            cur = cache["series"].get(sid) or [[None, None]]
            log_rows.append({"run_utc": run, "source": SERIES[sid][0], "series": sid, "http_status": res["status"],
                             "latest_observation_date": cur[-1][0], "latest_value": cur[-1][1],
                             "rows": len(res["obs"] or []), "note": note, "url": res["url"]})
            summary.append({"series": sid, "status": res["status"], "latest": cur[-1][0], "previous": old_last, "note": note})
        if ok_count:
            cache["last_refreshed_utc"] = run
        if results["DEXINUS"]["obs"]:
            cache.pop("fx_mavg_override", None)
        save_cache(cache)
        append_log(log_rows)
        data = build(cache)
        write_data_js(data)
        return {"ok": ok_count == len(SERIES), "fetched": ok_count, "total": len(SERIES), "run_utc": run,
                "summary": summary, "data": data}


def do_check():
    """Light request per series (recent window only) to see whether newer observations exist."""
    cache = load_cache()
    since = (date.today() - timedelta(days=500)).isoformat()
    results = fetch_many(lambda sid: since)
    out, any_new = [], False
    for sid, res in results.items():
        old = cache["series"].get(sid)
        saved = old[-1][0] if old else None
        avail = res["obs"][-1][0] if res["obs"] else None
        new = bool(avail and (saved is None or avail > saved))
        any_new = any_new or new
        out.append({"series": sid, "source": SERIES[sid][0], "saved": saved, "available": avail,
                    "new": new, "status": res["status"], "error": res["error"]})
    return {"checked_utc": now_utc(), "any_new": any_new, "series": out}


# ----------------------------------------------------------------------------- web server
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE), **kw)

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        if self.path.startswith("/data/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/ping":
            return self._json({"ok": True})
        if path == "/api/check":
            return self._json(do_check())
        if path == "/":
            self.path = "/India_Dashboard.html"
        return super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] == "/api/refresh":
            try:
                return self._json(do_refresh())
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)
        self.send_error(404)


def main():
    args = sys.argv[1:]
    if "--refresh" in args:
        res = do_refresh()
        for s in res["summary"]:
            print(f"{s['series']:<24} HTTP {s['status']:<4} latest {s['latest']}  ({s['note']})")
        print(f"Refreshed {res['fetched']}/{res['total']} series at {res['run_utc']}")
        return
    if "--check" in args:
        res = do_check()
        for s in res["series"]:
            flag = "NEW" if s["new"] else "   "
            print(f"{flag} {s['series']:<24} saved {s['saved']}  available {s['available']}  HTTP {s['status']}")
        return
    if not DATA_JS.exists() and RAW_CACHE.exists():
        write_data_js(build(load_cache()))
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}/"
    print(f"India dashboard running at {url}  (close this window to stop)")
    if "--no-browser" not in args:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
