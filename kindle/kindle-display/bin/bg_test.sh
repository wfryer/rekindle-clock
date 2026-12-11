#!/bin/sh
# Background test. Proves a job can keep running on its own after KUAL's
# button returns, using setsid (this Kindle has no nohup).
# It only writes to bg_test.log. It does not stop or start any service,
# and does not touch Wi-Fi.
# Tick numbers are used instead of the clock, because the Kindle clock is wrong.

DIR=/mnt/us/extensions/kindle-display
LOG="$DIR/bg_test.log"

echo "---- new run ----" >> "$LOG"

# The background job. setsid puts it in its own session, away from KUAL.
# Input comes from /dev/null; its output and errors go to the log, not to
# the launcher.
/usr/bin/setsid sh -c '
  trap "" HUP
  i=1
  while [ "$i" -le 15 ]; do
    echo "tick $i"
    sleep 2
    i=$((i + 1))
  done
  echo "done"
' < /dev/null >> "$LOG" 2>&1 &

echo "launcher exited" >> "$LOG"
exit 0
