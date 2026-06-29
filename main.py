"""CLI entrypoint for the Quotex forward-accumulating data collector.

Modes:
  assets    List the currency-pair assets that would be collected (no storage writes).
  once      Run a single snapshot pass over all assets x timeframes and store it.
  loop      Repeat snapshots every --interval seconds, building history forward.
  validate  Print a coverage report from what is already stored on disk.

Examples:
  python main.py assets
  python main.py once --limit 3
  python main.py loop --interval 60
  python main.py validate
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time

import config
import storage


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def _apply_overrides(args) -> list[int]:
    """Apply CLI overrides onto config and return the timeframes to use."""
    if args.otc_only:
        config.OTC_ONLY = True
    if args.open_only:
        config.OPEN_ONLY = True
    if args.timeframes:
        return [int(t) for t in args.timeframes.split(",")]
    return config.TIMEFRAMES


async def _connect_and_discover(args):
    import auth
    import collector

    client = await auth.connect()
    assets = await collector.discover_assets(client)
    if args.assets_filter:
        wanted = {a.strip() for a in args.assets_filter.split(",")}
        assets = [a for a in assets if a in wanted]
    if args.limit:
        assets = assets[: args.limit]
    return client, assets, collector


async def cmd_assets(args) -> None:
    client, assets, _ = await _connect_and_discover(args)
    try:
        print(f"\n{len(assets)} assets selected:")
        for a in assets:
            print(f"  {a}")
    finally:
        await client.disconnect()


async def cmd_once(args) -> None:
    timeframes = _apply_overrides(args)
    client, assets, collector = await _connect_and_discover(args)
    try:
        if not assets:
            print("No assets matched the current filters. Try --otc-only off or check market hours.")
            return
        print(f"Snapshotting {len(assets)} assets x {timeframes} ...")
        summary = await collector.snapshot_all(client, assets, timeframes)
        print(f"Done: {summary['fetched_pairs']} asset/tf pairs, {summary['new_rows']} new rows stored.")
    finally:
        await client.disconnect()


async def cmd_loop(args) -> None:
    timeframes = _apply_overrides(args)
    client, assets, collector = await _connect_and_discover(args)
    interval = args.interval or config.LOOP_INTERVAL
    try:
        if not assets:
            print("No assets matched the current filters.")
            return
        print(f"Looping every {interval}s over {len(assets)} assets x {timeframes}. Ctrl-C to stop.")
        iteration = 0
        while True:
            iteration += 1
            start = time.time()
            if not client.is_connected:
                logging.info("Reconnecting...")
                if not await client.connect():
                    logging.error("Reconnect failed; retrying in %ss", interval)
                    await asyncio.sleep(interval)
                    continue
            summary = await collector.snapshot_all(client, assets, timeframes)
            print(
                f"[iter {iteration}] +{summary['new_rows']} new rows "
                f"({summary['fetched_pairs']} pairs in {time.time() - start:.0f}s)"
            )
            elapsed = time.time() - start
            await asyncio.sleep(max(0, interval - elapsed))
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        await client.disconnect()


def cmd_validate(args) -> None:
    timeframes = _apply_overrides(args)
    tf = timeframes[0] if (args.timeframes and len(timeframes) == 1) else None
    df = storage.report(timeframe=tf)
    if df.empty:
        print("No stored data yet. Run `python main.py once` first.")
        return
    import pandas as pd

    with pd.option_context("display.max_rows", None, "display.width", 200):
        print(df.to_string(index=False))
    print(
        f"\nLast-{config.LOOKBACK_DAYS}-day completeness shown as pct_7d "
        f"(100% = a full {config.LOOKBACK_DAYS} days of candles for that timeframe)."
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Quotex forward-accumulating candle collector")
    p.add_argument("mode", choices=["assets", "once", "loop", "validate"])
    p.add_argument("--limit", type=int, default=0, help="Cap number of assets (testing)")
    p.add_argument("--assets", dest="assets_filter", default="", help="Comma-separated symbols to restrict to")
    p.add_argument("--timeframes", default="", help="Comma-separated seconds, e.g. 60,300,900")
    p.add_argument("--interval", type=int, default=0, help="Loop interval seconds (loop mode)")
    p.add_argument("--otc-only", action="store_true", help="Collect only OTC pairs (24/7)")
    p.add_argument("--open-only", action="store_true", help="Collect only currently-open assets")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def main() -> None:
    args = build_parser().parse_args()
    _setup_logging(args.verbose)

    if args.mode == "validate":
        cmd_validate(args)
        return

    handlers = {"assets": cmd_assets, "once": cmd_once, "loop": cmd_loop}
    try:
        asyncio.run(handlers[args.mode](args))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
