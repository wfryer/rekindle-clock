#!/bin/sh
# Copy the kindle-display KUAL extension from this repo to the Kindle over USB.
# Runs on the Mac. Wes runs it by hand; nothing else does.
#
#   sh deploy/deploy-kindle.sh --dry-run     show what would happen, change nothing
#   sh deploy/deploy-kindle.sh               back up, show the list, ask, copy
#
# Options:
#   --kindle PATH       where the Kindle is mounted (default /Volumes/Kindle)
#   --backup-dir PATH   where the dated backup folder goes (default: the folder
#                       that holds this repo, so backups stay out of git)
#
# What it does:
#   1. Refuses to run unless the Kindle is really mounted (a mounted drive with
#      an extensions folder, not just an empty folder of that name).
#   2. Backs up extensions/kindle-display from the Kindle to a dated folder on
#      the Mac, named like "2026-12-10 kindle-display-backup".
#   3. Lists the files it will copy and waits for you to type yes.
#   4. Copies only the extension files. It never copies kindle.conf from the
#      repo, and never overwrites the Kindle's own kindle.conf or logs. If the
#      Kindle has no kindle.conf yet, it makes one from kindle.conf.example.
#   5. Prints the next steps.
# It does not delete anything on the Kindle and does not touch Wi-Fi.

set -u

REPO=$(cd "$(dirname "$0")/.." && pwd)
SRC="$REPO/kindle/kindle-display"
KINDLE=/Volumes/Kindle
BACKUP_PARENT=$(dirname "$REPO")
DRY=0

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    --kindle) KINDLE=${2:?--kindle needs a path}; shift 2 ;;
    --backup-dir) BACKUP_PARENT=${2:?--backup-dir needs a path}; shift 2 ;;
    -h|--help) sed -n '2,23p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)"; exit 2 ;;
  esac
done

DEST="$KINDLE/extensions/kindle-display"
FILES="config.xml menu.json kindle.conf.example hold_test.png no_signal.png
bin/survey.sh bin/bg_test.sh bin/hold_test.sh bin/fetch_test.sh bin/display_test.sh bin/display_loop.sh
bin/display_endless.sh"

say() { printf '%s\n' "$*"; }
stop_here() { say "STOPPED: $*"; exit 1; }

# 1. Kindle really mounted?
[ -d "$KINDLE" ] || stop_here "no Kindle at $KINDLE. Plug it in and wait for it to appear in Finder."
mounted=0
while IFS= read -r line; do
  case "$line" in *" on $KINDLE ("*) mounted=1 ;; esac
done <<EOF
$(mount)
EOF
[ "$mounted" = 1 ] || stop_here "$KINDLE exists but is not a mounted drive."
[ -d "$KINDLE/extensions" ] || stop_here "$KINDLE has no extensions folder; is this the Kindle with KUAL?"

# Repo files all present? kindle.conf is never in this list.
for f in $FILES; do
  [ -f "$SRC/$f" ] || stop_here "missing in the repo: kindle/kindle-display/$f"
done

[ "$DRY" = 1 ] && say "DRY RUN: nothing will be changed."
say "Kindle: $KINDLE"
say "Extension folder on the Kindle: $DEST"

# 2. Backup
today=$(date +%Y-%m-%d)
BACKUP="$BACKUP_PARENT/$today kindle-display-backup"
i=2
while [ -e "$BACKUP" ]; do
  BACKUP="$BACKUP_PARENT/$today kindle-display-backup $i"; i=$((i + 1))
done
if [ -d "$DEST" ]; then
  if [ "$DRY" = 1 ]; then
    say "Would back up the Kindle's extension folder to: $BACKUP"
  else
    cp -R "$DEST" "$BACKUP" || stop_here "backup failed; nothing was copied to the Kindle."
    say "Backup made: $BACKUP"
  fi
else
  say "No kindle-display folder on the Kindle yet, so there is nothing to back up."
  BACKUP="(none: there was no kindle-display folder before)"
fi

# 3. Show the plan and ask
say ""
say "Files to copy to the Kindle (replacing the Kindle's copies):"
for f in $FILES; do
  if [ -f "$DEST/$f" ] && cmp -s "$SRC/$f" "$DEST/$f"; then
    say "  $f   (same as on the Kindle)"
  elif [ -f "$DEST/$f" ]; then
    say "  $f   (changed)"
  else
    say "  $f   (new)"
  fi
done
if [ -f "$DEST/kindle.conf" ]; then
  say "kindle.conf: already on the Kindle; it will be left exactly as it is."
  NEED_CONF=0
else
  say "kindle.conf: not on the Kindle; it will be made from kindle.conf.example."
  NEED_CONF=1
fi
say "Not copied: kindle.conf from this repo, logs, anything else."

if [ "$DRY" = 1 ]; then
  say ""
  say "DRY RUN finished. Nothing was changed."
  exit 0
fi

say ""
printf 'Type yes to copy these files to the Kindle: '
read -r answer || answer=""
[ "$answer" = yes ] || stop_here "you did not type yes; nothing was copied. (The backup is kept.)"

# 4. Copy (no Mac "._" side files on the Kindle's drive)
COPYFILE_DISABLE=1; export COPYFILE_DISABLE
mkdir -p "$DEST/bin" || stop_here "could not make $DEST/bin"
for f in $FILES; do
  cp -X "$SRC/$f" "$DEST/$f" || stop_here "copy failed at $f. Restore from the backup if needed: $BACKUP"
done
if [ "$NEED_CONF" = 1 ]; then
  cp -X "$SRC/kindle.conf.example" "$DEST/kindle.conf" || stop_here "could not make kindle.conf"
fi
count=0
for f in $FILES; do
  cmp -s "$SRC/$f" "$DEST/$f" || stop_here "check failed: $f on the Kindle differs from the repo"
  count=$((count + 1))
done
sync
say "Copied and checked $count files."

# 5. Next steps
cat <<EOF

NEXT STEPS (by hand):
  1. Edit $DEST/kindle.conf on the Mac
     and set SERVER_HOST to the Pi's address (and SERVER_PORT if not 8099).
  2. Eject the Kindle in Finder, then unplug the cable.
  3. On the Kindle, turn Wi-Fi on yourself and check it is connected.
  4. KUAL > Kindle Display > Fetch test. Wait about 30 seconds.
  5. Plug in, read extensions/kindle-display/fetch_test.log. Look for
     "RESULT: all checks passed". Eject and unplug again.
  6. KUAL > Kindle Display > Display test (10 min). Leave the cable OUT.
     It stops by itself after 10 minutes and the normal screen comes back.
     Emergency way out: hold the power button about 20 seconds.
  7. Plug in and read extensions/kindle-display/display.log.
  8. For the all-day "Display endless" button, follow the checklist in
     kindle/docs/endless-soak-test.md (stop it by plugging in the USB cable).
To undo: copy the backup folder back over extensions/kindle-display:
  $BACKUP
EOF
