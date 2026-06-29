"""Parquet storage for OHLCV candles.

Layout: data/candles/<asset>/<timeframe_secs>/<YYYY-MM-DD>.parquet
Each write merges new candles into existing partitions and deduplicates on
timestamp, so re-running the collector (forward-accumulate) never creates dupes.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

import config

logger = logging.getLogger(__name__)

COLUMNS = ["timestamp", "open", "high", "low", "close", "volume", "asset", "timeframe"]


def _partition_dir(asset: str, timeframe: int) -> Path:
    return config.DATA_DIR / asset / str(timeframe)


def candles_to_frame(candles: Iterable) -> pd.DataFrame:
    """Convert a list of api_quotex Candle objects into a normalized DataFrame."""
    rows = [
        {
            "timestamp": pd.to_datetime(c.timestamp, utc=True),
            "open": float(c.open),
            "high": float(c.high),
            "low": float(c.low),
            "close": float(c.close),
            "volume": float(c.volume) if c.volume is not None else None,
            "asset": c.asset,
            "timeframe": int(c.timeframe),
        }
        for c in candles
    ]
    if not rows:
        return pd.DataFrame(columns=COLUMNS)
    return pd.DataFrame(rows, columns=COLUMNS)


def write_candles(asset: str, timeframe: int, df: pd.DataFrame) -> int:
    """Merge df into the per-day partitions for (asset, timeframe).

    Returns the number of NEW rows added across all touched day-partitions.
    """
    if df is None or df.empty:
        return 0

    df = df.dropna(subset=["timestamp"]).copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["date"] = df["timestamp"].dt.date

    added_total = 0
    part_dir = _partition_dir(asset, timeframe)
    part_dir.mkdir(parents=True, exist_ok=True)

    for day, group in df.groupby("date"):
        path = part_dir / f"{day.isoformat()}.parquet"
        new = group.drop(columns=["date"])
        if path.exists():
            existing = pd.read_parquet(path)
            before = len(existing)
            combined = pd.concat([existing, new], ignore_index=True)
        else:
            before = 0
            combined = new

        combined = (
            combined.drop_duplicates(subset=["timestamp"], keep="last")
            .sort_values("timestamp")
            .reset_index(drop=True)
        )
        combined.to_parquet(path, index=False)
        added_total += len(combined) - before

    return added_total


def load_candles(asset: str, timeframe: int) -> pd.DataFrame:
    """Load all stored candles for (asset, timeframe), sorted by timestamp."""
    part_dir = _partition_dir(asset, timeframe)
    if not part_dir.exists():
        return pd.DataFrame(columns=COLUMNS)
    frames = [pd.read_parquet(p) for p in sorted(part_dir.glob("*.parquet"))]
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    out = pd.concat(frames, ignore_index=True)
    return out.sort_values("timestamp").reset_index(drop=True)


def latest_timestamp(asset: str, timeframe: int):
    """Most recent stored timestamp for (asset, timeframe), or None."""
    df = load_candles(asset, timeframe)
    if df.empty:
        return None
    return pd.to_datetime(df["timestamp"]).max()


def report(timeframe: int | None = None) -> pd.DataFrame:
    """Coverage report: rows, span, and last-7-day completeness per asset/timeframe."""
    rows = []
    now = datetime.now(timezone.utc)
    horizon = now - timedelta(days=config.LOOKBACK_DAYS)

    if not config.DATA_DIR.exists():
        return pd.DataFrame()

    for asset_dir in sorted(config.DATA_DIR.iterdir()):
        if not asset_dir.is_dir():
            continue
        for tf_dir in sorted(asset_dir.iterdir()):
            if not tf_dir.is_dir():
                continue
            tf = int(tf_dir.name)
            if timeframe is not None and tf != timeframe:
                continue
            df = load_candles(asset_dir.name, tf)
            if df.empty:
                continue
            ts = pd.to_datetime(df["timestamp"], utc=True)
            recent = ts[ts >= horizon]
            expected_7d = int((config.LOOKBACK_DAYS * 86400) / tf)
            rows.append(
                {
                    "asset": asset_dir.name,
                    "tf": tf,
                    "rows": len(df),
                    "first": ts.min(),
                    "last": ts.max(),
                    "rows_7d": int(len(recent)),
                    "expected_7d": expected_7d,
                    "pct_7d": round(100 * len(recent) / expected_7d, 1) if expected_7d else 0.0,
                }
            )
    return pd.DataFrame(rows)
