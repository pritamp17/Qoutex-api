# Quotex Market-Data Collector

Collects OHLCV candle data for Quotex currency pairs (OTC + real) and stores it in
Parquet, so you can later build a pattern-analysis / prediction bot on top of it.

## Important: how history works here (read this)

The underlying library ([A11ksa/API-Quotex](https://github.com/A11ksa/API-Quotex))
**cannot request an arbitrary past date range.** Its `get_candles(..., end_time=...)`
parameter is never actually sent to the server — the server only volunteers a recent
window of candles when you subscribe to an asset. There is no deep-history paging.

So this collector uses a **forward-accumulate** strategy:

- Each snapshot grabs whatever recent window the server currently exposes.
- Repeated snapshots (`loop` mode) merge new candles into storage over time.
- Running it continuously builds history **going forward**. It does **not**
  retroactively recover 7 days of 1-minute candles on the first run.

**Measured server window** (it returns ~200 candles per subscription, any timeframe):

| Timeframe | Per snapshot | History available immediately | Time to reach 7 days |
|---|---|---|---|
| 1m  | ~200 candles | ~3.3 hours  | ~7 days of running |
| 5m  | ~200 candles | ~16.6 hours | ~6 days of running |
| 15m | ~200 candles | ~2.1 days    | ~5 days of running |

So on day one you get a few hours of 1m, ~16h of 5m, and ~2 days of 15m. To reach a
full 7 days at every timeframe, **keep the collector running** (loop or cron).

OTC pairs (`*_otc`) stream 24/7. Real (non-OTC) pairs only have data during market
hours and are closed on weekends — expect 0 recent candles for them on a Saturday/Sunday.

## Credentials

A **free Quotex demo account** (email + password, no deposit) is required — there is
no anonymous/guest access. Copy `.env.example` to `.env` and fill in:

```
QOUTEX_EMAIL=you@example.com
QOUTEX_PASSWORD=your-password
QOUTEX_IS_DEMO=1
```

The first run opens a browser once to capture the session (handle any captcha/2FA
there); after that the session is cached in `sessions/session.json` and reused.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
```

## Usage

```bash
python main.py assets              # list currency pairs that would be collected
python main.py once --limit 3      # single snapshot of 3 assets (smoke test)
python main.py once                # single snapshot of all currency pairs
python main.py loop --interval 60  # run forever, accumulating forward
python main.py validate            # coverage report from stored data
```

Useful flags: `--otc-only` (24/7 pairs only), `--open-only` (skip closed markets),
`--timeframes 60,300,900`, `--assets EURUSD_otc,GBPUSD_otc`, `-v` (verbose).

## Storage layout

```
data/candles/<asset>/<timeframe_secs>/<YYYY-MM-DD>.parquet
```

Columns: `timestamp (UTC), open, high, low, close, volume, asset, timeframe`.
Writes are idempotent (merge + dedup on timestamp), so re-running never duplicates.

## Keeping it running (to build 7 days)

Either leave `python main.py loop` running (default pass every 10 min, which keeps 1m
gapless since each snapshot spans ~3.3h), or schedule `python main.py once` via cron
from the project directory so `.env` and `sessions/` resolve. Every 10 minutes is
ample for all timeframes:

```cron
*/10 * * * * cd /path/to/qoutex-api && .venv/bin/python main.py once >> data/collector.log 2>&1
```

## Files

- `config.py` — credentials, timeframes, asset filters, paths, intervals
- `auth.py` — login via `get_ssid` + connected client
- `collector.py` — asset discovery + snapshot/accumulate
- `storage.py` — Parquet merge/dedup + coverage report
- `main.py` — CLI
