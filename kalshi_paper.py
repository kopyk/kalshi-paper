#!/usr/bin/env python3
"""
Paper trader for Kalshi's 15-minute Bitcoin market (series KXBTC15M).

It only READS public market data. It never logs in and never places an order.
Every "trade" is a line in paper_trades.csv, priced at the real ask at the time.

The strategies live in strategies.py next to this file, which is kept out of
the repository. See strategies_example.py for the format.

Run:      python3 kalshi_paper.py
For N hours, then exit:  python3 kalshi_paper.py --hours 5.75
Report:   python3 kalshi_paper.py --report
Quiet:    python3 kalshi_paper.py --quiet   (no trades or results in the output)
Stop:     Ctrl+C  (restart any time; open paper trades are picked up again)

Needs Python 3.9+ and nothing else.
"""
import argparse
import csv
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = os.environ.get("KALSHI_BASE_URL", "https://api.elections.kalshi.com/trade-api/v2")
SERIES = "KXBTC15M"
CONTRACTS = 10          # paper contracts per trade
ENTRY_DELAY = 20        # seconds after the window opens before "buying"
MAX_WAIT = 90           # seconds to wait for the previous window's result
MAX_PRICE = 0.90        # skip if the side already costs more than this
TAKER_FEE = 0.07        # fee = 0.07 * contracts * price * (1 - price), rounded up to a cent
LOG = "paper_trades.csv"
DEADLINE = None        # set by --hours: stop at this Unix time
QUIET = False          # set by --quiet: print nothing about trades or results
STRATEGIES = {}        # loaded from strategies.py by run()
FIELDS = ["entered_utc", "ticker", "strategy", "side", "contracts", "price",
          "fee", "prev_move_pct", "result", "pnl"]


