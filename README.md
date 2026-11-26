# agent-ibkr-bridge

A small bridge that let my personal AI agent read market data and place
**paper** trades on Interactive Brokers (IBKR), with guardrails the agent
cannot switch off. It also tells the story of how that went.

> **Status: archived.** The trading experiment was declared a failure in
> October 2026. The code ran in production (paper only) from April to
> October 2026. It is published as a case study, not as a product. Read
> [docs/JOURNEY.md](docs/JOURNEY.md) before reusing anything.

## In one minute

**What I wanted.** An AI agent that runs on a small ARM VPS and talks to me over
Telegram (first on OpenClaw, later on Hermes Agent). I wanted it to manage a tiny
paper account on IBKR on its own, with hard limits it could not argue its way
past, and a path to real money later if it earned one.

**What happened.** The plumbing worked. The agent could check health, read the
account, pull quotes and history, search contracts and place orders, all
through an HTTP adapter with an equity floor, a cash buffer and a persistent
halt. Keeping it alive took most of the effort: an IBKR 2FA cycle, a 19-hour
outage caused by Docker networking, a monitor that silently died for 4½ months,
and finally the old laptop that hosted the gateway burning out. No trading
strategy was ever validated.

**What I learned.** It's in [docs/LESSONS.md](docs/LESSONS.md). Briefly: monitor
the monitor, healthchecks that only look inward will lie to you, units belong
in guardrail tests, and AI-scaffolded code against a niche API needs testing
against the real thing on day one.

**The mistake.** I built the agent-facing layer from scratch on the raw API. I
never checked whether someone had already built it, and several open-source
IBKR MCP servers existed before I started. The list is in
[docs/LESSONS.md#prior-art](docs/LESSONS.md#prior-art-i-should-have-found-first).

## Architecture

```
 ┌───────────── ARM VPS (cloud) ──────────────┐            ┌──────── old x86 laptop (home) ────────┐
 │                                            │            │  Docker, one shared network namespace  │
 │  AI agent (Hermes Agent)                   │            │  ┌──────────────────────────────────┐  │
 │    └─ MCP tools ── mcp/server.py ──────────┼─ Tailscale ┼─▶│ ibkr-bridge  :8080  (adapter/)   │  │
 │                                            │   (only)   │  │   guardrails · halt file         │  │
 │  cron: alarm/probe.sh every 5 min ─────────┼────────────┼─▶│   └─ 127.0.0.1:4002              │  │
 │    └─ Telegram [ALERT]/[RESOLVED]          │            │  │ ib-gateway (gnzsnz image + IBC)  │──┼──▶ IBKR (paper)
 └────────────────────────────────────────────┘            │  └──────────────────────────────────┘  │
                                                           │  systemd: bridge-heal (30s watchdog),  │
                                                           │           weekly gateway cold restart  │
                                                           └────────────────────────────────────────┘
```

No port is exposed to the internet. The agent never holds broker credentials.
Guardrails live in the adapter, so they apply whether a call comes through MCP
or straight over HTTP.

## Repo map

| Path | What |
|---|---|
| `adapter/` | FastAPI service over `ib_async`. `guardrails.py` holds the hard limits. `tests/test_guardrails.py` is a plain-assert check, including the currency fix. |
| `gateway/` | `docker-compose.yml` (IB Gateway + adapter), plus systemd units for the watchdog and the weekly cold restart. |
| `alarm/` | Outside-in Telegram alarm, run from cron on the agent's VPS. |
| `mcp/` | Stdio MCP wrapper so an agent harness can call the adapter as tools. |
| `tools/hello_ib.py` | Smallest possible "is the gateway answering" check. |
| `archive/alpaca/` | The first broker attempt, retired the same evening. |
| `docs/` | `JOURNEY.md` (dated timeline), `LESSONS.md` (what I'd do differently, prior art). |

The git history follows the same story: one commit per stage, with the real
dates in each message. Tags mark the milestones:
`v0.1-endpoints-green`, `v0.2-hardened`, `v0.3-mcp`, `archived`.

## Running it (paper only)

Requirements: an IBKR paper login, Docker on an x86_64 host, and Tailscale on
both machines.

```bash
cp .env.example gateway/.env           # paper credentials + this host's Tailscale IP
cd gateway && docker compose up -d --build
curl http://<tailscale-ip>:8080/health # {"ok":true,"ib_connected":true,...}

cd ../adapter && uv run python tests/test_guardrails.py
```

Watchdog: copy `gateway/systemd/*` into `/etc/systemd/system/`, fix the path in
`bridge-heal.service`, then `systemctl enable --now bridge-heal.timer
ib-gateway-cold-restart.timer`.
Alarm (on the VPS): see `alarm/env.example`, then `bash alarm/install.sh`.
MCP: see `mcp/README.md`.

**Non-USD account?** Set `FX_RATES_TO_USD` in `gateway/.env` (for example
`EUR:1.08`). The guardrails convert balances at that fixed rate and refuse
every order if it's missing. This conversion was added after the project ended
and has only been tested offline.

**Before any real money:** don't host the gateway on a single old laptop, and
replace the fixed FX rate with a live one. Both are explained in the docs.

## How this repo was made

I directed the work, and AI coding agents (Claude) wrote most of the code and
these docs. The code was first written for a private setup. For publication it
was made generic: hosts, IDs, paths and names were replaced with config or
placeholders, and the history was rebuilt as one commit per stage. Each commit
message gives the real dates, and where the published code differs from what
ran, the commit says so.

## License

MIT. Not financial advice. This software can place orders; use paper accounts.
