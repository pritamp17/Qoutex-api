"""Central configuration for the Quotex forward-accumulating data collector.

All tunables live here. Credentials are read from the .env file in this directory
(QOUTEX_EMAIL / QOUTEX_PASSWORD / QOUTEX_IS_DEMO).
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = directory containing this file.
ROOT = Path(__file__).resolve().parent

# Load .env once at import time.
load_dotenv(ROOT / ".env")

# --- Credentials (never hard-code; read from .env) ---
QOUTEX_EMAIL = os.getenv("QOUTEX_EMAIL")
QOUTEX_PASSWORD = os.getenv("QOUTEX_PASSWORD")
IS_DEMO = os.getenv("QOUTEX_IS_DEMO", "1").strip() not in ("0", "false", "False", "")

# --- Timeframes to collect (seconds). 1m, 5m, 15m. ---
# Valid set: 60,120,180,300,600,900,1800,2700,3600,7200,10800,14400
TIMEFRAMES = [60, 300, 900]

# --- Asset selection ---
# We collect currency pairs only (both OTC `*_otc` and real non-OTC pairs).
# The Quotex `type` field for forex pairs is "currency"; we match loosely.
CURRENCY_TYPE_HINTS = ("currency", "forex")
# If True, keep only OTC pairs (24/7). If False, keep OTC + real pairs.
OTC_ONLY = False
# If True, only collect assets the server currently reports as open (tradable).
# Real (non-OTC) pairs are closed on weekends; OTC pairs are always open.
OPEN_ONLY = False

# --- Snapshot / accumulation behavior ---
# How many candles to request per asset/timeframe each snapshot. The Quotex server
# caps what it returns at ~200 candles per subscription regardless of this value, so
# one snapshot yields ~3.3h of 1m, ~16h of 5m, or ~2 days of 15m. A large value just
# means "give me the whole window."
SNAPSHOT_COUNT = 50_000
# Seconds between snapshot passes in loop mode. Each pass re-reads the ~200-candle
# server window per asset/tf and merges new candles, building history forward.
# MUST be smaller than the 1m window (~3.3h) to keep 1m data gapless; 600s (10 min)
# is a safe default that keeps load low. A full pass over ~78 pairs x 3 tf takes a
# couple of minutes, so going below ~300s offers little benefit.
LOOP_INTERVAL = 600
# Polite delay between per-asset requests within one snapshot (rate-limit guard).
REQUEST_SPACING = 0.30

# --- Reporting horizon ---
# Used only for the validation report ("how much of the last N days do we have?").
LOOKBACK_DAYS = 7

# --- Paths ---
DATA_DIR = ROOT / "data" / "candles"          # data/candles/<asset>/<tf>/<YYYY-MM-DD>.parquet
SESSIONS_DIR = ROOT / "sessions"              # api_quotex writes session.json here


def require_credentials() -> tuple[str, str]:
    """Return (email, password) or raise a clear error if .env is not set up."""
    if not QOUTEX_EMAIL or not QOUTEX_PASSWORD:
        raise SystemExit(
            "Missing credentials. Copy .env.example to .env and set "
            "QOUTEX_EMAIL and QOUTEX_PASSWORD (a free Quotex demo account)."
        )
    return QOUTEX_EMAIL, QOUTEX_PASSWORD
