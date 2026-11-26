from alpaca_client.client import get_trading_client


def main() -> None:
    client = get_trading_client()

    account = client.get_account()
    print("=== Account ===")
    print(f"  Number:              {account.account_number}")
    print(f"  Status:              {account.status}")
    print(f"  Cash:                {account.cash}")
    print(f"  Buying power:        {account.buying_power}")
    print(f"  Portfolio value:     {account.portfolio_value}")
    print(f"  Pattern day trader:  {account.pattern_day_trader}")

    print("\n=== Positions ===")
    positions = client.get_all_positions()
    if positions:
        for pos in positions:
            print(f"  {pos.symbol:8s}  qty={pos.qty}  market_value={pos.market_value}")
    else:
        print("  (no open positions)")


if __name__ == "__main__":
    main()
