# Journey: April to October 2026

All dates are real. The setup: a personal AI agent on a 2 vCPU / 4 GB ARM VPS
(Hetzner), chatting with me over Telegram, running first on OpenClaw and from
June on Hermes Agent. The goal was to give it a broker.

## April 23: pick a broker, pick a host

- IBKR has no REST keys. You run **IB Gateway**, a Java app, and talk to its
  socket. That looked heavy, so the first scaffold used **Alpaca** (REST, keys,
  SDK). It is in `archive/alpaca/`.
- An hour later Alpaca was out. A paper account only matters if the same
  broker can later go live, and Alpaca's live trading did not fit a non-US
  resident who wanted broader asset classes over time. IBKR did.
- **Where to run IB Gateway:** not on the agent's VPS. There is no official ARM
  build, and the VPS was already RAM-saturated, with swap in active use. A
  second VPS would cost money every month. An **old x86 laptop at home** was
  free. I took the free option and knowingly accepted lower availability.
  This decision came back at the end.
- Transport: **Tailscale** only. Gateway image: `gnzsnz/ib-gateway-docker`
  (bundles IBC for auto-login). Library: `ib_async`.

## April 24–25: adapter, deployment, first green

- An AI coding agent scaffolded the FastAPI adapter and its guardrails: an
  equity floor that writes a persistent halt file, and a cash buffer.
- First deploy: the gateway logged in, but every API call timed out. IB Gateway
  only accepts API clients from trusted IPs. The image's `TRUSTED_IPS`
  variable turned out to be a no-op, and patching the IBC template still gave
  silent drops. **Fix:** run the adapter in the gateway's network namespace and
  connect via 127.0.0.1, which is trusted by default.
- Then the adapter's own bugs. The scaffolded code called `ib_async`
  methods that **do not exist** (`reqMktDataAsync`, `reqMarketDataTypeAsync`,
  `primaryExch`), and the account-summary request came back empty. Each was
  fixed against the real API.
- End of day: all five self-tests green (health, account, quote, historical,
  search) against a ~$100 IBKR paper account. Tag `v0.1-endpoints-green`.

## April 28: the guardrails were in the wrong currency

The rules said "$70 floor". The code compared 70 to equity as IBKR
reports it, in the account's **base currency**, which was not USD. The real
floor was therefore far lower than written, so the rails were looser than
they read. I noted it and deferred the fix to "before going live". It was
**never fixed while the system ran.**

*Fixed for publication on 2026-11-26, after the project ended:* balances are now
converted to USD at a fixed, operator-set rate before any limit is checked, and a
non-USD account with no configured rate gets every order refused. This version
**never ran against IBKR**; it is covered by `adapter/tests/test_guardrails.py`
only.

## May 1: 2FA

IBKR sessions expire about weekly, and re-login needs a tap in the IBKR Mobile
app. Changes: IBC waits for the push and re-logs in if it times out, a weekly
Monday-morning cold restart makes the timing predictable, and both containers
got healthchecks (the first versions were broken: no curl in either image).
Lesson: `docker restart` does not force a new 2FA, because IBKR keeps the
session server-side, so the timer only makes the timing more likely.

## May 5–7: a 19-hour outage, a watchdog, an alarm

- The gateway container was recreated, and the adapter kept a reference to
  the old network namespace. From outside, the port refused connections. Both
  containers said **healthy**, because the adapter's healthcheck only looked
  inside the namespace. The agent was cut off from its broker for ~19 hours
  before anyone noticed.
- `autoheal` could not fix it (a plain restart can't rejoin a namespace that is
  gone). What works is a 30-second systemd watchdog that runs
  `docker compose up -d --force-recreate`. I validated it by breaking things
  on purpose: it recovered in ~90 s.
- Then an **outside-in alarm** on the VPS: probe `/health` every 5 minutes over
  Tailscale and send a Telegram message after 2 consecutive failures. Tested
  with a bogus target: silent, ALERT, RESOLVED, silent. Tag `v0.2-hardened`.

## Late May – June 2: new harness, same bridge

The agent moved from OpenClaw to Hermes Agent. The adapter got a thin MCP
wrapper. The pre-cutover smoke test passed: health and account calls, grounded
numbers, and a "what was SPY's prior close" question answered from the tool
rather than guessed. Measuring tokens showed that scoping the agent's toolset
mattered more than the harness itself (see `mcp/README.md`). Tag `v0.3-mcp`.

At that point the paper account held a single share of one stock. That was
about the extent of the trading.

## June 2 – October 22: the alarm was dead and nobody knew

The alarm ran its probe *inside a container of the old harness*, the only
thing on the VPS with a tailnet address. The migration removed that
container. From June 2 every probe failed. The alarm sent **one** alert,
by design, and then stayed silent while ~40,900 consecutive probes failed
over 4½ months. I found it only on October 22, while triaging something
else. The fix took one line: point at the new container. The lesson is
bigger than that. See LESSONS.

## October: the end

- From around October 10 the agent's broker health checks timed out
  intermittently. Without a working alarm this was easy to miss.
- October 21: the laptop dropped off the network. October 26: it turned out to
  have burnt out. I chose not to replace the hardware, and the trading
  experiment was **declared a failure**. The agent was repurposed for an
  unrelated project. The bridge was archived on November 4.
- Late in the run the agent flagged a double-digit percentage drop in its
  USD-denominated equity view. Because of the currency bug (USD labels on
  base-currency numbers, plus FX moves), I can't say how much of that was
  real. It was never resolved.

## Results, honestly

| Question | Answer |
|---|---|
| Did the plumbing work? | Yes, when the laptop was up. Agent → MCP → adapter → IB Gateway → IBKR paper, end to end. |
| Did the guardrails work? | The halt and buffer logic did what the code said. While it ran, the code compared USD limits to non-USD balances. Fixed afterwards, tested offline only. |
| Was a trading strategy validated? | **No.** One small paper position, no measured strategy performance. |
| Uptime? | Not measured over the whole period. At least one ~19 h outage, and an unmonitored stretch from June to October. |
| Money lost? | None. Paper only. |
