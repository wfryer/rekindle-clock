#!/bin/sh
# "Display test (10 min)" button.
# Copies the display loop and kindle.conf into /tmp (RAM), then starts the
# loop in the background with setsid (the pattern proven by bg_test.sh) and
# returns at once, so KUAL is not held up. The loop stops by itself after 10
# minutes and puts the Kindle's screen software back.
#
# There is deliberately no button for an endless run yet.
# Way out at any time: hold the power button about 20 seconds.

EXT=/mnt/us/extensions/kindle-display
RUN=/tmp/kindle-display
LOG="$EXT/display.log"
TEST_MINUTES=10

note() { echo "$*" >> "$LOG" 2>/dev/null; }

mkdir -p "$RUN" || exit 0

uptime_s() { up=""; read -r up _ < /proc/uptime 2>/dev/null; echo "${up%%.*}"; }

# Only one loop at a time. A second tap must not stop or start anything.
# The lock holds the loop's process number ("pid"), or, for the first moments
# before the loop has written it, the power-on second it was taken ("started").
if ! mkdir "$RUN/lock" 2>/dev/null; then
  pid=$(cat "$RUN/lock/pid" 2>/dev/null)
  if [ -n "$pid" ]; then
    if kill -0 "$pid" 2>/dev/null; then
      note "display test already running; this tap did nothing"
      exit 0
    fi
  else
    started=$(cat "$RUN/lock/started" 2>/dev/null)
    now=$(uptime_s)
    case "$started" in ""|*[!0-9]*) started="" ;; esac
    case "$now" in ""|*[!0-9]*) now="" ;; esac
    if [ -n "$started" ] && [ -n "$now" ] && [ $((now - started)) -lt 30 ]; then
      note "display test is starting; this tap did nothing"
      exit 0
    fi
  fi
  rm -rf "$RUN/lock"
  mkdir "$RUN/lock" 2>/dev/null || exit 0
fi
uptime_s > "$RUN/lock/started"

if [ ! -f "$EXT/kindle.conf" ]; then
  note "no kindle.conf: copy kindle.conf.example to kindle.conf and set SERVER_HOST"
  rm -rf "$RUN/lock"
  exit 0
fi
if ! cp "$EXT/bin/display_loop.sh" "$RUN/display_loop.sh" || ! cp "$EXT/kindle.conf" "$RUN/kindle.conf"; then
  note "could not copy the loop or kindle.conf to $RUN; nothing was changed"
  rm -rf "$RUN/lock"
  exit 0
fi

note "---- new run: display test, $TEST_MINUTES minutes ----"
/usr/bin/setsid /bin/sh "$RUN/display_loop.sh" "$TEST_MINUTES" < /dev/null >> "$RUN/loop.out" 2>&1 &
note "launcher exited"
exit 0
