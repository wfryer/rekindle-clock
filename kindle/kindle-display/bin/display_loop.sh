#!/bin/sh
# Display loop. Fetches the picture from picture-maker and paints it, once a
# minute, with the Kindle's screen software stopped so nothing draws over it.
#
# Started ONLY by display_test.sh or display_endless.sh, which copy this file
# and kindle.conf to /tmp/kindle-display first and run the copy, so the loop
# never depends on the USB drive (/mnt/us), which belongs to the Mac while a
# cable is in.
#
#   sh display_loop.sh MINUTES    stop by itself after MINUTES (the test uses 10)
#   sh display_loop.sh 0          endless mode: no time limit (see below)
#
# Endless mode (MINUTES is 0). Everything in this list happens ONLY in endless
# mode; with a limit above 0 the loop behaves exactly as it did before.
# - Stop signal: the USB drive leaving /proc/mounts (the cable is plugged into
#   a computer). Checked at the start of every cycle, before any fetch or
#   paint, by usb_stop_signal(). One missing check is forgiven; two in a row,
#   5 seconds apart, mean stop. Then the loop does not fetch, paint or touch
#   /mnt/us until the drive comes back, waits 5 more seconds, copies its RAM
#   log to the drive once, puts the screen software back and exits.
# - After FAIL_MARKER_AFTER failed fetch cycles in a row (default 5), it paints
#   no_signal.png once, with a full refresh, so a frozen clock never looks
#   real. The first good picture after that is painted with a full refresh.
# - Per-cycle log lines stay in RAM. The drive gets one summary line every 60
#   cycles (about an hour) and one copy of the RAM log at a clean stop.
# - If the battery level is readable and stays at or below LOW_BATTERY_STOP
#   (default 8) for 3 cycles in a row without rising, it stops and restores.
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
MARKER="$RUN/no_signal.png"
# Endless mode: seconds between drive checks, seconds to let the drive settle
# after it comes back, and cycles between summary lines on the drive.
USB_POLL=5
USB_SETTLE=5
SUMMARY_EVERY=60
RAM_MARK="endless mode: from here on, per-cycle lines stay in RAM"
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

# RAM_ONLY is 1 only in endless mode, once the screen software is stopped.
RAM_ONLY=0
log() {
  echo "$*" >> "$LOG_RAM" 2>/dev/null
  cap_log "$LOG_RAM"
  if [ "$RAM_ONLY" != 1 ] && us_mounted; then
    { echo "$*" >> "$LOG_US"; } 2>/dev/null
    cap_log "$LOG_US"
  fi
  return 0
}

# One line to RAM and, if mounted, to the drive, even in RAM-only mode.
# Endless mode uses it only for the hourly summary.
log_drive() {
  echo "$*" >> "$LOG_RAM" 2>/dev/null
  cap_log "$LOG_RAM"
  if us_mounted; then
    { echo "$*" >> "$LOG_US"; } 2>/dev/null
    cap_log "$LOG_US"
  fi
  return 0
}

# Endless mode, at a clean stop: copy this run's RAM lines (from RAM_MARK on)
# to the drive log, once, and only if the drive is mounted.
SAVED=0
save_ram_log() {
  [ "$SAVED" = 1 ] && return 0
  SAVED=1
  if ! us_mounted; then
    log "drive not mounted; RAM log not copied to it"
    return 0
  fi
  first=$(grep -n -F "$RAM_MARK" "$LOG_RAM" 2>/dev/null | tail -n 1 | cut -d: -f1)
  case "$first" in ""|*[!0-9]*) first=1 ;; esac
  {
    echo "---- copy of the RAM log for this endless run ----"
    sed -n "$first,\$p" "$LOG_RAM"
    echo "---- end of the RAM log copy; restore steps follow in RAM only ----"
  } >> "$LOG_US" 2>/dev/null
  cap_log "$LOG_US"
  return 0
}

# Sleep that a TERM can cut short (the sleep runs in the background).
SLEEP_PID=""
nap() {
  sleep "$1" &
  SLEEP_PID=$!
  wait "$SLEEP_PID"
  SLEEP_PID=""
}

