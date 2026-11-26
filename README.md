# agent-ibkr-bridge

Letting a personal AI agent read market data and place paper trades on
Interactive Brokers (IBKR).

Work in progress. Stage 2: IB Gateway in Docker on a home x86 box, reachable
over Tailscale. `tools/hello_ib.py` checks that the API socket answers.
The first broker attempt (Alpaca) is kept in `archive/alpaca/`.
