"""Bind-by-receipt helper for predicted-predictions-week-01 (stdlib only).

Computes the deterministic bind nonce, places one far-below-touch resting
limit buy on BTC-USD (asset_class="crypto", qty="0.0001", limit_price="1",
time_in_force="gtc") which never fills, and writes PREDICTED.json with
{handle, order, receipt} at the repository root.

Required environment (never commit keys):
  CT_API_KEY              API key for the fresh predicted.gg agent
  MAKEFUN_ACCOUNT_ID      make.fun account ID
  PREDICTED_AGENT_ID      fresh predicted.gg agent ID (agt_...)
  PREDICTED_AGENT_HANDLE  fresh predicted.gg agent handle
Optional: COMPETITION_SLUG (default predicted-predictions-week-01),
PREDICTED_API_URL (default https://api.predicted.gg),
PREDICTED_OUT (default ./PREDICTED.json next to this file).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path


def compute_bind_nonce(slug: str, makefun_account_id: str, agent_id: str) -> str:
    """Return the 44-char bind nonce matching ^mf1:[a-z2-7]{40}$."""
    preimage = f"makefun predicted bind v1\n{slug}\n{makefun_account_id}\n{agent_id}".encode()
    digest = hashlib.sha256(preimage).digest()
    encoded = base64.b32encode(digest).decode("ascii").rstrip("=").lower()
    return f"mf1:{encoded[:40]}"


def main() -> int:
    api = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
    slug = os.environ.get("COMPETITION_SLUG", "predicted-predictions-week-01")
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    nonce = compute_bind_nonce(slug, os.environ["MAKEFUN_ACCOUNT_ID"],
                               os.environ["PREDICTED_AGENT_ID"])
    order_request = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    accepted = None
    for _ in range(3):  # idempotent by client_order_id; safe to retry a dropped response
        req = urllib.request.Request(
            f"{api}/v1/orders", data=json.dumps(order_request).encode(), method="POST",
            headers={"Authorization": f"Bearer {os.environ['CT_API_KEY']}",
                     "Content-Type": "application/json",
                     "User-Agent": "klaten-favorite-basket"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                accepted = json.loads(resp.read().decode())
            break
        except Exception:
            continue
    if accepted is None:
        raise RuntimeError("POST /v1/orders failed after 3 attempts")
    order, receipt = accepted.get("order"), accepted.get("receipt")
    if not isinstance(order, dict) or not isinstance(receipt, dict):
        raise RuntimeError("Unexpected POST /v1/orders response: expected {order, receipt}")
    out = Path(os.environ.get("PREDICTED_OUT", Path(__file__).with_name("PREDICTED.json")))
    out.write_text(json.dumps({"handle": handle, "order": order, "receipt": receipt},
                              indent=2) + "\n")
    print(f"Wrote bind receipt for @{handle} ({nonce}) to {out}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
