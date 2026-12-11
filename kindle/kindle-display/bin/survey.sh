#!/bin/sh
# Kindle survey. READ ONLY: it does not turn on Wi-Fi, stop the screen
# software, or change any setting. It just records what this Kindle has,
# so the dashboard can be built to match. Results go to survey.log next
# to this extension, which Wes reads back on the Mac over USB.
#
# Written for BusyBox sh (the Kindle's shell). No nohup: this Kindle lacks it.

DIR=/mnt/us/extensions/kindle-display
LOG="$DIR/survey.log"

section() { echo; echo "===== $1 ====="; }

# Run a command if it exists; otherwise say it is missing.
try() {
  if command -v "$1" >/dev/null 2>&1; then
    "$@" 2>&1
  else
    echo "(not found: $1)"
  fi
}

{
  echo "KINDLE SURVEY"
  echo "Kindle clock says: $(date)"

  section "System"
  uname -a
  cat /etc/prettyversion.txt 2>/dev/null
  echo "Shell: $(readlink /bin/sh 2>/dev/null || echo /bin/sh)"

  section "Memory and storage"
  try free
  df -h /mnt/us 2>&1

  section "Why did 'command -v' fail last time? (error kept this time)"
  echo "-- command -v ls --"
  command -v ls 2>&1
  echo "exit code: $?"

  section "Tools present (found by file path, not by asking the shell)"
  for t in curl wget setsid nohup fbink; do
    found=""
    for d in /bin /sbin /usr/bin /usr/sbin /mnt/us/libkh/bin /mnt/us/usbnet/bin; do
      if [ -f "$d/$t" ] && [ -x "$d/$t" ]; then
        found="$found $d/$t"
      fi
    done
    if [ -n "$found" ]; then
      echo "$t: found at$found"
    else
      echo "$t: not found in any of the six folders"
    fi
  done

  section "Memory (first five lines of /proc/meminfo)"
  head -5 /proc/meminfo 2>&1

  section "Jailbreak folders (top-level names only)"
  for f in /mnt/us/usbnet /mnt/us/libkh; do
    if [ -d "$f" ]; then
      echo "$f: exists. Contents:"
      ls -1 "$f" 2>&1 | sed 's/^/  /'
    else
      echo "$f: does not exist"
    fi
  done
  echo "fbink in common jailbreak spots:"
  ls -l /mnt/us/libkh/bin/fbink /mnt/us/usbnet/bin/fbink \
        /mnt/us/extensions/*/bin/fbink 2>/dev/null || echo "  none found"

  section "curl version"
  try curl --version | head -3

  section "wget version"
  if command -v wget >/dev/null 2>&1; then
    wget --help 2>&1 | head -2
  else
    echo "(not found: wget)"
  fi

  section "BusyBox applets"
  try busybox --list 2>/dev/null | tr '\n' ' '
  echo

  section "eips self checks"
  echo "-- eips -i (screen info) --"
  try eips -i
  echo "-- eips -h (help) --"
  try eips -h | head -40

  section "Framebuffer"
  for f in virtual_size bits_per_pixel stride rotate; do
    echo "$f: $(cat /sys/class/graphics/fb0/$f 2>/dev/null)"
  done

  section "Screen software jobs (names for stop/start)"
  ls /etc/upstart 2>/dev/null | tr '\n' ' '
  echo
  for j in framework lab126_gui x pillow webreader; do
    echo "$j: $(status "$j" 2>&1)"
  done

  section "Power and screensaver (read only)"
  echo "preventScreenSaver: $(lipc-get-prop com.lab126.powerd preventScreenSaver 2>&1)"
  echo "powerd status:"
  lipc-get-prop com.lab126.powerd status 2>&1 | head -15
  echo "battery %: $(gasgauge-info -c 2>&1)"

  section "Wi-Fi state (read only, nothing is turned on)"
  echo "wirelessEnable: $(lipc-get-prop com.lab126.cmd wirelessEnable 2>&1)"
  echo "wifid cmState: $(lipc-get-prop com.lab126.wifid cmState 2>&1)"
  ifconfig wlan0 2>&1 | head -3

  section "Time zone"
  echo "TZ variable: ${TZ:-unset}"
  cat /etc/TZ 2>/dev/null
  ls -l /etc/localtime 2>/dev/null

  echo
  echo "SURVEY COMPLETE $(date)"
} > "$LOG" 2>&1
