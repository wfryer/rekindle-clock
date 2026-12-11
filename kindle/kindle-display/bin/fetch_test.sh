#!/bin/sh
# "Fetch test" button. With Wi-Fi already joined by hand, asks picture-maker
# for /health, /seconds-to-next-minute and /kindle.png, checks the picture,
# and also checks that the tools the display loop needs work on this Kindle.
# Writes plain results to fetch_test.log. It does NOT stop any service, does
# NOT paint anything, and does NOT touch Wi-Fi (it only reads its state).
#
# Launcher: starts ONE background job with setsid (proven by bg_test.sh) and
# returns at once. The job is this same file run again with the word "job".
# Steps are numbered; the Kindle clock is never used.
# The server address is never written to the log.

EXT=/mnt/us/extensions/kindle-display
RUN=/tmp/kindle-display
LOG="$EXT/fetch_test.log"
CURL=/usr/bin/curl

if [ "$1" != "job" ]; then
  echo "---- new run ----" >> "$LOG" 2>/dev/null
  /usr/bin/setsid /bin/sh "$EXT/bin/fetch_test.sh" job < /dev/null >> "$LOG" 2>&1 &
  echo "launcher exited" >> "$LOG" 2>/dev/null
  exit 0
fi

# ---- background job (its output already goes to the log) ----
trap "" HUP
n=0
step() { n=$((n + 1)); echo "step $n: $*"; }
yesno() { if [ "$1" = 0 ]; then echo yes; else echo no; fi; }
file_size() {
  sz=$(wc -c < "$1" 2>/dev/null | tr -d ' ')
  case "$sz" in ""|*[!0-9]*) sz=0 ;; esac
  echo "$sz"
}
failed=0

echo "job started"
mkdir -p "$RUN"

step "settings (kindle.conf)"
SERVER_HOST=""; SERVER_PORT=8099
if [ -f "$EXT/kindle.conf" ]; then
  while IFS='=' read -r key val || [ -n "$key" ]; do
    key=$(echo "$key" | tr -d ' \t\r')
    val=${val%%#*}
    val=$(echo "$val" | tr -d " \t\r\"'")
    case "$key" in
      SERVER_HOST) SERVER_HOST=$val ;;
      SERVER_PORT) SERVER_PORT=$val ;;
    esac
  done < "$EXT/kindle.conf"
  echo "  kindle.conf found"
else
  echo "  kindle.conf NOT found: copy kindle.conf.example to kindle.conf and set SERVER_HOST"
fi
case "$SERVER_HOST" in
  ""|your-pi-address-here) echo "  SERVER_HOST: not set"; host_ok=1 ;;
  *[!A-Za-z0-9.-]*) echo "  SERVER_HOST: has characters that are not allowed"; host_ok=1 ;;
  *) echo "  SERVER_HOST: set (not shown here)"; host_ok=0 ;;
esac
echo "  SERVER_PORT: $SERVER_PORT"
BASE="http://$SERVER_HOST:$SERVER_PORT"

step "Wi-Fi and battery (read only)"
echo "  wifi cmState: $(lipc-get-prop com.lab126.wifid cmState 2>&1)"
echo "  battery: $(lipc-get-prop com.lab126.powerd battLevel 2>&1)"

step "tools the display loop needs"
if [ -x "$CURL" ]; then
  echo "  curl at $CURL: yes"
  echo "  curl version: $("$CURL" --version 2>&1 | head -1)"
  help=$("$CURL" --help 2>&1)
  case "$help" in *connect-timeout*) ;; *) help=$("$CURL" --help all 2>&1) ;; esac
  for opt in --connect-timeout --max-time --fail --silent --output; do
    case "$help" in
      *"$opt"*) echo "  curl option $opt: listed" ;;
      *) echo "  curl option $opt: NOT listed"; failed=$((failed + 1)) ;;
    esac
  done
else
  echo "  curl at $CURL: NO"; failed=$((failed + 1))
fi
printf 'abcdefghij' > "$RUN/tooltest" 2>/dev/null
if [ "$(dd if="$RUN/tooltest" bs=1 skip=1 count=3 2>/dev/null)" = bcd ]; then r=yes; else r=no; failed=$((failed + 1)); fi
echo "  dd byte read works: $r"
if [ "$(file_size "$RUN/tooltest")" = 10 ]; then r=yes; else r=no; failed=$((failed + 1)); fi
echo "  wc -c size works: $r"
rm -f "$RUN/tooltest"
up=""; read -r up _ < /proc/uptime 2>/dev/null
case "${up%%.*}" in ""|*[!0-9]*) echo "  /proc/uptime readable: no" ;; *) echo "  /proc/uptime readable: yes" ;; esac
case "$(cat /proc/mounts 2>/dev/null)" in
  *" /mnt/us "*) echo "  /mnt/us listed as mounted: yes" ;;
  *) echo "  /mnt/us listed as mounted: no" ;;
esac
if [ -x /usr/bin/setsid ]; then r=yes; else r=no; fi
echo "  setsid at /usr/bin/setsid: $r"

if [ "$host_ok" != 0 ] || [ ! -x "$CURL" ]; then
  echo "RESULT: cannot ask the server (fix the settings or curl first)"
  echo "FETCH TEST COMPLETE"
  exit 0
fi

step "GET /health"
body=$("$CURL" -s -f --connect-timeout 5 -m 15 "$BASE/health" 2>/dev/null)
rc=$?
echo "  curl exit code: $rc"
first=$(echo "$body" | head -1 | tr -d '\r')
echo "  first line: ${first:-(nothing)}"
if [ "$rc" -ne 0 ] || [ "$first" != ok ]; then failed=$((failed + 1)); fi

step "GET /seconds-to-next-minute"
secs=$("$CURL" -s -f --connect-timeout 5 -m 15 "$BASE/seconds-to-next-minute" 2>/dev/null)
rc=$?
secs=$(echo "$secs" | tr -d ' \t\r\n')
echo "  curl exit code: $rc"
echo "  value: ${secs:-(nothing)}"
case "$secs" in
  ""|*[!0-9]*) echo "  is a whole number from 3 to 62: no"; failed=$((failed + 1)) ;;
  *) if [ "${#secs}" -le 3 ] && [ "$secs" -ge 3 ] && [ "$secs" -le 62 ]; then
       echo "  is a whole number from 3 to 62: yes"
     else
       echo "  is a whole number from 3 to 62: no"; failed=$((failed + 1))
     fi ;;
esac

step "GET /kindle.png (saved to $RUN/fetch_test.png)"
rm -f "$RUN/fetch_test.png"
"$CURL" -s -f --connect-timeout 5 -m 15 -o "$RUN/fetch_test.png" "$BASE/kindle.png" 2>/dev/null
rc=$?
echo "  curl exit code: $rc"
size=$(file_size "$RUN/fetch_test.png")
echo "  size: $size bytes"
if [ "$(dd if="$RUN/fetch_test.png" bs=1 skip=1 count=3 2>/dev/null)" = PNG ]; then png=0; else png=1; fi
echo "  starts with the PNG signature: $(yesno $png)"
if [ "$rc" -ne 0 ] || [ "$png" != 0 ] || [ "$size" -le 1024 ]; then
  failed=$((failed + 1))
fi

if [ "$failed" = 0 ]; then
  echo "RESULT: all checks passed"
else
  echo "RESULT: $failed check(s) failed"
fi
echo "FETCH TEST COMPLETE"
