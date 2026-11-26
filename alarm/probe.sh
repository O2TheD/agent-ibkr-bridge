#!/usr/bin/env bash
# Outside-in liveness alarm for the bridge. Runs from cron on the agent's VPS,
# i.e. from the consumer's side, not on the gateway host.
#
# Every tick: GET $TARGET_URL (the adapter's /health). If ib_connected is not
# true on two consecutive ticks, send one Telegram [ALERT]; when it recovers,
# send one [RESOLVED]. The two-tick threshold is deliberately longer than the
# host watchdog's ~90s self-heal, so self-heals never page.
#
# Config: $ALARM_DIR/env (mode 0600) must define
#   TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TARGET_URL
# and optionally
#   VIA_CONTAINER  - probe from inside this container (useful when only a
#                    container on the VPS is on the tailnet, not the host).
PATH=/usr/bin:/bin
set -euo pipefail

ALARM_DIR="${ALARM_DIR:-$HOME/.ibkr-bridge-alarm}"
ENV_FILE="${ALARM_DIR}/env"
STATE_FILE="${ALARM_DIR}/state"
# Log rotation (probe.log) is the operator's responsibility (logrotate or manual);
# the script cannot safely truncate its own currently-open stdout stream.

NOW_TS="$(date -u +%s)"
NOW_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# --- Load env ---
if [[ ! -f "$ENV_FILE" ]]; then
    printf '%s FATAL env file missing: %s\n' "$NOW_ISO" "$ENV_FILE" >&2
    exit 1
fi
# shellcheck source=/dev/null
. "$ENV_FILE"

for var in TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID TARGET_URL; do
    if [[ -z "${!var:-}" ]]; then
        printf '%s FATAL %s unset in %s\n' "$NOW_ISO" "$var" "$ENV_FILE" >&2
        exit 1
    fi
done
VIA_CONTAINER="${VIA_CONTAINER:-}"

# --- Load state ---
consecutive_failures=0
alert_sent=false
first_fail_ts=
last_status=

if [[ -f "$STATE_FILE" ]]; then
    # shellcheck source=/dev/null
    . "$STATE_FILE"
fi

# --- Probe ---
BODY=""
PROBE_EXIT=0
if [[ -n "$VIA_CONTAINER" ]]; then
    BODY="$(docker exec "$VIA_CONTAINER" curl -sS --max-time 10 "$TARGET_URL" 2>&1)" || PROBE_EXIT=$?
else
    BODY="$(curl -sS --max-time 10 "$TARGET_URL" 2>&1)" || PROBE_EXIT=$?
fi

# --- Determine status ---
STATUS="FAIL"
REASON=""
if [[ $PROBE_EXIT -eq 0 ]] && printf '%s' "$BODY" | grep -q '"ib_connected":true'; then
    STATUS="OK"
else
    if [[ $PROBE_EXIT -ne 0 ]]; then
        REASON="curl_failed: ${BODY:0:200}"
    else
        REASON="ib_disconnected: ${BODY:0:200}"
    fi
fi

# --- Telegram send helper ---
# If the Telegram send fails, we do NOT flip alert_sent=true so the next tick retries.
send_telegram() {
    local msg="$1"
    local tg_body
    local tg_exit=0
    tg_body="$(curl -sS --max-time 10 -X POST \
        "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
        --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
        --data-urlencode "text=${msg}" 2>&1)" || tg_exit=$?
    if [[ $tg_exit -ne 0 ]]; then
        printf '%s ERROR Telegram send failed (curl exit %d)\n' "$NOW_ISO" "$tg_exit" >&2
        return 1
    fi
    if ! printf '%s' "$tg_body" | grep -q '"ok":true'; then
        printf '%s ERROR Telegram send failed (response: %s)\n' "$NOW_ISO" "${tg_body:0:200}" >&2
        return 1
    fi
    printf '%s INFO Telegram send ok\n' "$NOW_ISO"
    return 0
}

# --- Duration formatter ---
format_duration() {
    local ts="$1"
    if [[ -z "$ts" ]]; then
        printf 'unknown'
        return
    fi
    local secs=$(( NOW_TS - ts ))
    local hours=$(( secs / 3600 ))
    local mins=$(( (secs % 3600) / 60 ))
    local rem=$(( secs % 60 ))
    if [[ $hours -gt 0 ]]; then
        printf '%dh %dm' "$hours" "$mins"
    else
        printf '%dm %ds' "$mins" "$rem"
    fi
}

# --- State machine ---
NEW_ALERT_SENT="$alert_sent"
NEW_CONSECUTIVE="$consecutive_failures"
NEW_FIRST_FAIL_TS="$first_fail_ts"
NEW_LAST_STATUS="$last_status"

if [[ "$STATUS" == "OK" ]]; then
    if [[ "$alert_sent" == "true" ]]; then
        DURATION="$(format_duration "$first_fail_ts")"
        MSG="[RESOLVED] ibkr-bridge recovered
ib_connected=true
$(date -u +%Y-%m-%d\ %H:%M) UTC
Outage tracked: ${DURATION}"
        if send_telegram "$MSG"; then
            NEW_ALERT_SENT=false
            NEW_CONSECUTIVE=0
            NEW_FIRST_FAIL_TS=
            NEW_LAST_STATUS=ok
        fi
        # If send failed, state unchanged — next tick retries resolution message.
    else
        NEW_CONSECUTIVE=0
        NEW_LAST_STATUS=ok
    fi
else
    # STATUS == FAIL
    if [[ "$alert_sent" == "false" ]] && [[ "$consecutive_failures" -ge 1 ]]; then
        NOW_HUMAN="$(date -u +%Y-%m-%d\ %H:%M) UTC"
        MSG="[ALERT] ibkr-bridge down
ib_connected=false
2 consecutive failures (5 min apart)
${NOW_HUMAN}
Reason: ${REASON}"
        if send_telegram "$MSG"; then
            NEW_ALERT_SENT=true
            NEW_CONSECUTIVE=$(( consecutive_failures + 1 ))
            NEW_LAST_STATUS=fail
        else
            # Telegram failed: do NOT set alert_sent=true so next tick retries.
            NEW_CONSECUTIVE=$(( consecutive_failures + 1 ))
            NEW_LAST_STATUS=fail
        fi
    elif [[ "$alert_sent" == "true" ]]; then
        NEW_CONSECUTIVE=$(( consecutive_failures + 1 ))
        NEW_LAST_STATUS=fail
    else
        # consecutive_failures == 0, first failure
        NEW_CONSECUTIVE=1
        NEW_FIRST_FAIL_TS="$NOW_TS"
        NEW_LAST_STATUS=fail
    fi
fi

# --- Atomic state write ---
cat > "${STATE_FILE}.tmp" <<EOF
consecutive_failures=${NEW_CONSECUTIVE}
alert_sent=${NEW_ALERT_SENT}
first_fail_ts=${NEW_FIRST_FAIL_TS}
last_status=${NEW_LAST_STATUS}
EOF
mv "${STATE_FILE}.tmp" "$STATE_FILE"

# --- Tick log line ---
if [[ "$STATUS" == "OK" ]]; then
    printf '%s status=ok consecutive_failures=%d alert_sent=%s\n' \
        "$NOW_ISO" "$NEW_CONSECUTIVE" "$NEW_ALERT_SENT"
else
    printf '%s status=fail consecutive_failures=%d alert_sent=%s reason=%s\n' \
        "$NOW_ISO" "$NEW_CONSECUTIVE" "$NEW_ALERT_SENT" "$REASON"
fi
