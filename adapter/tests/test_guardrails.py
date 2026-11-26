"""Guardrail checks. Run: cd adapter && uv run python tests/test_guardrails.py

No framework on purpose: plain asserts, one file, exits non-zero on failure.
"""
import os
import sys
import tempfile

os.environ["HALT_FILE"] = os.path.join(tempfile.mkdtemp(), "halt.json")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ibkr_bridge import guardrails as g  # noqa: E402

# A small buy on a healthy account passes.
assert g.check_order("buy", 1, 10.0, equity=100.0, cash=100.0) is None
assert not g.is_halted()[0]

# Cash buffer: leaves 5 < MIN(10% x 100, 100) = 10 -> soft reject, no halt.
v = g.check_order("buy", 1, 95.0, equity=100.0, cash=100.0)
assert v and v.rule == "buffer" and not g.is_halted()[0]

# Equity floor: equity already under the floor -> reject AND persistent halt.
v = g.check_order("sell", 1, 1.0, equity=60.0, cash=60.0)
assert v and v.rule == "floor" and g.is_halted()[0]
g.reset_halt("test")
assert not g.is_halted()[0]

# The known bug, pinned down. Numbers are illustrative (about 3.6 base units
# per USD): an account whose equity has already fallen to ~$60, i.e. ~218 units
# of its non-USD base currency, is under the intended "$70" floor, yet the
# code compares 218 > 70 and lets it keep trading.
assert g.check_order("buy", 1, 1.0, equity=218.0, cash=218.0) is None, \
    "floor compares raw base-currency numbers to a USD constant (documented bug)"

print("guardrails: all checks passed (including the documented currency bug)")
