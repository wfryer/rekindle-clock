#!/bin/sh
# Display loop. Fetches the picture from picture-maker and paints it, once a
# minute, with the Kindle's screen software stopped so nothing draws over it.
#
# Started ONLY by display_test.sh, which copies this file and kindle.conf to
# /tmp/kindle-display first and runs the copy, so the loop never depends on
# the USB drive (/mnt/us), which belongs to the Mac while a cable is in.
#
#   sh display_loop.sh MINUTES    stop by itself after MINUTES (the test uses 10)
#
# Rules followed (see CLAUDE-kindle-fetch.md):
# - Never uses the Kindle date or time (it is wrong). Elapsed time comes from
#   /proc/uptime, a counter of seconds since power on, which the wrong date
#   does not affect. The sleep length comes from the server.
# - Temp files and the picture live in /tmp (RAM).
# - The log goes to /tmp, and also to the USB drive only while it is mounted,
#   and both are capped at about 100 KB.
# - The restore (screen saver setting back, lab126_gui and framework started)
#   always runs, exactly once, however the loop ends.
# - Old BusyBox shell: no arrays, no [[ ]], no nohup, no "c-o-m-m-a-n-d".

RUN=/tmp/kindle-display
EXT=/mnt/us/extensions/kindle-display
CONF="$RUN/kindle.conf"
LOG_RAM="$RUN/display.log"
LOG_US="$EXT/display.log"
LOG_MAX=100000
PIC="$RUN/current.png"
NEW="$RUN/new.png"
CURL=/usr/bin/curl
# Length of a minute in seconds: used for the time limit and for the sleep
# when the server does not answer. Always 60 on the Kindle; tests shorten it.
MINUTE="${KD_MINUTE_SECONDS:-60}"
ARG_MINUTES="${1:-}"

trap "" HUP

# ---------------------------------------------------------------- helpers
us_mounted() {
  case "$(cat /proc/mounts 2>/dev/null)" in
    *" /mnt/us "*) return 0 ;;
  esac
  return 1
}

file_size() {
  sz=$(wc -c < "$1" 2>/dev/null | tr -d ' ')
  case "$sz" in ""|*[!0-9]*) sz=0 ;; esac
  echo "$sz"
}

cap_log() {
  if [ "$(file_size "$1")" -gt "$LOG_MAX" ]; then
    mv -f "$1" "$1.1" 2>/dev/null || : > "$1" 2>/dev/null
  fi
}

log() {
  echo "$*" >> "$LOG_RAM" 2>/dev/null
  cap_log "$LOG_RAM"
  if us_mounted; then
    { echo "$*" >> "$LOG_US"; } 2>/dev/null
    cap_log "$LOG_US"
  fi
  return 0
}

is_number() {
  case "$1" in
    ""|*[!0-9]*) return 1 ;;
  esac
  [ "${#1}" -le 6 ]
}

uptime_s() {
  up=""
  read -r up _ < /proc/uptime 2>/dev/null
  echo "${up%%.*}"
}

# A PNG file starts with the byte 0x89 and then the letters PNG. Compare only
# the letters (bytes 2 to 4), so no odd byte has to pass through the shell.
is_png() {
  [ "$(dd if="$1" bs=1 skip=1 count=3 2>/dev/null)" = PNG ]
}

# ---------------------------------------------------------------- settings
SERVER_HOST=""
SERVER_PORT=8099
MAX_MINUTES=""
FULL_REFRESH_EVERY=30

read_conf() {
  [ -f "$CONF" ] || return 1
  while IFS='=' read -r key val || [ -n "$key" ]; do
    key=$(echo "$key" | tr -d ' \t\r')
    val=${val%%#*}
    val=$(echo "$val" | tr -d " \t\r\"'")
    case "$key" in
      SERVER_HOST) SERVER_HOST=$val ;;
      SERVER_PORT) SERVER_PORT=$val ;;
      MAX_MINUTES) MAX_MINUTES=$val ;;
      FULL_REFRESH_EVERY) FULL_REFRESH_EVERY=$val ;;
    esac
  done < "$CONF"
  return 0
}

check_conf() {
  case "$SERVER_HOST" in
    ""|your-pi-address-here)
      log "kindle.conf: SERVER_HOST is not set"; return 1 ;;
    *[!A-Za-z0-9.-]*)
      log "kindle.conf: SERVER_HOST has characters that are not allowed"; return 1 ;;
  esac
  if ! is_number "$SERVER_PORT" || [ "$SERVER_PORT" -lt 1 ] || [ "$SERVER_PORT" -gt 65535 ]; then
    log "kindle.conf: SERVER_PORT must be a number from 1 to 65535"; return 1
  fi
  if ! is_number "$FULL_REFRESH_EVERY" || [ "$FULL_REFRESH_EVERY" -lt 1 ]; then
    log "kindle.conf: FULL_REFRESH_EVERY must be a whole number, 1 or more"; return 1
  fi
  [ -n "$ARG_MINUTES" ] && MAX_MINUTES=$ARG_MINUTES
  [ -z "$MAX_MINUTES" ] && MAX_MINUTES=0
  if ! is_number "$MAX_MINUTES"; then
    log "MAX_MINUTES must be a whole number (0 means no limit)"; return 1
  fi
  if ! is_number "$MINUTE" || [ "$MINUTE" -lt 1 ]; then
    MINUTE=60
  fi
  return 0
}

