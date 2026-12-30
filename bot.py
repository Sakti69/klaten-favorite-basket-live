"""Klaten Favorite Basket — live paper bot for predicted-predictions-week-01.

One decision pass per run (cron-friendly). Conservative favorite basket:
MPPM(gamma=10) punishes variance, so total exposure is capped at 7.5% of
equity across up to 10 diversified binary contracts, each bought on its
favorite side priced 0.86-0.96 with a tight spread and real liquidity.
Contracts resolving inside or just after the race window are preferred
(convergence toward $1 is the return source); far-dated liquid favorites
fill remaining slots. Positions are sold when the held side reaches
0.99 (lock in), falls to 0.65 (cut), or at the pre-deadline flatten.

Prices and instruments come from predicted.gg's own API
(GET /v1/assets?class=prediction and /v1/assets/prediction/<slug>/market),
so no external price feed is needed. Every race order is tagged
mf1.<commit8>.<n>. Secrets: CT_API_KEY from environment only.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
COMMIT8 = os.environ.get("RACE_COMMIT8", "00000000")
STATE = Path(os.environ.get("BOT_STATE", Path.home() / ".klaten-favorite-basket-state.json"))
FLATTEN_AT = datetime(2027, 1, 2, 20, 0, tzinfo=timezone.utc)
DEADLINE = datetime(2027, 1, 2, 23, 47, tzinfo=timezone.utc)
MAX_POSITIONS = 10
PER_POSITION_FRAC = 0.0075  # 0.75% of equity each, 7.5% total cap
FAV_MIN, FAV_MAX = 0.86, 0.96
MAX_SPREAD = 0.02
MIN_LIQUIDITY = 30_000
TAKE_PROFIT = 0.99
STOP_LOSS = 0.65


SESSION = requests.Session()


def http_json(path, payload=None, auth=None):
    last = None
    for _ in range(3):  # the API occasionally drops a response; orders are idempotent by client_order_id
        try:
            resp = SESSION.request(
                "GET" if payload is None else "POST", f"{API}{path}",
                json=payload, timeout=30,
                headers={"User-Agent": "klaten-favorite-basket", **(auth or {})})
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # retry transient transport failures
            last = exc
    raise last


def parse_ts(text):
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def fetch_candidates(auth):
    """All listed prediction assets with live market price/liquidity."""
    assets, cursor = [], ""
    while True:
        page = http_json("/v1/assets?class=prediction&limit=50"
                         + (f"&cursor={cursor}" if cursor else ""), auth=auth)
        assets += page.get("items") or []
        if not page.get("has_more"):
            break
        cursor = page.get("next_cursor") or ""
        if not cursor:
            break

    def enrich(asset):
        try:
            m = http_json(f"/v1/assets/prediction/{asset['slug']}/market", auth=auth)
            yes = float(m["price"])
            return {**asset, "yes": yes, "bid": float(m["bid"]), "ask": float(m["ask"]),
                    "ends_at": parse_ts(m.get("ends_at")),
                    "liquidity": float(m.get("liquidity") or 0)}
        except Exception:
            return None

    # Only symbols the venue currently accepts opening orders on
    # (close_only / proposed-resolution contracts reject buys).
    tradable, cursor = set(), ""
    while True:
        page = http_json("/v1/instruments?asset_class=prediction"
                         "&resolution_status=open&limit=500"
                         + (f"&cursor={cursor}" if cursor else ""), auth=auth)
        for item in page.get("items") or []:
            if item.get("tradable") and not item.get("close_only"):
                tradable.add(item["symbol"])
        if not page.get("has_more"):
            break
        cursor = page.get("next_cursor") or ""
        if not cursor:
            break

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        rows = [r for r in pool.map(enrich, assets) if r]
    for r in rows:
        r["tradable_symbols"] = [s for s in r.get("symbols") or [] if s in tradable]
    for r in rows:
        r["side"] = "YES" if r["yes"] >= 0.5 else "NO"
        r["fav"] = max(r["yes"], 1.0 - r["yes"])
        r["symbol"] = next((s for s in r.get("tradable_symbols") or []
                            if f"_{r['side']}." in s), None)
    return rows


def held_side_price(row, symbol):
    return row["yes"] if "_YES." in symbol else 1.0 - row["yes"]


def main():
    key = os.environ["CT_API_KEY"]
    auth = {"Authorization": f"Bearer {key}"}
    dry = "--dry-run" in sys.argv
    now = datetime.now(timezone.utc)
    flatten = "--flatten" in sys.argv or now >= FLATTEN_AT
    state = json.loads(STATE.read_text()) if STATE.exists() else {"n": 0}

    account = http_json("/v1/account", auth=auth)
    equity = float(account.get("equity") or account["cash"])
    pos_doc = http_json("/v1/positions", auth=auth)
    positions = {}
    for p in pos_doc.get("items") or pos_doc.get("positions") or []:
        qty = float(p.get("qty") or p.get("quantity") or 0)
        if qty > 0:
            positions[p["symbol"]] = qty
    print(f"equity={equity:.2f} positions={positions} flatten={flatten} dry={dry}")

    rows = fetch_candidates(auth)
    by_symbol = {}
    for r in rows:
        for s in r.get("symbols") or []:
            by_symbol[s] = r

    def place(order):
        state["n"] += 1
        order = {"client_order_id": f"mf1.{COMMIT8}.{state['n']}", **order}
        print("ORDER", json.dumps(order))
        if dry:
            return True
        try:
            resp = http_json("/v1/orders", payload=order, auth=auth)
        except Exception as exc:  # a refused order is not a fill; keep going
            print("REJECTED", str(exc)[:300])
            STATE.write_text(json.dumps(state))
            return False
        print("ACCEPTED", json.dumps(resp)[:300])
        STATE.write_text(json.dumps(state))
        return True

    # Exits first: flatten, take-profit, stop-loss.
    for symbol, qty in list(positions.items()):
        row = by_symbol.get(symbol)
        price = held_side_price(row, symbol) if row else None
        reason = None
        if flatten:
            reason = "flatten"
        elif price is not None and price >= TAKE_PROFIT:
            reason = f"take-profit {price:.3f}"
        elif price is not None and price <= STOP_LOSS:
            reason = f"stop-loss {price:.3f}"
        if reason:
            print(f"SELL {symbol} qty={qty} ({reason})")
            place({"symbol": symbol, "asset_class": "prediction", "side": "sell",
                   "type": "market", "qty": f"{qty:.2f}", "time_in_force": "gtc"})
            positions.pop(symbol, None)
    if flatten:
        if not dry:
            STATE.write_text(json.dumps(state))
        return 0

    # Entries: near-resolution favorites first, then far-dated liquid ones.
    def eligible(r):
        if not r["symbol"]:
            return False
        if not (FAV_MIN <= r["fav"] <= FAV_MAX):
            return False
        if r["ask"] - r["bid"] > MAX_SPREAD or r["liquidity"] < MIN_LIQUIDITY:
            return False
        if r["ends_at"] is not None and r["ends_at"] <= now:
            return False
        return True

    cands = [r for r in rows if eligible(r)]
    near = [r for r in cands if r["ends_at"] and r["ends_at"] <= DEADLINE]
    far = [r for r in cands if not (r["ends_at"] and r["ends_at"] <= DEADLINE)]
    near.sort(key=lambda r: -r["liquidity"])
    far.sort(key=lambda r: -r["liquidity"])
    # Theme dedupe: two contracts on the same event (e.g. Fed hike YES and
    # Fed no-change NO) are one correlated bet, not diversification.
    stop = {"will", "the", "by", "in", "of", "at", "end", "december", "january",
            "2026", "2027", "2028", "a", "an", "to", "after", "through", "be"}
    slug_by_symbol = {s: r["slug"] for r in rows for s in r.get("symbols") or []}

    def theme(slug):
        return {t for t in slug.split("-") if t not in stop and not t.isdigit()}

    picked_themes = [theme(slug_by_symbol[s]) for s in positions if s in slug_by_symbol]

    def correlated(slug):
        mine = theme(slug)
        return any(len(mine & other) / max(1, len(mine | other)) > 0.35
                   for other in picked_themes)

    target_usd = equity * PER_POSITION_FRAC
    held_value = sum(qty * held_side_price(by_symbol[s], s)
                     for s, qty in positions.items() if s in by_symbol)
    print(f"candidates near={len(near)} far={len(far)} held_value=${held_value:.0f} "
          f"target_each=${target_usd:.0f}")
    for r in near + far:
        if len(positions) >= MAX_POSITIONS:
            break
        if held_value + target_usd > equity * PER_POSITION_FRAC * MAX_POSITIONS:
            break
        if r["symbol"] in positions:
            continue
        # Skip the opposite side of a market already held.
        if any(s.split("_YES.")[0].split("_NO.")[0] == r["symbol"].split("_YES.")[0].split("_NO.")[0]
               for s in positions):
            continue
        if correlated(r["slug"]):
            print(f"SKIP correlated {r['slug']}")
            continue
        print(f"BUY {r['symbol']} fav={r['fav']:.3f} liq={r['liquidity']:.0f} "
              f"ends={r['ends_at']} notional=${target_usd:.0f} | {r['name'][:70]}")
        if not place({"symbol": r["symbol"], "asset_class": "prediction", "side": "buy",
                      "type": "market", "notional": f"{target_usd:.2f}",
                      "time_in_force": "gtc"}):
            continue
        positions[r["symbol"]] = target_usd / r["fav"]
        picked_themes.append(theme(r["slug"]))
        held_value += target_usd
    if not dry:
        STATE.write_text(json.dumps(state))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
