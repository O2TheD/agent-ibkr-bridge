#!/usr/bin/env bash
# Install the outside-in alarm on the VPS for the current user (no sudo needed).
#   1. Create $ALARM_DIR/env (see alarm/env.example), chmod 600.
#   2. bash alarm/install.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ALARM_DIR="${ALARM_DIR:-$HOME/.ibkr-bridge-alarm}"
ENV_FILE="${ALARM_DIR}/env"
CRON_LINE="*/5 * * * * ${ALARM_DIR}/probe.sh >> ${ALARM_DIR}/probe.log 2>&1"

if [[ ! -f "$ENV_FILE" ]]; then
    printf 'ERROR: %s not found. Copy alarm/env.example there and fill it in.\n' "$ENV_FILE" >&2
    exit 1
fi
chmod 0600 "$ENV_FILE"

cp "$HERE/probe.sh" "${ALARM_DIR}/probe.sh"
chmod +x "${ALARM_DIR}/probe.sh"
printf 'Installed %s\n' "${ALARM_DIR}/probe.sh"

# Add the crontab entry idempotently.
EXISTING_CRONTAB="$(crontab -l 2>/dev/null || true)"
if printf '%s\n' "$EXISTING_CRONTAB" | grep -qF "$CRON_LINE"; then
    printf 'Crontab entry already present, skipping.\n'
else
    printf '%s\n%s\n' "$EXISTING_CRONTAB" "$CRON_LINE" | crontab -
    printf 'Crontab entry added.\n'
fi
crontab -l
