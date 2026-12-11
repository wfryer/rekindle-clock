#!/bin/sh
# Hold test. Stops the Kindle's screen software so nothing draws over our
# picture, paints hold_test.png, holds it 60 seconds, then puts everything back.
#
# Launcher: starts ONE background job with setsid (the pattern proven by
# bg_test.sh) and returns at once, so KUAL is not held up. The job is this
# same file, run again with the word "job".
#
# Every stage is logged to hold_test.log with its exit code, numbered by
# stage rather than by clock time, because the Kindle clock is wrong.
# The restore always runs, even if stopping or painting fails.
# Nothing here starts at boot. Wi-Fi is not touched.

DIR=/mnt/us/extensions/kindle-display
LOG="$DIR/hold_test.log"
PIC="$DIR/hold_test.png"

if [ "$1" != "job" ]; then
  # ---- launcher ----
  echo "---- new run ----" >> "$LOG"
  /usr/bin/setsid /bin/sh "$DIR/bin/hold_test.sh" job < /dev/null >> "$LOG" 2>&1 &
  echo "launcher exited" >> "$LOG"
  exit 0
fi

# ---- background job (output already goes to the log) ----
trap "" HUP

n=0
stage() { n=$((n + 1)); echo "stage $n: $*"; }
run() { "$@"; rc=$?; echo "  exit code: $rc"; return $rc; }
show_status() {
  for j in framework lab126_gui lab126_gui_monitor x pillow webreader; do
    echo "  $j: $(status "$j" 2>&1)"
  done
}

restored=0
restore() {
  [ "$restored" = 1 ] && return 0
  restored=1
  stage "restore: preventScreenSaver back to 0"
  run lipc-set-prop com.lab126.powerd preventScreenSaver 0
  stage "restore: start lab126_gui"
  run start lab126_gui
  stage "restore: start framework"
  run start framework
  stage "status after restore"
  show_status
  echo "restored"
}
# If the job is told to quit, or ends for any reason, restore first.
trap 'restore; exit 1' TERM INT
trap 'restore' EXIT

echo "job started"

stage "status before"
show_status

stage "set preventScreenSaver to 1"
run lipc-set-prop com.lab126.powerd preventScreenSaver 1

stage "stop framework"
run stop framework

stage "stop lab126_gui"
run stop lab126_gui

stage "status after stop"
show_status

stage "wait 3 seconds for the screen to settle"
sleep 3

stage "paint picture with eips -f -g"
run eips -f -g "$PIC"

stage "hold 60 seconds"
# Sleep in the background and wait for it, so a quit signal is acted on
# at once instead of after the full 60 seconds.
sleep 60 &
wait $!
echo "  hold finished"

restore
echo "job finished"
