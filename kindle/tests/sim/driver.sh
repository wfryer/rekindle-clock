#!/bin/sh
# Runs in the BusyBox container. Presses a "button" the way KUAL would (runs
# the launcher and lets it return), then waits for the background job.
S=/sim/state
EXT=/mnt/us/extensions/kindle-display
RUN=/tmp/kindle-display
up() { cut -d' ' -f1 /proc/uptime; }
wait_lock_gone() {
  i=0; /bin/sleep 0.5
  while [ -d "$RUN/lock" ] && [ "$i" -lt "$1" ]; do /bin/sleep 0.2; i=$((i + 1)); done
}
case "$1" in
  display)
    t0=$(up); sh "$EXT/bin/display_test.sh"; t1=$(up)
    echo "launcher_seconds=$(awk -v a="$t0" -v b="$t1" 'BEGIN { print b - a }')" >> "$S/driver.out"
    if [ "$2" = double ]; then sh "$EXT/bin/display_test.sh"; fi
    wait_lock_gone 900 ;;
  usb)
    # The USB cable is in: /mnt/us is NOT mounted, only its bare folder exists.
    mkdir -p "$EXT" "$RUN/lock"
    cp /sim/kindle.conf "$RUN/kindle.conf"
    cp /sim/ext-bin/display_loop.sh "$RUN/display_loop.sh"
    /usr/bin/setsid /bin/sh "$RUN/display_loop.sh" 10 < /dev/null >> "$RUN/loop.out" 2>&1 &
    wait_lock_gone 900
    ls -A "$EXT" > "$S/bare_mountpoint_listing" 2>&1 ;;
  endless)
    # "Display endless" button; $2 may press a second button while it runs.
    t0=$(up); sh "$EXT/bin/display_endless.sh"; t1=$(up)
    echo "launcher_seconds=$(awk -v a="$t0" -v b="$t1" 'BEGIN { print b - a }')" >> "$S/driver.out"
    case "$2" in
      double) sh "$EXT/bin/display_endless.sh" ;;
      test) sh "$EXT/bin/display_test.sh" ;;
    esac
    wait_lock_gone 5000 ;;
  test-then-endless)
    sh "$EXT/bin/display_test.sh"
    sh "$EXT/bin/display_endless.sh"
    wait_lock_gone 900 ;;
  fetch)
    t0=$(up); sh "$EXT/bin/fetch_test.sh"; t1=$(up)
    echo "launcher_seconds=$(awk -v a="$t0" -v b="$t1" 'BEGIN { print b - a }')" >> "$S/driver.out"
    i=0
    while ! grep -q "FETCH TEST COMPLETE" "$EXT/fetch_test.log" 2>/dev/null && [ "$i" -lt 300 ]; do
      /bin/sleep 0.2; i=$((i + 1))
    done ;;
esac
echo "driver done" >> "$S/driver.out"
