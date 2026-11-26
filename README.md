# agent-ibkr-bridge

Letting a personal AI agent read market data and place paper trades on
Interactive Brokers (IBKR).

Work in progress. Stage 4: deployed. `gateway/docker-compose.yml` runs IB Gateway
and the adapter side by side on a home x86 box. They share one network
namespace, and the adapter's HTTP port is reachable only over Tailscale.

```bash
cp .env.example gateway/.env   # fill in paper credentials + this host's Tailscale IP
cd gateway && docker compose up -d --build
curl http://<tailscale-ip>:8080/health
```
