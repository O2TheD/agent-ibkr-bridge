import os

from dotenv import load_dotenv
from alpaca.trading.client import TradingClient

load_dotenv()


def get_trading_client() -> TradingClient:
    api_key = os.getenv("ALPACA_API_KEY", "")
    api_secret = os.getenv("ALPACA_API_SECRET", "")
    paper_env = os.getenv("ALPACA_PAPER", "true")

    if not api_key:
        raise RuntimeError(
            "Missing ALPACA_API_KEY — copy .env.example to .env and fill in your paper keys"
        )
    if not api_secret:
        raise RuntimeError(
            "Missing ALPACA_API_SECRET — copy .env.example to .env and fill in your paper keys"
        )

    paper = paper_env.lower() == "true"
    return TradingClient(api_key=api_key, secret_key=api_secret, paper=paper)