# The stop signal. Kept in one small function so it is easy to change later.
# Returns 0 (stop) when the drive is missing from /proc/mounts twice in a
# row, USB_POLL seconds apart. Returns 1 to carry on; SKIP_PAINT is set to 1
# when one check missed and the next one found the drive again.
SKIP_PAINT=0
usb_stop_signal() {
  SKIP_PAINT=0
  us_mounted && return 1
  log "drive not listed as mounted; skipping this paint; checking again in $USB_POLL s"
  nap "$USB_POLL"
  if us_mounted; then
    log "drive is listed again; carrying on"
    SKIP_PAINT=1
    return 1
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
# New keys for endless mode. A kindle.conf made before them lacks them, so these
# defaults are what normally applies.
FAIL_MARKER_AFTER=5
LOW_BATTERY_STOP=8
ENDLESS=0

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
      FAIL_MARKER_AFTER) [ -n "$val" ] && FAIL_MARKER_AFTER=$val ;;
      LOW_BATTERY_STOP) [ -n "$val" ] && LOW_BATTERY_STOP=$val ;;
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
  if [ "$MAX_MINUTES" -eq 0 ]; then
    ENDLESS=1
    if ! is_number "$FAIL_MARKER_AFTER" || [ "$FAIL_MARKER_AFTER" -lt 1 ]; then
      log "kindle.conf: FAIL_MARKER_AFTER must be a whole number, 1 or more"; return 1
    fi
    if ! is_number "$LOW_BATTERY_STOP" || [ "$LOW_BATTERY_STOP" -gt 100 ]; then
      log "kindle.conf: LOW_BATTERY_STOP must be a whole number from 0 to 100"; return 1
    fi
  fi
  return 0
}

# Endless mode, once per cycle. Returns 0 (stop) when the level is readable
# and has been at or below LOW_BATTERY_STOP for 3 cycles in a row without
# rising above the first of those readings. An unreadable level never stops.
low_n=0
low_first=0
battery_says_stop() {
  b=$1
  if ! is_number "$b" || [ "$b" -gt 100 ] || [ "$b" -gt "$LOW_BATTERY_STOP" ]; then
    low_n=0
    return 1
  fi
  if [ "$low_n" -eq 0 ] || [ "$b" -gt "$low_first" ]; then
    low_first=$b
    low_n=1
  else
    low_n=$((low_n + 1))
  fi
  [ "$low_n" -ge 3 ]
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
  pfile=${2:-$PIC}
  if [ "$1" = full ]; then
    eips -f -g "$pfile" > /dev/null 2>&1
  else
    eips -g "$pfile" > /dev/null 2>&1
  fi
  PAINT_RC=$?
}

