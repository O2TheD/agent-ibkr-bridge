#!/bin/bash
# Recreate the adapter container if it is unhealthy or not running.
#
# Why recreate and not restart: the adapter uses `network_mode: service:ib-gateway`.
# When ib-gateway is *recreated* (new container ID), the adapter keeps a stale
# reference to the old namespace. `docker restart` cannot fix that (the autoheal
# container tried and failed with "joining network namespace of container: No such
# container"). Only `docker compose up -d --force-recreate` re-resolves it.
#
# Triggered every 30s by bridge-heal.timer.
set -euo pipefail

COMPOSE_DIR="${COMPOSE_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"

state=$(docker inspect ibkr-bridge --format '{{.State.Status}}/{{.State.Health.Status}}' 2>/dev/null || echo "missing/")

case "$state" in
  running/healthy|running/starting|running/)
    exit 0
    ;;
esac

logger -t bridge-heal "ibkr-bridge state=$state, recreating via compose"
cd "$COMPOSE_DIR"
docker compose up -d --no-deps --force-recreate ibkr-bridge
