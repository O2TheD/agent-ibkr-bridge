"""Order guardrails: the hard limits the agent cannot talk its way past.

All limits live here. Do NOT scatter magic numbers across the codebase.
The agent decides what to trade; this module decides whether it is allowed.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

# All limits are USD. Account balances arrive in the account's BASE currency and
# are converted to USD before any comparison (see to_usd). Until 2026-11-26 they
# were compared raw, which made the rails weaker than written on a non-USD
# account; that bug ran in production from April to October. See docs/JOURNEY.md.
EQUITY_FLOOR_USD: float = 70.0
CASH_BUFFER_PCT: float = 0.10
CASH_BUFFER_CAP_USD: float = 100.0
HALT_FILE: str = os.environ.get("HALT_FILE", "/data/halt.json")


class FxRateMissing(ValueError):
    """No configured rate for a non-USD base currency. Orders are refused."""


def fx_rates() -> dict[str, float]:
    """USD per 1 unit of each currency, from FX_RATES_TO_USD="EUR:1.08,GBP:1.27".

    ponytail: hard, operator-set rates. They drift with the market; the operator
    refreshes them. Pull a live rate from IBKR if the account is ever large enough
    for a few percent of drift to matter.
    """
    rates: dict[str, float] = {"USD": 1.0}
    for pair in filter(None, os.environ.get("FX_RATES_TO_USD", "").split(",")):
        code, _, rate = pair.partition(":")
        value = float(rate)  # malformed config fails loudly, never silently
        if value <= 0:
            raise ValueError(f"FX rate for {code} must be positive, got {value}")
        rates[code.strip().upper()] = value
    return rates


def to_usd(amount: float, currency: str) -> float:
    """Convert a base-currency amount to USD. Fails closed: unknown currency raises."""
    rate = fx_rates().get((currency or "").upper())
    if rate is None:
        raise FxRateMissing(
            f"No FX rate for base currency {currency!r}; set FX_RATES_TO_USD. "
            "Refusing to compare a USD limit against an unconverted balance."
        )
    return amount * rate


# ── Helpers ───────────────────────────────────────────────────────────────────

def cash_buffer(equity_usd: float) -> float:
    """Minimum cash that must remain after any order."""
    return min(CASH_BUFFER_PCT * equity_usd, CASH_BUFFER_CAP_USD)


def compute_post_trade(
    side: str,
    qty: float,
    price: float,
    current_equity: float,
    current_cash: float,
) -> tuple[float, float]:
    """Estimate post-trade equity and cash (ignores commissions/slippage)."""
    cost = qty * price
    if side == "buy":
        return current_equity, current_cash - cost
    else:
        return current_equity, current_cash + cost


class Violation:
    def __init__(self, rule: str, detail: str) -> None:
        self.rule = rule
        self.detail = detail


def check_order(
    side: str,
    qty: float,
    price: float,
    equity: float,
    cash: float,
    currency: str = "USD",
) -> Optional[Violation]:
    """Return None if the order is allowed, or a Violation describing the breach.

    equity and cash are in the account's base `currency`; price is in USD (the
    adapter only trades USD-quoted stocks). Everything is compared in USD.
    """
    try:
        equity, cash = to_usd(equity, currency), to_usd(cash, currency)
    except FxRateMissing as exc:
        return Violation("fx", str(exc))
    post_equity, post_cash = compute_post_trade(side, qty, price, equity, cash)

    # Rule 1: equity floor
    if post_equity < EQUITY_FLOOR_USD:
        set_halt(f"Order would drop equity to {post_equity:.2f} (floor {EQUITY_FLOOR_USD})")
        return Violation(
            "floor",
            f"Post-trade equity ${post_equity:.2f} < floor ${EQUITY_FLOOR_USD:.2f}. "
            "Hard halt triggered.",
        )

    # Cash buffer (soft reject, no halt)
    buf = cash_buffer(post_equity)
    if post_cash < buf:
        return Violation(
            "buffer",
            f"Post-trade cash ${post_cash:.2f} < required buffer ${buf:.2f} "
            f"(MIN(10% × ${post_equity:.2f}, ${CASH_BUFFER_CAP_USD:.2f})).",
        )

    return None


# ── Halt persistence ──────────────────────────────────────────────────────────

def is_halted() -> tuple[bool, Optional[str], Optional[str]]:
    """Return (halted, since_iso, reason). Reads from HALT_FILE."""
    if not os.path.exists(HALT_FILE):
        return False, None, None
    try:
        with open(HALT_FILE) as f:
            data = json.load(f)
        return True, data.get("since"), data.get("reason")
    except Exception as exc:
        log.error("Failed to read halt file: %s", exc)
        return True, None, "unknown (read error)"


def set_halt(reason: str) -> None:
    """Write halt.json, persisting across restarts."""
    os.makedirs(os.path.dirname(HALT_FILE), exist_ok=True)
    since = datetime.now(timezone.utc).isoformat()
    payload = {"since": since, "reason": reason}
    try:
        with open(HALT_FILE, "w") as f:
            json.dump(payload, f)
        log.critical("HALT SET: %s", reason)
    except Exception as exc:
        log.error("Failed to write halt file: %s", exc)


def reset_halt(reason: str) -> None:
    """Remove the halt file. Manual recovery by the human operator only:
    the MCP wrapper deliberately does not expose this to the agent."""
    try:
        os.remove(HALT_FILE)
        log.warning("HALT RESET by operator. Reason: %s", reason)
    except FileNotFoundError:
        pass
    except Exception as exc:
        log.error("Failed to remove halt file: %s", exc)
