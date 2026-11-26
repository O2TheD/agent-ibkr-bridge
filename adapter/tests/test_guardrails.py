"""Guardrail checks. Run: cd adapter && uv run python tests/test_guardrails.py

No framework on purpose: plain asserts, one file, exits non-zero on failure.
"""
import os
import sys
import tempfile

os.environ["HALT_FILE"] = os.path.join(tempfile.mkdtemp(), "halt.json")
os.environ["FX_RATES_TO_USD"] = "XYZ:0.275"  # illustrative non-USD base currency
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ibkr_bridge import guardrails as g  # noqa: E402

# A small buy on a healthy USD account passes.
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

# The April bug, now fixed: 218 units of a non-USD base currency at 0.275 USD
# is ~$60, under the $70 floor. The old code compared 218 > 70 and let it trade.
v = g.check_order("buy", 1, 1.0, equity=218.0, cash=218.0, currency="XYZ")
assert v and v.rule == "floor" and g.is_halted()[0], "balances must be converted to USD"
g.reset_halt("test")

# Same currency, healthy balance: 400 x 0.275 = $110 -> allowed.
assert g.check_order("buy", 1, 1.0, equity=400.0, cash=400.0, currency="XYZ") is None

# Fails closed: a base currency with no configured rate refuses every order.
v = g.check_order("buy", 1, 1.0, equity=1e6, cash=1e6, currency="ABC")
assert v and v.rule == "fx" and not g.is_halted()[0]

print("guardrails: all checks passed")
