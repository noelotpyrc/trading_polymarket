#!/usr/bin/env python3
"""
Polymarket API Endpoint Tester

Exercises Gamma and Data/CLOB endpoints with robust diagnostics to help
distinguish implementation vs API issues.

Endpoints covered:
- Gamma:   /events, /markets
- Data:    /trades
- CLOB:    /prices-history (preferred), with fallback to Data API

Usage examples:
  python polymarket/api_endpoint_tester.py --all \
      --start-date 2024-01-01 --end-date 2024-01-07 --closed true --limit 5

  python polymarket/api_endpoint_tester.py --events --markets \
      --event-id 903193 --limit 10 --verbose

  python polymarket/api_endpoint_tester.py --trades --condition-id 0xdd... \
      --trade-pages 2 --verbose

  python polymarket/api_endpoint_tester.py --prices --condition-id 0xdd... \
      --interval 1d --fidelity 1440 --verbose

Notes
- For prices-history, token id (one of clobTokenIds) is preferred. The tester
  will try to resolve token ids from /events?id=... or /markets?event_id=....
  If unavailable, it will fall back to using condition id directly.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import requests


GAMMA_BASE_DEFAULT = "https://gamma-api.polymarket.com"
DATA_BASE_DEFAULT = "https://data-api.polymarket.com"
CLOB_BASE_DEFAULT = "https://clob.polymarket.com"


def parse_bool(value: Optional[str]) -> Optional[bool]:
    if value is None:
        return None
    v = value.lower()
    if v in {"1", "true", "t", "yes", "y"}:
        return True
    if v in {"0", "false", "f", "no", "n"}:
        return False
    raise argparse.ArgumentTypeError(f"Invalid boolean: {value}")


def iso_date(s: str) -> str:
    # Basic validation; returns the string if valid
    datetime.strptime(s, "%Y-%m-%d")
    return s


@dataclass
class HttpResult:
    ok: bool
    status_code: int
    data: Any
    error: Optional[str] = None
    url: Optional[str] = None
    base: Optional[str] = None
    path: Optional[str] = None
    params: Optional[Dict[str, Any]] = None


def http_get_json(base: str, path: str, params: Dict[str, Any], timeout: int) -> HttpResult:
    url = f"{base}{path}"
    try:
        resp = requests.get(url, params=params, timeout=timeout)
        status = resp.status_code
        try:
            data = resp.json()
        except Exception:
            data = resp.text[:500]
        if 200 <= status < 300:
            return HttpResult(ok=True, status_code=status, data=data, url=url, base=base, path=path, params=params)
        return HttpResult(ok=False, status_code=status, data=data, error=f"HTTP {status}", url=url, base=base, path=path, params=params)
    except requests.RequestException as e:
        return HttpResult(ok=False, status_code=-1, data=None, error=str(e), url=url, base=base, path=path, params=params)


def print_result(title: str, res: HttpResult, verbose: bool = False, sample_keys: int = 15) -> None:
    print(f"\n=== {title} ===")
    print(f"URL: {res.url}")
    print(f"Status: {res.status_code} | OK: {res.ok}")
    if res.error:
        print(f"Error: {res.error}")
    if verbose:
        print(f"Params: {json.dumps(res.params, default=str)}")
    # Show response shape
    data = res.data
    if isinstance(data, list):
        print(f"Response: list[{len(data)}]")
        if data:
            first = data[0]
            if isinstance(first, dict):
                keys = list(first.keys())[:sample_keys]
                print(f"First item keys: {keys}")
    elif isinstance(data, dict):
        keys = list(data.keys())[:sample_keys]
        print(f"Response: object with keys: {keys}")
    else:
        print(f"Response (truncated): {str(data)[:200]}")


def resolve_token_ids_from_event(gamma_base: str, event_id: str, timeout: int, verbose: bool) -> List[str]:
    res = http_get_json(gamma_base, "/events", {"id": event_id}, timeout)
    print_result("Gamma /events?id=...", res, verbose)
    token_ids: List[str] = []
    if res.ok and isinstance(res.data, list) and res.data:
        evt = res.data[0]
        for m in evt.get("markets", []) or []:
            token_field = m.get("clobTokenIds") or m.get("clob_token_ids")
            if isinstance(token_field, str):
                try:
                    ids = json.loads(token_field)
                except Exception:
                    ids = []
            elif isinstance(token_field, list):
                ids = token_field
            else:
                ids = []
            for tid in ids or []:
                if isinstance(tid, str):
                    token_ids.append(tid)
    return token_ids


def resolve_token_ids_from_markets(gamma_base: str, event_id: str, timeout: int, verbose: bool) -> List[str]:
    res = http_get_json(gamma_base, "/markets", {"event_id": event_id, "closed": True, "limit": 100}, timeout)
    print_result("Gamma /markets?event_id=...", res, verbose)
    token_ids: List[str] = []
    if res.ok and isinstance(res.data, list):
        for m in res.data:
            token_field = m.get("clobTokenIds") or m.get("clob_token_ids")
            if isinstance(token_field, str):
                try:
                    ids = json.loads(token_field)
                except Exception:
                    ids = []
            elif isinstance(token_field, list):
                ids = token_field
            else:
                ids = []
            for tid in ids or []:
                if isinstance(tid, str):
                    token_ids.append(tid)
    return token_ids


def resolve_clob_tokens_from_condition(
    clob_base: str,
    condition_id: str,
    timeout: int,
    verbose: bool,
    max_pages: int = 50,
    page_limit: int = 500,
) -> List[str]:
    """Try to resolve CLOB token ids from the CLOB markets endpoint.

    Some deployments expose tokens via /markets with different shapes:
      - { data: [ { condition_id, tokens: [{ token_id, outcome }, ...] } ] }
      - [ { conditionId, tokens: [...] } ]
      - markets array directly
    We try a few variants and normalize to a flat list of token_id strings.
    """
    candidates: List[Tuple[str, Dict[str, Any]]] = [
        ("CLOB /markets?condition_id", {"condition_id": condition_id, "limit": page_limit}),
        ("CLOB /markets?conditionId", {"conditionId": condition_id, "limit": page_limit}),
    ]
    token_ids: List[str] = []
    for label, params in candidates:
        seen_any = False
        page = 0
        cursor: Optional[str] = None
        while page < max_pages:
            page_params = dict(params)
            if cursor:
                page_params["cursor"] = cursor
            res = http_get_json(clob_base, "/markets", page_params, timeout)
            if page == 0:
                print_result(label, res, verbose)
            else:
                print_result(f"{label} (page {page+1})", res, verbose)
            if not res.ok:
                break
            data = res.data
            rows: List[Dict[str, Any]] = []
            next_cursor: Optional[str] = None
            if isinstance(data, dict) and "data" in data and isinstance(data["data"], list):
                rows = data["data"]
                next_cursor = data.get("next_cursor")
            elif isinstance(data, dict) and "markets" in data and isinstance(data["markets"], list):
                rows = data["markets"]
                next_cursor = data.get("next_cursor")
            elif isinstance(data, list):
                rows = data
            else:
                break

            seen_any = True
            # Filter rows strictly for our condition id
            norm_condition = str(condition_id).lower()
            for row in rows:
                row_cid = str(row.get("condition_id") or row.get("conditionId") or row.get("market") or "").lower()
                if not row_cid or row_cid != norm_condition:
                    continue
                tokens = row.get("tokens")
                if isinstance(tokens, list):
                    for t in tokens:
                        tid = t.get("token_id") or t.get("tokenId") or t.get("id")
                        if isinstance(tid, (str, int)):
                            token_ids.append(str(tid))
            if token_ids:
                break
            if next_cursor:
                cursor = next_cursor
                page += 1
                continue
            break
        if token_ids or seen_any:
            # If we saw any rows for this query, no need to try the next variant
            break

    # As a last resort, paginate without filters and match client-side
    if not token_ids:
        label = "CLOB /markets (no filter)"
        cursor = None
        page = 0
        while page < max_pages:
            res = http_get_json(clob_base, "/markets", {"limit": page_limit, **({"cursor": cursor} if cursor else {})}, timeout)
            print_result(f"{label} (page {page+1})", res, verbose)
            if not res.ok:
                break
            data = res.data
            rows: List[Dict[str, Any]] = []
            next_cursor: Optional[str] = None
            if isinstance(data, dict) and "data" in data and isinstance(data["data"], list):
                rows = data["data"]
                next_cursor = data.get("next_cursor")
            elif isinstance(data, dict) and "markets" in data and isinstance(data["markets"], list):
                rows = data["markets"]
                next_cursor = data.get("next_cursor")
            elif isinstance(data, list):
                rows = data
            else:
                break
            norm_condition = str(condition_id).lower()
            for row in rows:
                row_cid = str(row.get("condition_id") or row.get("conditionId") or row.get("market") or "").lower()
                if not row_cid or row_cid != norm_condition:
                    continue
                tokens = row.get("tokens")
                if isinstance(tokens, list):
                    for t in tokens:
                        tid = t.get("token_id") or t.get("tokenId") or t.get("id")
                        if isinstance(tid, (str, int)):
                            token_ids.append(str(tid))
            if token_ids:
                break
            if next_cursor:
                cursor = next_cursor
                page += 1
                continue
            break
    return token_ids


def test_events(gamma_base: str, args: argparse.Namespace) -> None:
    params: Dict[str, Any] = {
        "limit": args.limit,
        "offset": args.offset,
    }
    if args.order:
        params["order"] = args.order
        params["ascending"] = args.ascending
    if args.event_id:
        params["id"] = args.event_id
    if args.closed is not None:
        params["closed"] = args.closed
    if args.active is not None:
        params["active"] = args.active
    if args.volume_min is not None:
        params["volume_min"] = args.volume_min
    if args.volume_max is not None:
        params["volume_max"] = args.volume_max
    if args.start_date:
        params["start_date_min"] = args.start_date
    if args.end_date:
        params["start_date_max"] = args.end_date

    res = http_get_json(gamma_base, "/events", params, args.timeout)
    print_result("Gamma /events", res, args.verbose)


def test_markets(gamma_base: str, args: argparse.Namespace) -> None:
    params: Dict[str, Any] = {
        "limit": args.limit,
        "offset": args.offset,
    }
    if args.event_id:
        params["event_id"] = args.event_id
    if args.closed is not None:
        params["closed"] = args.closed
    res = http_get_json(gamma_base, "/markets", params, args.timeout)
    print_result("Gamma /markets", res, args.verbose)


def test_trades(data_base: str, args: argparse.Namespace) -> None:
    if not args.condition_id:
        print("Skipping Data /trades: --condition-id is required")
        return

    # Try both parameter names
    for key in ("market", "conditionId"):
        params: Dict[str, Any] = {
            key: args.condition_id,
            "limit": args.trade_limit,
            "offset": 0,
        }
        if args.side:
            params["side"] = args.side
        if args.taker_only is not None:
            params["takerOnly"] = args.taker_only

        res = http_get_json(data_base, "/trades", params, args.timeout)
        print_result(f"Data /trades using '{key}'", res, args.verbose)

        # Attempt a second page if first page returns the page limit
        if res.ok and isinstance(res.data, list) and len(res.data) == args.trade_limit and args.trade_pages > 1:
            params["offset"] = args.trade_limit
            res2 = http_get_json(data_base, "/trades", params, args.timeout)
            print_result(f"Data /trades (page 2) using '{key}'", res2, args.verbose)


def test_prices(clob_base: str, data_base: str, gamma_base: str, args: argparse.Namespace) -> None:
    # Determine market param: prefer CLOB token id, else fall back to condition id
    market_param = args.token_id or None

    # First try to resolve CLOB token ids directly from CLOB /markets using condition id
    if not market_param and args.condition_id:
        clob_tokens = resolve_clob_tokens_from_condition(clob_base, args.condition_id, args.timeout, args.verbose)
        if clob_tokens:
            market_param = clob_tokens[0]
            print(f"Resolved CLOB token id from condition_id {args.condition_id}: {market_param}")

    # If still not found, try Gamma embeddings (may be different identifier and not valid for CLOB)
    if not market_param and args.event_id:
        token_ids = resolve_token_ids_from_event(gamma_base, args.event_id, args.timeout, args.verbose)
        if not token_ids:
            token_ids = resolve_token_ids_from_markets(gamma_base, args.event_id, args.timeout, args.verbose)
        if token_ids:
            market_param = token_ids[0]
            print(f"Resolved token candidate from Gamma (may differ from CLOB): {market_param}")

    # Final fallback: use condition id directly (works on some deployments)
    if not market_param and args.condition_id:
        market_param = args.condition_id
        print("Falling back to using condition id as market param")

    if not market_param:
        print("Skipping prices-history: need --token-id or --condition-id (with --event-id to resolve token)")
        return

    # Build params: interval OR explicit timestamps
    params_interval: Dict[str, Any] = {"market": market_param, "fidelity": args.fidelity}
    if args.interval:
        params_interval["interval"] = args.interval
    else:
        params_interval["interval"] = "1d"

    params_ts: Dict[str, Any] = {"market": market_param, "fidelity": args.fidelity}
    if args.start_ts and args.end_ts:
        params_ts.update({"startTs": args.start_ts, "endTs": args.end_ts})
    else:
        # Defaults to last 7 days
        end_ts = int(time.time())
        start_ts = end_ts - 7 * 24 * 60 * 60
        params_ts.update({"startTs": start_ts, "endTs": end_ts})

    # Try CLOB first, then Data API as fallback
    for base, label in ((clob_base, "CLOB"), (data_base, "Data")):
        res1 = http_get_json(base, "/prices-history", params_interval, args.timeout)
        print_result(f"{label} /prices-history (interval)", res1, args.verbose)
        # Normalize response shape for readability
        if res1.ok and isinstance(res1.data, dict) and "history" in res1.data:
            hist = res1.data.get("history")
            print(f"history length: {len(hist) if isinstance(hist, list) else 'n/a'}")

        res2 = http_get_json(base, "/prices-history", params_ts, args.timeout)
        print_result(f"{label} /prices-history (timestamps)", res2, args.verbose)
        if res2.ok and isinstance(res2.data, dict) and "history" in res2.data:
            hist = res2.data.get("history")
            print(f"history length: {len(hist) if isinstance(hist, list) else 'n/a'}")


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Polymarket API Endpoint Tester")
    # What to test
    p.add_argument("--events", action="store_true", help="Test Gamma /events")
    p.add_argument("--markets", action="store_true", help="Test Gamma /markets")
    p.add_argument("--trades", action="store_true", help="Test Data /trades")
    p.add_argument("--prices", action="store_true", help="Test CLOB/Data /prices-history")
    p.add_argument("--all", action="store_true", help="Test all of the above")

    # Selection
    p.add_argument("--event-id", type=str, help="Event id for filtering and token id resolution")
    p.add_argument("--condition-id", type=str, help="Condition id for trades and prices")
    p.add_argument("--token-id", type=str, help="Token id (preferred for prices-history)")

    # Events/Markets filters
    p.add_argument("--closed", type=parse_bool, help="Filter closed items (true/false)")
    p.add_argument("--active", type=parse_bool, help="Filter active items (true/false)")
    p.add_argument("--volume-min", type=float, help="Min volume")
    p.add_argument("--volume-max", type=float, help="Max volume")
    p.add_argument("--start-date", type=iso_date, help="Start date YYYY-MM-DD")
    p.add_argument("--end-date", type=iso_date, help="End date YYYY-MM-DD")
    p.add_argument("--order", type=str, default="volume", help="Order field (e.g., volume, liquidity)")
    p.add_argument("--ascending", action="store_true", help="Ascending order")

    # Trades
    p.add_argument("--trade-limit", type=int, default=500, help="Trades page size (max 500)")
    p.add_argument("--trade-pages", type=int, default=1, help="Number of pages to request if full page")
    p.add_argument("--side", type=str, choices=["BUY", "SELL"], help="Trade side filter")
    p.add_argument("--taker-only", type=parse_bool, help="takerOnly flag (default true)")

    # Prices
    p.add_argument("--interval", type=str, choices=["1m", "1w", "1d", "6h", "1h", "max"], help="Interval mode")
    p.add_argument("--fidelity", type=int, default=1440, help="Resolution in minutes")
    p.add_argument("--start-ts", type=int, help="Start timestamp UTC (seconds)")
    p.add_argument("--end-ts", type=int, help="End timestamp UTC (seconds)")

    # Generic
    p.add_argument("--limit", type=int, default=10, help="Generic page size for events/markets")
    p.add_argument("--offset", type=int, default=0, help="Generic pagination offset")
    p.add_argument("--timeout", type=int, default=30, help="HTTP timeout in seconds")
    p.add_argument("--verbose", action="store_true", help="Print request params and extra info")

    # Base URLs
    p.add_argument("--gamma-base", type=str, default=GAMMA_BASE_DEFAULT, help="Gamma API base URL")
    p.add_argument("--data-base", type=str, default=DATA_BASE_DEFAULT, help="Data API base URL")
    p.add_argument("--clob-base", type=str, default=CLOB_BASE_DEFAULT, help="CLOB API base URL")

    args = p.parse_args(argv)

    if args.all:
        args.events = args.markets = args.trades = args.prices = True

    # Run tests
    if args.events:
        test_events(args.gamma_base, args)

    if args.markets:
        test_markets(args.gamma_base, args)

    if args.trades:
        test_trades(args.data_base, args)

    if args.prices:
        test_prices(args.clob_base, args.data_base, args.gamma_base, args)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())


