"""
ibkr-bridge MCP server.

Stdio MCP wrapper around the bridge's FastAPI adapter (reachable over Tailscale
only, never the public internet). One thin tool per HTTP route. No business
logic here: the guardrails live in the adapter, not in this wrapper, so an
agent that skips MCP and calls HTTP directly still hits them.

Run:
    BRIDGE_URL=http://100.x.y.z:8080 uv run server.py
"""
from __future__ import annotations

import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

BASE_URL = os.environ["BRIDGE_URL"].rstrip("/")  # no default: fail loudly if unset
TIMEOUT = float(os.environ.get("BRIDGE_TIMEOUT", "15"))

mcp = FastMCP("ibkr-bridge")
_client = httpx.Client(base_url=BASE_URL, timeout=TIMEOUT)


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    """Call the adapter and surface 403/503 as structured payloads, not exceptions."""
    try:
        r = _client.request(method, path, **kwargs)
    except httpx.RequestError as e:
        return {"error": "transport", "detail": f"{type(e).__name__}: {e}"}
    if r.status_code in (200, 201):
        return r.json()
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text}
    body["_status"] = r.status_code
    return body


@mcp.tool()
def health() -> dict[str, Any]:
    """Probe the adapter and IB Gateway. Call before the first action of any session.
    Returns {ok, ib_connected, account, halted, halt_reason}. If ib_connected is false,
    IB Gateway may be cold-starting — wait 90s and retry."""
    return _request("GET", "/health")


@mcp.tool()
def account() -> dict[str, Any]:
    """Current paper account snapshot: equity, cash, buying_power, currency, and open positions."""
    return _request("GET", "/account")


@mcp.tool()
def quote(symbol: str, exchange: str | None = None, currency: str | None = None) -> dict[str, Any]:
    """Delayed-frozen quote for `symbol`. Works weekends. Returns bid/ask/last/close.
    `last` is the last frozen tick, not real-time."""
    params: dict[str, str] = {}
    if exchange:
        params["exchange"] = exchange
    if currency:
        params["currency"] = currency
    return _request("GET", f"/quote/{symbol}", params=params)


@mcp.tool()
def historical(symbol: str, period: str = "5 D", bar: str = "1 day") -> dict[str, Any]:
    """Historical bars for `symbol`. `period` examples: '5 D', '1 M', '6 M'. `bar` examples: '1 day', '1 hour'.
    Returns a list of {date, open, high, low, close, volume} wrapped as {bars: [...]}."""
    bars = _request("GET", f"/historical/{symbol}", params={"period": period, "bar": bar})
    if isinstance(bars, list):
        return {"bars": bars}
    return bars  # error payload


@mcp.tool()
def search(q: str) -> dict[str, Any]:
    """Search IBKR contract database. Returns matching contracts with conid, symbol, exchange, name, currency."""
    results = _request("GET", "/search", params={"q": q})
    if isinstance(results, list):
        return {"results": results}
    return results


@mcp.tool()
def place_order(
    symbol: str,
    qty: float,
    side: str,
    type: str = "lmt",
    limit_price: float | None = None,
    tif: str = "DAY",
) -> dict[str, Any]:
    """Submit a paper order. `side`: 'buy' or 'sell'. `type`: 'lmt' or 'mkt'. `tif`: 'DAY' or 'GTC'.
    A 403 with {error:'guardrail', rule, detail} means the order would breach the equity floor or
    the cash buffer — adjust size, do not retry blindly. A 503 with {error:'halted'} means the equity
    floor was breached: STOP, journal, and notify the human operator. Do not try to reset the halt."""
    body: dict[str, Any] = {"symbol": symbol, "qty": qty, "side": side, "type": type, "tif": tif}
    if limit_price is not None:
        body["limit_price"] = limit_price
    return _request("POST", "/order", json=body)


@mcp.tool()
def list_orders() -> dict[str, Any]:
    """Open orders: order_id, symbol, side, qty, filled, status."""
    orders = _request("GET", "/orders")
    if isinstance(orders, list):
        return {"orders": orders}
    return orders


@mcp.tool()
def cancel_order(order_id: int) -> dict[str, Any]:
    """Cancel an open order by id."""
    return _request("DELETE", f"/orders/{order_id}")


@mcp.tool()
def halt_status() -> dict[str, Any]:
    """Current halt state: {halted, since, reason}. If halted, do not attempt orders; notify the human operator."""
    return _request("GET", "/halt")


# NOTE: halt_reset is intentionally NOT exposed as a tool.
# Only the human operator can reset a halt, after reviewing what happened.


if __name__ == "__main__":
    mcp.run()
