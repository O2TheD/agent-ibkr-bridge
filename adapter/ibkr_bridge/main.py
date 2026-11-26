"""agent-ibkr-bridge FastAPI application.

Broker-adapter service. No strategy lives here: the agent decides, this executes
(unless a guardrail says no).
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from . import broker
from .guardrails import (
    check_order,
    is_halted,
    reset_halt,
)
from .models import (
    AccountResponse,
    BarItem,
    CancelResponse,
    ContractItem,
    ErrorResponse,
    HaltResetRequest,
    HaltState,
    HealthResponse,
    OpenOrderItem,
    OrderRequest,
    OrderResponse,
    PositionItem,
    QuoteResponse,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("ibkr-bridge starting up")
    try:
        await broker.connect()
        log.info("IB Gateway connected at startup")
    except Exception as exc:
        log.warning("Startup IB connect failed (will retry on request): %s", exc)
    yield
    await broker.disconnect()
    log.info("ibkr-bridge shut down")


app = FastAPI(title="agent-ibkr-bridge", version="0.1.0", lifespan=lifespan)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _halt_503() -> JSONResponse:
    halted, since, reason = is_halted()
    return JSONResponse(
        status_code=503,
        content={"error": "halted", "since": since, "reason": reason},
    )


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse)
async def health():
    halted, _, halt_reason = is_halted()
    connected = broker.is_connected()
    acct = broker.account_id()
    return HealthResponse(
        ok=True,
        ib_connected=connected,
        account=acct,
        halted=halted,
        halt_reason=halt_reason,
    )


@app.get("/account", response_model=AccountResponse)
async def account():
    halted, since, reason = is_halted()
    if halted:
        return _halt_503()
    try:
        data = await broker.get_account()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return AccountResponse(
        equity=data["equity"],
        cash=data["cash"],
        buying_power=data["buying_power"],
        currency=data["currency"],
        positions=[PositionItem(**p) for p in data["positions"]],
    )


@app.get("/quote/{symbol}", response_model=QuoteResponse)
async def quote(
    symbol: str,
    exchange: str = Query("SMART"),
    currency: str = Query("USD"),
):
    try:
        data = await broker.get_quote(symbol, exchange, currency)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return QuoteResponse(**data)


@app.get("/historical/{symbol}", response_model=list[BarItem])
async def historical(
    symbol: str,
    exchange: str = Query("SMART"),
    currency: str = Query("USD"),
    period: str = Query("5 D"),
    bar: str = Query("1 day"),
):
    try:
        bars = await broker.get_historical(symbol, exchange, currency, period, bar)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return [BarItem(**b) for b in bars]


@app.get("/search", response_model=list[ContractItem])
async def search(q: str = Query(...)):
    try:
        results = await broker.search_contracts(q)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return [ContractItem(**r) for r in results]


@app.post("/order", response_model=OrderResponse)
async def post_order(req: OrderRequest):
    # Halt check first
    halted, since, reason = is_halted()
    if halted:
        return _halt_503()

    # Need current account state for the guardrail check
    try:
        acct_data = await broker.get_account()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Cannot read account: {exc}")

    equity = acct_data["equity"]
    cash = acct_data["cash"]

    # Price to use for guardrail math
    price = req.limit_price
    if price is None:
        # Fetch live quote for MKT orders
        try:
            q = await broker.get_quote(req.symbol)
            price = q["ask"] if req.side == "buy" else q["bid"]
            if price is None:
                price = q["last"] or q["close"] or 0.0
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Cannot fetch quote: {exc}")

    violation = check_order(req.side, req.qty, price, equity, cash, acct_data["currency"])
    if violation:
        # Re-check halt (floor check inside check_order may have set it)
        halted2, since2, _ = is_halted()
        if halted2:
            return JSONResponse(
                status_code=503,
                content={"error": "halted", "since": since2, "reason": violation.detail},
            )
        return JSONResponse(
            status_code=403,
            content={
                "error": "guardrail",
                "rule": violation.rule,
                "detail": violation.detail,
            },
        )

    try:
        result = await broker.place_order(
            req.symbol, req.qty, req.side, req.type, req.limit_price, req.tif
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return OrderResponse(**result)


@app.get("/orders", response_model=list[OpenOrderItem])
async def list_orders():
    halted, _, _ = is_halted()
    if halted:
        return _halt_503()
    try:
        orders = await broker.get_open_orders()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return [OpenOrderItem(**o) for o in orders]


@app.delete("/orders/{order_id}", response_model=CancelResponse)
async def cancel_order(order_id: int):
    try:
        result = await broker.cancel_order(order_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return CancelResponse(**result)


@app.get("/halt", response_model=HaltState)
async def get_halt():
    halted, since, reason = is_halted()
    return HaltState(halted=halted, since=since, reason=reason)


@app.post("/halt/reset", response_model=HaltState)
async def post_halt_reset(req: HaltResetRequest):
    reset_halt(req.reason)
    return HaltState(halted=False, since=None, reason=None)