# ---------------------------------------------------------------- restore
CHANGED=0
RESTORED=0
restore() {
  [ "$RESTORED" = 1 ] && return 0
  RESTORED=1
  if [ -n "$SLEEP_PID" ]; then kill "$SLEEP_PID" 2>/dev/null; fi
  if [ "$RAM_ONLY" = 1 ]; then save_ram_log; fi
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
# Called by the trap below.
# shellcheck disable=SC2329
on_term() {
  [ "$ENDLESS" = 1 ] && log "stopped: told to quit (TERM)"
  restore
  exit 1
}
trap 'on_term' TERM INT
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
if [ "$ENDLESS" = 1 ]; then
  log "endless mode: no time limit; stop by plugging the USB cable into a computer"
  log "endless settings: FAIL_MARKER_AFTER=$FAIL_MARKER_AFTER LOW_BATTERY_STOP=$LOW_BATTERY_STOP"
  [ -f "$MARKER" ] || log "no_signal.png is not in $RUN; the no-signal marker cannot be shown"
fi

# Get one good picture BEFORE changing anything, so the screen is never left
# with the screen software stopped and nothing to show.
if ! fetch_picture; then
  log "first fetch $FETCH_NOTE; screen software left running; stopping"
  exit 1
fi
log "first fetch $FETCH_NOTE"

if [ "$ENDLESS" = 1 ]; then
  log "$RAM_MARK"
  RAM_ONLY=1
fi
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
STOP_REASON=""
fail_streak=0
marker_shown=0
fails_total=0
fulls_total=0
while :; do
  cycle=$((cycle + 1))
  got=1
  if [ "$ENDLESS" = 1 ]; then
    if usb_stop_signal; then
      STOP_REASON="usb cable"
      break
    fi
  fi
  if [ "$SKIP_PAINT" = 1 ]; then
    got=skip
  elif [ "$cycle" -gt 1 ]; then
    fetch_picture || got=0
  fi
  if [ "$got" = skip ]; then
    FETCH_NOTE="skipped"
    pnote="paint skipped (drive check missed once)"
  elif [ "$got" = 1 ]; then
    if [ "$marker_shown" = 1 ]; then
      need_full=1
      marker_shown=0
    fi
    fail_streak=0
    if [ "$need_full" = 1 ] || [ $((cycle % FULL_REFRESH_EVERY)) -eq 0 ]; then
      mode=full
    else
      mode=partial
    fi
    paint "$mode"
    if [ "$PAINT_RC" -eq 0 ]; then need_full=0; else need_full=1; fi
    [ "$mode" = full ] && fulls_total=$((fulls_total + 1))
    pnote="painted $mode (eips exit $PAINT_RC)"
  else
    if [ $((cycle % FULL_REFRESH_EVERY)) -eq 0 ]; then need_full=1; fi
    pnote="kept last picture"
    fail_streak=$((fail_streak + 1))
    fails_total=$((fails_total + 1))
    if [ "$ENDLESS" = 1 ] && [ "$marker_shown" = 0 ] && [ "$fail_streak" -ge "$FAIL_MARKER_AFTER" ] && [ -f "$MARKER" ]; then
      paint full "$MARKER"
      fulls_total=$((fulls_total + 1))
      if [ "$PAINT_RC" -eq 0 ]; then marker_shown=1; fi
      need_full=1
      pnote="painted no-signal marker full (eips exit $PAINT_RC) after $fail_streak failed cycles"
    fi
  fi
  get_sleep
  batt=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null | tr -d ' \t\r\n')
  wifi=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null | tr -d ' \t\r\n')
  if [ "$ENDLESS" = 1 ]; then
    chg=$(lipc-get-prop com.lab126.powerd isCharging 2>/dev/null | tr -d ' \t\r\n')
    log "cycle $cycle: fetch $FETCH_NOTE; $pnote; sleep $SLEEP_S ($SLEEP_NOTE); battery ${batt:-?}; wifi ${wifi:-?}; charging ${chg:-?}"
    if [ $((cycle % SUMMARY_EVERY)) -eq 0 ]; then
      now=$(uptime_s)
      if is_number "$now"; then up_min=$((now / 60)); else up_min="?"; fi
      log_drive "summary: cycle $cycle; uptime $up_min min; battery ${batt:-?}; charging ${chg:-?}; wifi ${wifi:-?}; failed fetches $fails_total; full refreshes $fulls_total"
    fi
    if battery_says_stop "$batt"; then
      log "stopped: low battery (level $batt, at or below $LOW_BATTERY_STOP for 3 cycles, not rising)"
      STOP_REASON="low battery"
      break
    fi
  else
    log "cycle $cycle: fetch $FETCH_NOTE; $pnote; sleep $SLEEP_S ($SLEEP_NOTE); battery ${batt:-?}; wifi ${wifi:-?}"
  fi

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

if [ "$STOP_REASON" = "usb cable" ]; then
  # The computer owns the drive now: no fetch, no paint, no writes to /mnt/us.
  log "drive still not listed as mounted: stop signal (usb cable); waiting for the drive to come back"
  while ! us_mounted; do
    nap "$USB_POLL"
  done
  log "drive is back; waiting $USB_SETTLE s for it to settle"
  nap "$USB_SETTLE"
  log "stopped: usb cable"
fi

restore
log "==== display loop end ===="
exit 0
