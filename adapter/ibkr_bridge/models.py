"""Pydantic request/response models for the bridge API."""
from __future__ import annotations

from typing import Optional
from pydantic import BaseModel


# ── Responses ────────────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    ok: bool
    ib_connected: bool
    account: Optional[str]
    halted: bool
    halt_reason: Optional[str]


class PositionItem(BaseModel):
    symbol: str
    qty: float
    avg_cost: float
    market_price: float
    unrealized_pnl: float


class AccountResponse(BaseModel):
    equity: float
    cash: float
    buying_power: float
    currency: str
    positions: list[PositionItem]


class QuoteResponse(BaseModel):
    symbol: str
    bid: Optional[float]
    ask: Optional[float]
    last: Optional[float]
    close: Optional[float]
    delayed: bool


class BarItem(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float


class ContractItem(BaseModel):
    conid: int
    symbol: str
    exchange: str
    name: str
    currency: str


class OrderRequest(BaseModel):
    symbol: str
    qty: float
    side: str          # "buy" | "sell"
    type: str          # "mkt" | "lmt"
    limit_price: Optional[float] = None
    tif: str = "DAY"  # "DAY" | "GTC"


class OrderResponse(BaseModel):
    order_id: int
    status: str
    filled: float


class OpenOrderItem(BaseModel):
    order_id: int
    symbol: str
    side: str
    qty: float
    filled: float
    status: str


class CancelResponse(BaseModel):
    order_id: int
    cancelled: bool


class HaltState(BaseModel):
    halted: bool
    since: Optional[str]
    reason: Optional[str]


class HaltResetRequest(BaseModel):
    reason: str


class ErrorResponse(BaseModel):
    error: str
    rule: Optional[str] = None
    detail: Optional[str] = None
    since: Optional[str] = None
    reason: Optional[str] = None
