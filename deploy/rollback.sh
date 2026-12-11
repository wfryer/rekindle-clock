#!/usr/bin/env bash
# rollback.sh: undo the last deploy of picture-maker. Run on the Mac.
#
#   deploy/rollback.sh                  use the most recent backup
#   deploy/rollback.sh NAME             use a named backup, e.g. 2026-12-10_picture-maker
#   deploy/rollback.sh --dry-run        print every step, change nothing, connect to nothing
#   deploy/rollback.sh --yes            do not ask for confirmation
#
# What it does on the Pi:
#   1  stops and removes ONLY the picture-maker container
#   2  moves the current ~/picture-maker aside (kept, not deleted)
#   3  puts the backup folder back, and the previous image tag back
#   4  starts the previous version again, but only if it was running before
#      the deploy (after a first deploy, it simply leaves picture-maker off)
# Whisper, Piper and everything else are not touched.
set -euo pipefail

DRY=0; YES=0; NAME=""
usage() { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; }
for arg in "$@"; do
  case "$arg" in
    -n|--dry-run) DRY=1 ;;
    -y|--yes) YES=1 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "Unknown option: $arg" >&2; usage >&2; exit 64 ;;
    *) NAME="$arg" ;;
  esac
done
case "$NAME" in
  ""|[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]_picture-maker*) ;;
  *) echo "Backup names look like 2026-12-10_picture-maker" >&2; exit 64 ;;
esac
case "$NAME" in *"/"*|*" "*|*..*) echo "Bad backup name" >&2; exit 64 ;; esac

HERE="$(cd "$(dirname "$0")" && pwd)"
HOSTS="$HERE/hosts.local"
[ -f "$HOSTS" ] || { echo "deploy/hosts.local not found (copy hosts.local.example)." >&2; exit 1; }
# shellcheck source=/dev/null
. "$HOSTS"
[ -n "${PI_SSH:-}" ] || { echo "PI_SSH is empty in deploy/hosts.local" >&2; exit 1; }
REMOTE_DIR="${REMOTE_DIR:-picture-maker}"
case "$REMOTE_DIR" in ""|/*|*..*|*" "*) echo "Bad REMOTE_DIR" >&2; exit 1 ;; esac
PORT=8099

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10
          -o ControlMaster=auto -o "ControlPath=$HOME/.ssh/cm-picture-maker-%C"
          -o ControlPersist=120)

on_pi() {
  if [ "$DRY" = 1 ]; then
    printf '    [dry run] would run on the Pi, with arguments: %s\n' "$*"
    sed 's/^/      | /'
    return 0
  fi
  ssh "${SSH_OPTS[@]}" "$PI_SSH" bash -s -- "$@"
}

printf '==> Step 1: Find the backup on the Pi (read only)\n'
on_pi "$REMOTE_DIR" "$NAME" <<'PI' || { echo "ROLLBACK STOPPED: no usable backup found." >&2; exit 1; }
# The ~/ in messages below is text for the reader, not a path.
# shellcheck disable=SC2088
set -euo pipefail
name="${2:-}"
if [ -z "$name" ]; then
  [ -f "$HOME/.picture-maker-last-backup" ] || { echo "No record of a last backup (~/.picture-maker-last-backup)."; exit 1; }
  name="$(cat "$HOME/.picture-maker-last-backup")"
fi
B="$HOME/$name"
[ -f "$B/BACKUP_INFO" ] || { echo "~/$name is missing or has no BACKUP_INFO."; exit 1; }
echo "backup to restore: ~/$name"
sed 's/^/  /' "$B/BACKUP_INFO"
PI

if [ "$DRY" = 0 ] && [ "$YES" = 0 ]; then
  printf '\nRestore this backup and replace the current picture-maker? Type yes to continue: '
  read -r answer < /dev/tty
  [ "$answer" = yes ] || { echo "Nothing changed."; exit 0; }
fi

printf '\n==> Step 2: Stop picture-maker, restore the backup, restart the old version if it was running\n'
on_pi "$REMOTE_DIR" "$NAME" "$PORT" <<'PI' || { echo "ROLLBACK FAILED partway; see the messages above." >&2; exit 1; }
set -euo pipefail
D="$HOME/$1"; PORT="$3"
name="${2:-}"
[ -n "$name" ] || name="$(cat "$HOME/.picture-maker-last-backup")"
B="$HOME/$name"
backup_tag="$(sed -n 's/^backup_tag=//p' "$B/BACKUP_INFO")"
was_running="$(sed -n 's/^was_running=//p' "$B/BACKUP_INFO")"

if docker ps -a --format '{{.Names}}' | grep -qx picture-maker; then
  docker stop picture-maker >/dev/null
  docker rm picture-maker >/dev/null
  echo "stopped and removed the picture-maker container"
else
  echo "no picture-maker container was present"
fi

if [ -d "$D" ]; then
  aside="$HOME/$(date +%F)_picture-maker-rolled-back-$(date +%H%M%S)"
  mv "$D" "$aside"
  echo "current folder kept at ~/$(basename "$aside")"
fi
cp -a "$B" "$D"
rm -f "$D/BACKUP_INFO"
echo "restored ~/$1 from ~/$name"

if [ -n "$backup_tag" ]; then
  docker tag "$backup_tag" picture-maker:local
  echo "image picture-maker:local is the previous one again ($backup_tag)"
fi

if [ "$was_running" = yes ] && [ -f "$D/docker-compose.yml" ]; then
  cd "$D"
  docker compose up -d --no-build picture-maker
  python3 - "$PORT" <<'PY'
import sys, time, urllib.request
for _ in range(30):
    try:
        body = urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/health", timeout=10).read()
        if body.startswith(b"ok"):
            print("health:", body.decode().strip().replace("\n", " | ")); sys.exit(0)
    except Exception:
        pass
    time.sleep(2)
print("previous version started but /health did not answer"); sys.exit(1)
PY
else
  echo "picture-maker was not running before that deploy, so it stays off"
fi
PI

if [ "$DRY" = 1 ]; then
  printf '\nDry run finished. Nothing was changed and the Pi was not contacted.\n'
else
  printf '\nRollback finished.\n'
fi
