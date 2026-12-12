#!/bin/sh
# "Display endless (stop: plug in USB)" button.
# Same as display_test.sh, but the loop has no time limit (it is given 0).
# Copies the display loop, kindle.conf and no_signal.png into /tmp (RAM),
# then starts the loop in the background with setsid and returns at once, so
# KUAL is not held up.
#
# To stop it: plug the Kindle's USB cable into a computer. The loop notices
# that the drive has gone, stops painting, waits until the computer gives the
# drive back (eject, then unplug), puts the normal Kindle software back and
# exits. It also stops by itself if the battery is very low and not rising.
# Way out at any time: hold the power button about 20 seconds.
#
# It uses the same lock as display_test.sh, so only one display loop can run.

EXT=/mnt/us/extensions/kindle-display
RUN=/tmp/kindle-display
LOG="$EXT/display.log"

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
      note "a display loop is already running; this tap did nothing"
      exit 0
    fi
  else
    started=$(cat "$RUN/lock/started" 2>/dev/null)
    now=$(uptime_s)
    case "$started" in ""|*[!0-9]*) started="" ;; esac
    case "$now" in ""|*[!0-9]*) now="" ;; esac
    if [ -n "$started" ] && [ -n "$now" ] && [ $((now - started)) -lt 30 ]; then
      note "a display loop is starting; this tap did nothing"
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
if ! cp "$EXT/bin/display_loop.sh" "$RUN/display_loop.sh" || ! cp "$EXT/kindle.conf" "$RUN/kindle.conf" \
   || ! cp "$EXT/no_signal.png" "$RUN/no_signal.png"; then
  note "could not copy the loop, kindle.conf or no_signal.png to $RUN; nothing was changed"
  rm -rf "$RUN/lock"
  exit 0
fi

note "---- new run: display endless (stop: plug in USB) ----"
/usr/bin/setsid /bin/sh "$RUN/display_loop.sh" 0 < /dev/null >> "$RUN/loop.out" 2>&1 &
note "launcher exited"
exit 0
