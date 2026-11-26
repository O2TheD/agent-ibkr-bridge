# ibkr-bridge MCP wrapper

A stdio MCP server that turns each adapter route into an MCP tool, so an agent
harness (here, Hermes Agent) can call the bridge as tools.

## Tools

`health`, `account`, `quote`, `historical`, `search`, `place_order`,
`list_orders`, `cancel_order`, `halt_status`.

**Not exposed on purpose:** halt reset. Once the equity floor trips, only a
human can clear the halt, through the adapter's HTTP API.

## Error semantics

Non-2xx responses come back as structured payloads with `_status` set, not as
exceptions. The agent can then tell a guardrail refusal (403) or a halt (503)
apart from a transport failure without reading tracebacks.

## Hermes Agent config

```bash
cd mcp && uv venv && uv sync
```

```yaml
# Hermes config.yaml
mcp_servers:
  ibkr-bridge:
    command: /path/to/mcp/.venv/bin/python   # the venv's python directly
    args: ["/path/to/mcp/server.py"]
    env:
      BRIDGE_URL: "http://100.x.y.z:8080"
      BRIDGE_TIMEOUT: "15"
```

Scope it. Give the trading jobs only this toolset (Hermes `enabled_toolsets`).
With the harness's default toolset loaded, a one-line "check health and account"
probe carried ~25 unrelated tool schemas, and it cost more input tokens than
the old harness. Scoped to this toolset alone, the same probe's total
context per turn was about 15× smaller than the old harness. That one setting
mattered more than anything else measured during the migration.
