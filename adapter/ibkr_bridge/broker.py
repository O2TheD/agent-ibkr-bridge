"""ib_async wrapper — all IB Gateway calls live here.

Exposes only what the bridge needs. No strategy, no decisions.
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Optional

from ib_async import IB, Contract, LimitOrder, MarketOrder, Stock

log = logging.getLogger(__name__)

IB_HOST = os.environ.get("IB_HOST", "ib-gateway")
IB_PORT = int(os.environ.get("IB_PORT", "4002"))
CLIENT_ID = int(os.environ.get("IB_CLIENT_ID", "7"))

_ib = IB()
_lock = asyncio.Lock()


# ── Connection ────────────────────────────────────────────────────────────────

async def connect() -> None:
    if _ib.isConnected():
        return
    log.info("Connecting to IB Gateway %s:%s", IB_HOST, IB_PORT)
    await _ib.connectAsync(IB_HOST, IB_PORT, clientId=CLIENT_ID, timeout=15)
    _ib.reqMarketDataType(4)  # delayed-frozen, weekend-safe (sync method)
    log.info("Connected. Account: %s", account_id())


async def ensure_connected() -> None:
    """Reconnect if needed (called at each request)."""
    if not _ib.isConnected():
        log.warning("IB disconnected, attempting reconnect")
        try:
            await connect()
        except Exception as exc:
            log.error("Reconnect failed: %s", exc)
            raise


def is_connected() -> bool:
    return _ib.isConnected()


def account_id() -> Optional[str]:
    accts = _ib.managedAccounts()
    if accts:
        return accts[0]
    return None


async def disconnect() -> None:
    if _ib.isConnected():
        _ib.disconnect()
        log.info("Disconnected from IB Gateway")


# ── Account ───────────────────────────────────────────────────────────────────

async def get_account() -> dict:
    async with _lock:
        await ensure_connected()
        acct = account_id()

        # accountValues() reads from the auto-subscription that ib_async opens on
        # connect; reqAccountSummaryAsync returned empty in this image, so use the
        # subscription cache directly.
        vals = _ib.accountValues(acct or "")
        # Prefer BASE-currency rows (account base currency); fall back to first.
        by_tag: dict[str, tuple[str, str]] = {}
        for v in vals:
            if v.tag in by_tag and by_tag[v.tag][1] == "BASE":
                continue
            by_tag[v.tag] = (v.value, v.currency)

        def _num(tag: str, default: float = 0.0) -> float:
            try:
                return float(by_tag.get(tag, ("0", ""))[0])
            except (TypeError, ValueError):
                return default

        equity = _num("NetLiquidationByCurrency") or _num("NetLiquidation")
        cash = _num("TotalCashBalance") or _num("TotalCashValue")
        buying_power = _num("BuyingPower", cash)
        # Base currency: NetLiquidation row carries the account's base currency code.
        currency = next(
            (v.currency for v in vals if v.tag == "NetLiquidation" and v.currency and v.currency != "BASE"),
            "USD",
        )

        positions_raw = _ib.positions(acct)
        positions = []
        for pos in positions_raw:
            ticker = _ib.ticker(pos.contract)
            mkt = (ticker.marketPrice() if ticker else None) or pos.avgCost
            pnl = (mkt - pos.avgCost) * pos.position
            positions.append({
                "symbol": pos.contract.symbol,
                "qty": pos.position,
                "avg_cost": pos.avgCost,
                "market_price": mkt,
                "unrealized_pnl": pnl,
            })

        return {
            "equity": equity,
            "cash": cash,
            "buying_power": buying_power,
            "currency": currency,
            "positions": positions,
        }


# ── Market data ───────────────────────────────────────────────────────────────

def _stock(symbol: str, exchange: str = "SMART", currency: str = "USD") -> Stock:
    return Stock(symbol, exchange, currency)


async def get_quote(
    symbol: str,
    exchange: str = "SMART",
    currency: str = "USD",
) -> dict:
    async with _lock:
        await ensure_connected()
        contract = _stock(symbol, exchange, currency)
        [qualified] = await _ib.qualifyContractsAsync(contract)
        # reqTickersAsync's snapshot completion never fires for delayed-frozen on
        # IBKR. Use the subscription pattern: reqMktData + brief wait + cancel.
        ticker = _ib.reqMktData(qualified, "", False, False)
        await asyncio.sleep(2.5)
        _ib.cancelMktData(qualified)

        def _f(v) -> Optional[float]:
            return float(v) if v is not None and v == v else None  # NaN guard

        return {
            "symbol": symbol,
            "bid": _f(ticker.bid),
            "ask": _f(ticker.ask),
            "last": _f(ticker.last),
            "close": _f(ticker.close),
            "delayed": True,  # reqMarketDataType(4) always delayed-frozen
        }


async def get_historical(
    symbol: str,
    exchange: str = "SMART",
    currency: str = "USD",
    period: str = "5 D",
    bar: str = "1 day",
) -> list[dict]:
    async with _lock:
        await ensure_connected()
        contract = _stock(symbol, exchange, currency)
        [qualified] = await _ib.qualifyContractsAsync(contract)
        bars = await _ib.reqHistoricalDataAsync(
            qualified,
            endDateTime="",
            durationStr=period,
            barSizeSetting=bar,
            whatToShow="TRADES",
            useRTH=True,
        )
        return [
            {
                "date": str(b.date),
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
            }
            for b in bars
        ]


async def search_contracts(query: str) -> list[dict]:
    async with _lock:
        await ensure_connected()
        results = await _ib.reqMatchingSymbolsAsync(query)
        output = []
        for cd in results[:10]:
            c: Contract = cd.contract
            output.append({
                "conid": c.conId,
                "symbol": c.symbol,
                "exchange": c.primaryExchange or c.exchange,
                "name": cd.derivativeSecTypes[0] if cd.derivativeSecTypes else "",
                "currency": c.currency,
            })
        return output


# ── Orders ────────────────────────────────────────────────────────────────────

async def place_order(
    symbol: str,
    qty: float,
    side: str,
    order_type: str,
    limit_price: Optional[float],
    tif: str,
) -> dict:
    async with _lock:
        await ensure_connected()
        contract = _stock(symbol)
        [qualified] = await _ib.qualifyContractsAsync(contract)

        action = side.upper()
        if order_type == "lmt" and limit_price is not None:
            order = LimitOrder(action, qty, limit_price, tif=tif)
        else:
            order = MarketOrder(action, qty, tif=tif)

        trade = _ib.placeOrder(qualified, order)
        await asyncio.sleep(0.5)

        return {
            "order_id": trade.order.orderId,
            "status": trade.orderStatus.status or "submitted",
            "filled": trade.orderStatus.filled,
        }


async def get_open_orders() -> list[dict]:
    async with _lock:
        await ensure_connected()
        trades = _ib.openTrades()
        return [
            {
                "order_id": t.order.orderId,
                "symbol": t.contract.symbol,
                "side": t.order.action,
                "qty": t.order.totalQuantity,
                "filled": t.orderStatus.filled,
                "status": t.orderStatus.status,
            }
            for t in trades
        ]


async def cancel_order(order_id: int) -> dict:
    async with _lock:
        await ensure_connected()
        open_trades = _ib.openTrades()
        for trade in open_trades:
            if trade.order.orderId == order_id:
                _ib.cancelOrder(trade.order)
                return {"order_id": order_id, "cancelled": True}
        return {"order_id": order_id, "cancelled": False}
