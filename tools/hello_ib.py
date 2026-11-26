"""hello_ib.py — validate connection to IB Gateway (paper account).

Run on the gateway host:  uv run --with ib_async python tools/hello_ib.py
"""
from ib_async import IB

ib = IB()
ib.connect("127.0.0.1", 4002, clientId=1)
print("Connected.")

summary = {v.tag: v.value for v in ib.accountSummary()}
for tag in ("NetLiquidation", "TotalCashValue", "BuyingPower"):
    if tag in summary:
        print(f"  {tag}: {summary[tag]}")

print("\nPositions:")
positions = ib.positions()
if positions:
    for pos in positions:
        print(f"  {pos.contract.symbol:8s}  qty={pos.position}  avg_cost={pos.avgCost:.4f}")
else:
    print("  (no open positions)")

ib.disconnect()
print("Disconnected.")
