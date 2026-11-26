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

# KNOWN BUG, NEVER FIXED (found 2026-04-28): these limits are named and documented
# as USD, but check_order() compares them against equity/cash exactly as IBKR
# reports them, in the account's BASE currency, with no FX conversion. On a
# non-USD paper account the floor and buffer were therefore weaker than the
# agent's written rules claimed. See docs/JOURNEY.md and tests/test_guardrails.py.
# Fix before any live use: switch the account base currency to USD, or convert.
EQUITY_FLOOR_USD: float = 70.0
CASH_BUFFER_PCT: float = 0.10
CASH_BUFFER_CAP: float = 100.0
HALT_FILE: str = os.environ.get("HALT_FILE", "/data/halt.json")


# ── Helpers ───────────────────────────────────────────────────────────────────

def cash_buffer(equity_usd: float) -> float:
    """Minimum cash that must remain after any order."""
    return min(CASH_BUFFER_PCT * equity_usd, CASH_BUFFER_CAP)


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
) -> Optional[Violation]:
    """Return None if the order is allowed, or a Violation describing the breach."""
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
            f"(MIN(10% × ${post_equity:.2f}, ${CASH_BUFFER_CAP:.2f})).",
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