# ---------------------------------------------------------------- server
FETCH_NOTE=""
fetch_picture() {
  rm -f "$NEW"
  "$CURL" -s -f --connect-timeout 5 -m 15 -o "$NEW" "$BASE/kindle.png" 2>/dev/null
  rc=$?
  if [ "$rc" -ne 0 ]; then
    FETCH_NOTE="failed (curl exit $rc)"; rm -f "$NEW"; return 1
  fi
  if ! is_png "$NEW"; then
    FETCH_NOTE="failed (not a PNG)"; rm -f "$NEW"; return 1
  fi
  size=$(file_size "$NEW")
  if [ "$size" -le 1024 ]; then
    FETCH_NOTE="failed (only $size bytes)"; rm -f "$NEW"; return 1
  fi
  if ! mv -f "$NEW" "$PIC"; then
    FETCH_NOTE="failed (could not save)"; return 1
  fi
  FETCH_NOTE="ok ($size bytes)"
  return 0
}

SLEEP_S=60
SLEEP_NOTE=""
get_sleep() {
  s=$("$CURL" -s -f --connect-timeout 5 -m 15 "$BASE/seconds-to-next-minute" 2>/dev/null)
  s=$(echo "$s" | tr -d ' \t\r\n')
  if is_number "$s"; then
    SLEEP_NOTE="from server"
  else
    s=$MINUTE; SLEEP_NOTE="fallback"
  fi
  [ "$s" -lt 3 ] && s=3
  [ "$s" -gt 65 ] && s=65
  SLEEP_S=$s
}

PAINT_RC=0
paint() {
  if [ "$1" = full ]; then
    eips -f -g "$PIC" > /dev/null 2>&1
  else
    eips -g "$PIC" > /dev/null 2>&1
  fi
  PAINT_RC=$?
}

# ---------------------------------------------------------------- restore
CHANGED=0
RESTORED=0
SLEEP_PID=""
restore() {
  [ "$RESTORED" = 1 ] && return 0
  RESTORED=1
  if [ -n "$SLEEP_PID" ]; then kill "$SLEEP_PID" 2>/dev/null; fi
  if [ "$CHANGED" = 1 ]; then
    log "restore: preventScreenSaver back to 0"
    lipc-set-prop com.lab126.powerd preventScreenSaver 0
    log "  exit code: $?"
    log "restore: start lab126_gui"
    start lab126_gui > /dev/null 2>&1
    log "  exit code: $?"
    log "restore: start framework"
    start framework > /dev/null 2>&1
    log "  exit code: $?"
    log "restored"
  fi
  rm -rf "$RUN/lock"
  return 0
}

# ---------------------------------------------------------------- main
mkdir -p "$RUN"
mkdir -p "$RUN/lock" 2>/dev/null
echo "$$" > "$RUN/lock/pid"
trap 'restore; exit 1' TERM INT
trap 'restore' EXIT

log "==== display loop start ===="
if ! read_conf; then
  log "no settings file in $RUN; nothing was changed"
  exit 1
fi
if ! check_conf; then
  log "settings not usable; nothing was changed"
  exit 1
fi
BASE="http://$SERVER_HOST:$SERVER_PORT"
log "settings: MAX_MINUTES=$MAX_MINUTES FULL_REFRESH_EVERY=$FULL_REFRESH_EVERY (server from kindle.conf)"

# Get one good picture BEFORE changing anything, so the screen is never left
# with the screen software stopped and nothing to show.
if ! fetch_picture; then
  log "first fetch $FETCH_NOTE; screen software left running; stopping"
  exit 1
fi
log "first fetch $FETCH_NOTE"

CHANGED=1
log "stage: preventScreenSaver 1"
lipc-set-prop com.lab126.powerd preventScreenSaver 1
log "  exit code: $?"
log "stage: stop framework"
stop framework > /dev/null 2>&1
log "  exit code: $?"
log "stage: stop lab126_gui"
stop lab126_gui > /dev/null 2>&1
log "  exit code: $?"
sleep 3

START_UP=$(uptime_s)
cycle=0
need_full=1
while :; do
  cycle=$((cycle + 1))
  got=1
  if [ "$cycle" -gt 1 ]; then
    fetch_picture || got=0
  fi
  if [ "$got" = 1 ]; then
    if [ "$need_full" = 1 ] || [ $((cycle % FULL_REFRESH_EVERY)) -eq 0 ]; then
      mode=full
    else
      mode=partial
    fi
    paint "$mode"
    if [ "$PAINT_RC" -eq 0 ]; then need_full=0; else need_full=1; fi
    pnote="painted $mode (eips exit $PAINT_RC)"
  else
    if [ $((cycle % FULL_REFRESH_EVERY)) -eq 0 ]; then need_full=1; fi
    pnote="kept last picture"
  fi
  get_sleep
  batt=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null | tr -d ' \t\r\n')
  wifi=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null | tr -d ' \t\r\n')
  log "cycle $cycle: fetch $FETCH_NOTE; $pnote; sleep $SLEEP_S ($SLEEP_NOTE); battery ${batt:-?}; wifi ${wifi:-?}"

  if [ "$MAX_MINUTES" -gt 0 ]; then
    now=$(uptime_s)
    if is_number "$now" && is_number "$START_UP"; then
      elapsed=$((now - START_UP))
    else
      elapsed=$((cycle * MINUTE))
    fi
    if [ "$elapsed" -ge $((MAX_MINUTES * MINUTE)) ]; then
      log "time limit reached after $cycle cycles"
      break
    fi
  fi

  sleep "$SLEEP_S" &
  SLEEP_PID=$!
  wait "$SLEEP_PID"
  SLEEP_PID=""
done

restore
log "==== display loop end ===="
exit 0