# ---------- Kalshi public API
def http_get(path, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "User-Agent": "kxbtc15m-paper/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404):
                raise
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("no response from " + url)


def recent_markets(now):
    """Markets of the series that closed in the last 2 hours or are open now."""
    try:
        d = http_get("/markets", {"series_ticker": SERIES, "limit": 200,
                                  "min_close_ts": int(now) - 7200,
                                  "max_close_ts": int(now) + 1800})
        return d.get("markets", [])
    except urllib.error.HTTPError:
        out = []
        for status in ("open", "closed", "settled"):
            try:
                out += http_get("/markets", {"series_ticker": SERIES, "status": status,
                                             "limit": 100}).get("markets", [])
            except urllib.error.HTTPError:
                pass
        return out


def one_market(ticker):
    return http_get("/markets/" + ticker).get("market", {})


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def num(v):
    try:
        return float(str(v).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return None


def price(m, key):
    """Price in dollars. Handles '0.5600' strings and older cent integers."""
    v = num(m.get(key + "_dollars"))
    if v is None:
        c = num(m.get(key))
        v = None if c is None else c / 100.0
    return v


def fee_for(p, n):
    return math.ceil(TAKER_FEE * n * p * (1 - p) * 100 - 1e-9) / 100.0


# ---------- log file
def load():
    if not os.path.exists(LOG):
        return []
    with open(LOG, newline="") as f:
        return list(csv.DictReader(f))


def save(rows):
    tmp = LOG + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, LOG)


def report(rows):
    if QUIET:
        return
    names = list(dict.fromkeys(list(STRATEGIES) + [r["strategy"] for r in rows]))
    print("\n  strategy         trades   wins   win%    P&L     staked")
    for name in names:
        done = [r for r in rows if r["strategy"] == name and r["result"]]
        if not done:
            print(f"  {name:15s}      0")
            continue
        wins = sum(r["result"] == r["side"] for r in done)
        pnl = sum(float(r["pnl"]) for r in done)
        staked = sum(float(r["price"]) * int(r["contracts"]) for r in done)
        print(f"  {name:15s} {len(done):6d} {wins:6d} {100*wins/len(done):6.1f} "
              f"{pnl:+8.2f} {staked:9.2f}")
    still = sum(1 for r in rows if not r["result"])
    print(f"  open paper trades: {still}\n")


class TimeUp(Exception):
    pass


def nap(secs):
    """Sleep, but stop the run once --hours is used up."""
    if DEADLINE is not None and time.time() + secs >= DEADLINE:
        time.sleep(max(0, DEADLINE - time.time()))
        raise TimeUp
    time.sleep(max(0, secs))


# ---------- one pass
def build_history(markets, open_ts):
    """Consecutive settled windows ending exactly when the current one opens."""
    done = sorted((m for m in markets if m.get("result") in ("yes", "no")),
                  key=lambda m: ts(m["close_time"]))
    hist, expect = [], open_ts
    for m in reversed(done):
        if abs(ts(m["close_time"]) - expect) > 2:
            if hist:
                break
            continue
        strike, final = num(m.get("floor_strike")), num(m.get("expiration_value"))
        move = (final - strike) / strike if strike and final else None
        hist.append({"up": m["result"] == "yes", "move": move})
        expect = ts(m["open_time"])
    return hist[::-1]


def settle(rows, markets):
    by = {m["ticker"]: m for m in markets}
    changed = False
    for r in rows:
        if r["result"]:
            continue
        m = by.get(r["ticker"])
        if m is None or m.get("result") not in ("yes", "no"):
            try:
                m = one_market(r["ticker"])
            except Exception:
                continue
        if m.get("result") in ("yes", "no"):
            n, p = int(r["contracts"]), float(r["price"])
            won = m["result"] == r["side"]
            r["result"] = m["result"]
            r["pnl"] = f"{n * ((1 if won else 0) - p) - float(r['fee']):.2f}"
            changed = True
    return changed


def cycle(now, rows):
    """Returns 'traded', 'skip' or 'wait'."""
    markets = recent_markets(now)
    if settle(rows, markets):
        save(rows)
    cur = [m for m in markets if ts(m["open_time"]) <= now < ts(m["close_time"])]
    if not cur:
        return "wait"
    cur = cur[0]
    if any(r["ticker"] == cur["ticker"] for r in rows):
        return "skip"
    hist = build_history(markets, ts(cur["open_time"]))
    if not hist:
        return "wait"          # previous window not settled yet
    mv = hist[-1]["move"]
    placed = 0
    for name, fn in STRATEGIES.items():
        side = fn(hist)
        if side is None:
            continue
        p = price(cur, side + "_ask")
        if p is None or p <= 0 or p > MAX_PRICE:
            continue
        rows.append({
            "entered_utc": datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "ticker": cur["ticker"], "strategy": name, "side": side,
            "contracts": CONTRACTS, "price": f"{p:.4f}",
            "fee": f"{fee_for(p, CONTRACTS):.2f}",
            "prev_move_pct": "" if mv is None else f"{100*mv:.3f}",
            "result": "", "pnl": ""})
        placed += 1
        if not QUIET:
            print(f"  paper buy {CONTRACTS} {side.upper():3s} @ {p:.2f}  [{name}]  {cur['ticker']}")
    if placed:
        save(rows)
    else:
        rows.append({k: "" for k in FIELDS} | {"ticker": cur["ticker"], "strategy": "none",
                                               "result": "skip"})
    return "traded" if placed else "skip"


def load_strategies():
    """STRATEGIES from strategies.py: {name: function(history) -> "yes", "no" or None}."""
    try:
        from strategies import STRATEGIES as found
    except ModuleNotFoundError as e:
        if e.name != "strategies":
            raise
        sys.exit("No strategies.py next to kalshi_paper.py. "
                 "Copy strategies_example.py to strategies.py and edit it.")
    STRATEGIES.update(found)


def run():
    load_strategies()
    rows = [r for r in load() if r["strategy"] != "none"]
    print(f"Paper trading {SERIES}. Nothing here places a real order. Log: {LOG}")
    report(rows)
    while True:
        now = time.time()
        window_open = math.floor(now / 900) * 900
        target = window_open + ENTRY_DELAY
        if now < target:
            nap(target - now)
        elif now > window_open + MAX_WAIT:
            nap(window_open + 900 + ENTRY_DELAY - now)
            continue
        stamp = datetime.now().strftime("%H:%M:%S")
        try:
            outcome = cycle(time.time(), rows)
        except Exception as e:
            print(f"[{stamp}] problem reading Kalshi: {e}")
            outcome = "wait"
        if outcome == "wait" and time.time() < window_open + MAX_WAIT:
            nap(5)
            continue
        print(f"[{stamp}] window done" + ("" if QUIET else f": {outcome}"))
        report([r for r in rows if r["strategy"] != "none"])
        nxt = window_open + 900 + ENTRY_DELAY
        nap(max(1, nxt - time.time()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true", help="print results and exit")
    ap.add_argument("--hours", type=float, help="stop after this many hours")
    ap.add_argument("--quiet", action="store_true",
                    help="print nothing about trades or results (for public logs)")
    a = ap.parse_args()
    QUIET = a.quiet
    if a.report:
        report([r for r in load() if r["strategy"] != "none"])
        sys.exit(0)
    if a.hours:
        DEADLINE = time.time() + a.hours * 3600
    try:
        run()
    except TimeUp:
        print(f"\nTime is up after {a.hours} hours.")
        report([r for r in load() if r["strategy"] != "none"])
    except KeyboardInterrupt:
        print("\nStopped.")
