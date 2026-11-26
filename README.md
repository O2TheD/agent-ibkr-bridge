# agent-ibkr-bridge

Letting a personal AI agent read market data and place paper trades on
Interactive Brokers (IBKR).

Work in progress. Stage 3: `adapter/` is a FastAPI service that wraps
`ib_async` with one HTTP route per action, and puts hard guardrails in front of
`POST /order`. The agent decides what to trade. The adapter decides whether
that is allowed.
