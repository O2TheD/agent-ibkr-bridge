# Lessons

## 1. Search before you build (the mistake)

I reused the right infrastructure (`gnzsnz/ib-gateway-docker` for the gateway,
`ib_async` for the protocol). Then I built the **agent-facing layer**, the part
that turns IBKR into tools an AI can call, from scratch on the raw API. I never
searched for it. Several projects doing exactly that already existed when I
started in April 2026.

### Prior art I should have found first

Checked on 2026-11-26 with `gh search repos` / `gh repo view`. The stars and
dates are as GitHub reported them that day. I have read their READMEs, not
audited their code.

| Project | What it is | Existed before Apr 2026? | What it would have saved |
|---|---|---|---|
| [code-rabi/interactive-brokers-mcp](https://github.com/code-rabi/interactive-brokers-mcp) | Node MCP server for IBKR. Bundles a pre-configured IB Gateway and Java runtime, has a headless login mode and a paper flag, plus Flex Queries. ★227, last push 2026-07. | Yes (created 2025-08) | Most of `gateway/` and all of `mcp/`, and probably the TrustedIPs rabbit hole. |
| [GaoChX/ibkr-mcp-server](https://github.com/GaoChX/ibkr-mcp-server) | Python FastMCP server on `ib_insync`: account, positions, orders, market data. ★8, last push 2025-12. | Yes (created 2025-06) | Nearly the same shape as `adapter/` + `mcp/` combined. |
| [xiao81/IBKR-MCP-Server](https://github.com/xiao81/IBKR-MCP-Server) | Python MCP server on `ib_async`: portfolio, account summary, stock and option prices. ★23, last push 2025-06. | Yes (created 2025-04) | The read side, written against the real `ib_async` API (the hallucinated method names would not have happened). |
| [seriallazer/ibkr-mcp-server](https://github.com/seriallazer/ibkr-mcp-server) | FastAPI app over the IBKR API for portfolio details. ★65, last push 2026-03. | Yes (created 2025-03) | A reference for the FastAPI-over-IBKR pattern. |

Things I built that these may not have (I haven't verified either way):
order guardrails enforced **outside** the agent, with a persistent halt only a
human can clear; the shared-namespace watchdog; the outside-in alarm. Those
would have been small additions on top of an existing server, not a reason to
start from zero.

**Next time:** spend 30 minutes on `gh search repos "<thing> mcp"` before
writing the first line. If something close exists, fork it and add only what
is missing.

## 2. The cheapest host was the most expensive decision

A free old laptop saved a few euros a month. In exchange the whole system had
a single point of failure I could not monitor well and could not fix remotely.
It is the thing that ended the project. If the vendor's software needs x86 and
a weekly human 2FA tap, budget for a small x86 host built for always-on use.

## 3. Healthchecks that only look inward will lie

Both containers reported healthy during a 19-hour outage, because each one
checked itself from inside the shared namespace. A useful healthcheck goes
through the same path the consumer uses.

## 4. Monitor the monitor

The alarm depended on a container that a migration removed. It then failed
~40,900 times in a row and said so once. Two cheap fixes would have caught it:
- Tell "the probe itself is broken" apart from "the target is down", and alert
  on the first case immediately.
- Remind on a slow cadence (for example daily) while an outage is still open.
  One alert that nobody reads is the same as no alert.

And make "what monitors depend on this?" part of every migration checklist.

## 5. Put units in guardrail tests

"Floor = 70" passed review because everyone read it as dollars. One test with
a non-USD account would have caught it on day one. Money limits need a
currency attached to them, and so do the tests for them.

The fix that's here now, added after the project ended, is deliberately simple:
a fixed rate you set yourself, and refuse to trade if it's missing. Failing
closed matters more than a perfect rate.

## 6. AI-scaffolded code against niche APIs needs a real-API test on day one

The scaffold looked right and called methods that don't exist. Nothing
catches that except running it against the real gateway. Do that first, before
building anything on top.

## 7. Scope the agent's tools

When the agent harness loaded its default toolset, a one-line status probe
carried ~25 unrelated tool schemas. Restricting each job to the tools it needs
made a bigger difference than switching harnesses.

## 8. Plumbing is not progress

Six months went into keeping a pipe alive. Almost nothing went into the
question the pipe existed to answer: does the agent's trading strategy work on
paper? Next time I'd test the strategy first, even by hand or on recorded
data, and build infrastructure only after it shows something worth automating.
