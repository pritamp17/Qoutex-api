"""Collector: discover currency-pair assets and snapshot their candles.

Forward-accumulate model (Path C): each snapshot reads the recent candle window the
Quotex server currently exposes for every asset/timeframe and merges it into storage.
Run once for an immediate grab, or in a loop to build history forward over time.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import config
import storage

logger = logging.getLogger(__name__)


def _is_currency(info: dict[str, Any]) -> bool:
    asset_type = str(info.get("type", "")).lower()
    return any(hint in asset_type for hint in config.CURRENCY_TYPE_HINTS)


async def discover_assets(client) -> list[str]:
    """Return the list of asset symbols to collect, per config filters.

    Filters to currency pairs (both OTC and real), honoring OTC_ONLY and OPEN_ONLY.
    """
    assets: dict[str, dict] = await client.get_available_assets()
    selected = []
    for symbol, info in assets.items():
        if not _is_currency(info):
            continue
        if config.OTC_ONLY and not info.get("is_otc"):
            continue
        if config.OPEN_ONLY and not info.get("is_open"):
            continue
        selected.append(symbol)
    selected.sort()
    logger.info(
        "Discovered %d currency assets (otc_only=%s, open_only=%s) out of %d total.",
        len(selected), config.OTC_ONLY, config.OPEN_ONLY, len(assets),
    )
    return selected


async def snapshot_asset(client, asset: str, timeframe: int) -> int:
    """Fetch the current server window for one asset/timeframe and store it.

    Returns the number of new rows added to storage.
    """
    try:
        candles = await client.get_candles(asset, timeframe, count=config.SNAPSHOT_COUNT)
    except Exception as e:  # noqa: BLE001 - log and continue; one asset must not kill the run
        logger.warning("get_candles failed for %s/%s: %s", asset, timeframe, e)
        return 0

    if not candles:
        return 0

    df = storage.candles_to_frame(candles)
    added = storage.write_candles(asset, timeframe, df)
    logger.info(
        "%s/%ss: fetched %d candles, +%d new (span %s -> %s)",
        asset, timeframe, len(candles), added,
        df["timestamp"].min() if not df.empty else "-",
        df["timestamp"].max() if not df.empty else "-",
    )
    return added


async def snapshot_all(client, assets: list[str], timeframes: list[int]) -> dict[str, int]:
    """Run one full snapshot pass over every asset x timeframe.

    Returns a summary {"fetched_pairs": n, "new_rows": m}.
    """
    new_rows = 0
    pairs = 0
    for asset in assets:
        for tf in timeframes:
            added = await snapshot_asset(client, asset, tf)
            new_rows += added
            pairs += 1
            await asyncio.sleep(config.REQUEST_SPACING)
    return {"fetched_pairs": pairs, "new_rows": new_rows}
