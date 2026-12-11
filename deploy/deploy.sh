#!/usr/bin/env bash
# deploy.sh: put picture-maker on the Pi and start it. Run on the Mac.
#
#   deploy/deploy.sh             do it
#   deploy/deploy.sh --dry-run   print every step, change nothing, connect to nothing
#
# The Pi's SSH name comes from deploy/hosts.local (untracked).
# The Home Assistant URL and token stay on the Pi in ~/picture-maker/.env,
# which you create yourself. This script never sends or prints the token.
#
# Steps:
#   1  local checks
#   2  checks on the Pi (read only): Docker, .env, port
#   3  dated backup of what is about to be replaced
#   4  copy the new files to a staging folder on the Pi
#   5  validate the compose file
#   6  build a "candidate" image
#   7  run the unit tests inside the candidate image
#   8  check config.yaml and render a test PNG (size, mode)
#   9  prove the Home Assistant address resolves inside a container
#  10  switch over and start ONLY the picture-maker container
#  11  check /health and /kindle.png
#
# Written for the Mac's built-in bash 3.2.
set -euo pipefail

DRY=0
usage() { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; }
for arg in "$@"; do
  case "$arg" in
    -n|--dry-run) DRY=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; usage >&2; exit 64 ;;
  esac
done

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
PM="$ROOT/picture-maker"
HOSTS="$HERE/hosts.local"
PORT=8099
TODAY="$(date +%F)"
FILES=(app Dockerfile docker-compose.yml requirements.txt .dockerignore
       tests reference config.example.yaml config.yaml)
STEP=0
STARTED_CHANGES=0

say()  { STEP=$((STEP + 1)); printf '\n==> Step %d: %s\n' "$STEP" "$*"; }
note() { printf '    %s\n' "$*"; }
fail() {
  printf '\nDEPLOY STOPPED at step %d: %s\n' "$STEP" "$*" >&2
  if [ "$STARTED_CHANGES" = 1 ]; then
    printf 'A backup was made first. To undo, run: deploy/rollback.sh\n' >&2
  fi
  exit 1
}

# ---------------------------------------------------------------- step 1
say "Local checks"
[ -f "$HOSTS" ] || fail "deploy/hosts.local not found. Copy deploy/hosts.local.example to deploy/hosts.local and put the Pi's SSH name in it."
# shellcheck source=/dev/null
. "$HOSTS"
[ -n "${PI_SSH:-}" ] || fail "PI_SSH is empty in deploy/hosts.local"
REMOTE_DIR="${REMOTE_DIR:-picture-maker}"     # folder in the Pi user's home
case "$REMOTE_DIR" in
  ""|/*|*..*|*" "*) fail "REMOTE_DIR must be a plain folder name in the Pi user's home" ;;
esac
for f in "${FILES[@]}"; do
  [ -e "$PM/$f" ] || fail "missing picture-maker/$f"
done
grep -q '^readings:' "$PM/config.yaml" || fail "picture-maker/config.yaml does not look like a config (no readings: section)"
note "SSH name from deploy/hosts.local, Pi folder ~/$REMOTE_DIR, port $PORT"
[ "$DRY" = 1 ] && note "DRY RUN: nothing below is run, and the Pi is not contacted."

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10
          -o ControlMaster=auto -o "ControlPath=$HOME/.ssh/cm-picture-maker-%C"
          -o ControlPersist=120)

# Run a bash script (read from stdin) on the Pi. Arguments go to the script.
on_pi() {
  if [ "$DRY" = 1 ]; then
    note "[dry run] would run on the Pi, with arguments: $*"
    sed 's/^/      | /'
    return 0
  fi
  ssh "${SSH_OPTS[@]}" "$PI_SSH" bash -s -- "$@"
}

# ---------------------------------------------------------------- step 2
say "Checks on the Pi (read only): Docker, .env, port $PORT"
on_pi "$REMOTE_DIR" "$PORT" <<'PI' || fail "a check on the Pi failed (see the message above)"
# The ~/ in messages below is text for the reader, not a path.
# shellcheck disable=SC2088
set -euo pipefail
D="$HOME/$1"; PORT="$2"
command -v docker >/dev/null || { echo "Docker is not installed on the Pi."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "docker compose is not available on the Pi."; exit 1; }
docker ps >/dev/null 2>&1 || { echo "This user cannot run docker commands."; exit 1; }
[ -f "$D/.env" ] || { echo "Missing ~/$1/.env on the Pi. Create it first (see README, 'First time on the Pi')."; exit 1; }
grep -q '^HA_URL=..*' "$D/.env"   || { echo "~/$1/.env has no HA_URL= line."; exit 1; }
grep -q '^HA_TOKEN=..*' "$D/.env" || { echo "~/$1/.env has no HA_TOKEN= line."; exit 1; }
if grep -q '^HA_TOKEN=PASTE_TOKEN_HERE' "$D/.env"; then
  echo "~/$1/.env still holds the placeholder token. Paste the real token first."; exit 1
fi
perm="$(stat -c %a "$D/.env")"
[ "$perm" = 600 ] || echo "WARNING: ~/$1/.env permissions are $perm; run: chmod 600 ~/$1/.env"
echo ".env present, token is not the placeholder (token not shown)"
if ss -ltnH "sport = :$PORT" | grep -q .; then
  owner="$(docker ps --filter "publish=$PORT" --format '{{.Names}}')"
  [ "$owner" = picture-maker ] || { echo "Port $PORT is in use by ${owner:-something that is not a container}."; exit 1; }
  echo "port $PORT is used by the current picture-maker (will be replaced)"
else
  echo "port $PORT is free"
fi
for c in whisper piper; do
  if docker ps --format '{{.Names}}' | grep -qx "$c"; then echo "$c is running and will not be touched"; fi
done
PI

# ---------------------------------------------------------------- step 3
say "Dated backup of what is about to be replaced"
STARTED_CHANGES=1
on_pi "$REMOTE_DIR" "$TODAY" <<'PI' || fail "backup failed"
set -euo pipefail
D="$HOME/$1"; TODAY="$2"
name="${TODAY}_picture-maker"; n=2
while [ -e "$HOME/$name" ]; do name="${TODAY}_picture-maker-$n"; n=$((n + 1)); done
B="$HOME/$name"
cp -a "$D" "$B"                  # includes .env, permissions kept
chmod 700 "$B"
img="$(docker image inspect -f '{{.Id}}' picture-maker:local 2>/dev/null || true)"
tag=""
if [ -n "$img" ]; then
  tag="picture-maker:backup-$name"
  docker tag picture-maker:local "$tag"
fi
running=no
if docker ps --format '{{.Names}}' | grep -qx picture-maker; then running=yes; fi
{
  echo "created=$(date -Is)"
  echo "image_id=$img"
  echo "backup_tag=$tag"
  echo "was_running=$running"
} > "$B/BACKUP_INFO"
echo "$name" > "$HOME/.picture-maker-last-backup"
echo "backup folder: ~/$name"
echo "previous image saved as: ${tag:-none (first deploy)}"
echo "picture-maker was running: $running"
PI

# ---------------------------------------------------------------- step 4
say "Copy the new files to a staging folder on the Pi (~/$REMOTE_DIR.new)"
on_pi "$REMOTE_DIR" <<'PI' || fail "could not make the staging folder"
set -euo pipefail
N="$HOME/$1.new"
rm -rf "$N"
mkdir -p "$N"
cp -p "$HOME/$1/.env" "$N/.env"   # the Pi's own .env, never sent from the Mac
PI
if [ "$DRY" = 1 ]; then
  note "[dry run] would copy from picture-maker/: ${FILES[*]}"
  note "[dry run] (as a tar stream over SSH, without Mac metadata files)"
else
  # REMOTE_DIR was checked in step 1, so expanding it here on the Mac is intended.
  # shellcheck disable=SC2029
  COPYFILE_DISABLE=1 tar --no-mac-metadata --no-xattrs \
      --exclude '__pycache__' --exclude '.DS_Store' --exclude '._*' \
      -C "$PM" -czf - "${FILES[@]}" \
    | ssh "${SSH_OPTS[@]}" "$PI_SSH" "tar -xzf - -C \"\$HOME/$REMOTE_DIR.new\"" \
    || fail "copying files failed"
  note "files copied"
fi

# ---------------------------------------------------------------- step 5
say "Validate the compose file"
on_pi "$REMOTE_DIR" <<'PI' || fail "docker compose config found a problem"
set -euo pipefail
cd "$HOME/$1.new"
PICTURE_MAKER_TAG=candidate docker compose config -q
echo "compose file is valid"
PI

# ---------------------------------------------------------------- step 6
say "Build the candidate image"
on_pi "$REMOTE_DIR" <<'PI' || fail "image build failed"
set -euo pipefail
cd "$HOME/$1.new"
docker build -q -t picture-maker:candidate . >/dev/null
echo "built picture-maker:candidate"
PI

# ---------------------------------------------------------------- step 7
say "Run the unit tests inside the candidate image (fake Home Assistant only)"
on_pi "$REMOTE_DIR" <<'PI' || fail "unit tests failed inside the candidate image"
set -euo pipefail
N="$HOME/$1.new"
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true \
  -v "$N/tests:/app/tests:ro" -v "$N/reference:/app/reference:ro" \
  -v "$N/config.example.yaml:/app/config.example.yaml:ro" \
  picture-maker:candidate python -m unittest discover -s tests -t . 2>&1 | tail -4
test "${PIPESTATUS[0]}" -eq 0
PI

# ---------------------------------------------------------------- step 8
say "Check config.yaml and render a test PNG (size and mode)"
on_pi "$REMOTE_DIR" <<'PI' || fail "config.yaml or the test render failed"
set -euo pipefail
N="$HOME/$1.new"
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  -v "$N/config.yaml:/config/config.yaml:ro" picture-maker:candidate python -c '
import io
from PIL import Image
from app import config, draw
c = config.load("/config/config.yaml")
img, lay = draw.render("12:00", "PM", "Wednesday, September 30", "100°F", "-10°F")
png = draw.to_png(img)
w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
mode = Image.open(io.BytesIO(png)).mode
assert (w, h, png[24], png[25], png[28]) == (758, 1024, 8, 0, 0), (w, h)
assert mode == "L", mode
print(f"config OK (port {c.port}, {c.sunroom.entity_id}, {c.outside.entity_id})")
print(f"test PNG OK: {w}x{h}, mode {mode}, 8-bit, not interlaced")
'
PI

# ---------------------------------------------------------------- step 9
say "Prove the Home Assistant address in the Pi's .env resolves inside a container"
on_pi "$REMOTE_DIR" <<'PI' || fail "the Home Assistant address in ~/$REMOTE_DIR/.env does not resolve inside a container on the Pi. This is common for .local names. Fix: on the Pi, edit ~/$REMOTE_DIR/.env and set HA_URL to http://<Home Assistant IP address>:8123, then run deploy again. The running display (if any) was not changed."
set -euo pipefail
cd "$HOME/$1.new"
# Same network and env_file as the real service, in a throwaway container.
PICTURE_MAKER_TAG=candidate docker compose run --rm --no-deps -T \
  --entrypoint python picture-maker -c '
import os, socket, sys, urllib.parse
u = urllib.parse.urlsplit(os.environ.get("HA_URL", ""))
if not u.hostname:
    print("HA_URL in .env has no host name"); sys.exit(1)
try:
    socket.getaddrinfo(u.hostname, u.port or 8123)
except Exception as e:
    print(f"{u.hostname!r} does NOT resolve inside the container ({type(e).__name__})"); sys.exit(1)
print(f"{u.hostname!r} resolves inside the container")
'
PI

# ---------------------------------------------------------------- step 10
say "Switch over and start ONLY the picture-maker container"
on_pi "$REMOTE_DIR" <<'PI' || fail "starting the new container failed"
set -euo pipefail
D="$HOME/$1"; N="$HOME/$1.new"
rm -rf "$D.replaced"
if [ -d "$D" ]; then mv "$D" "$D.replaced"; fi
mv "$N" "$D"
docker tag picture-maker:candidate picture-maker:local
cd "$D"
docker compose up -d --no-build --force-recreate picture-maker
PI

# ---------------------------------------------------------------- step 11
say "Check /health and /kindle.png on the Pi"
on_pi "$REMOTE_DIR" "$PORT" <<'PI' || fail "the new container did not pass its health check"
set -euo pipefail
PORT="$2"
python3 - "$PORT" <<'PY'
import sys, time, urllib.request
base = f"http://127.0.0.1:{sys.argv[1]}"
body = b""
for _ in range(30):
    try:
        body = urllib.request.urlopen(base + "/health", timeout=10).read()
        if body.startswith(b"ok"):
            break
    except Exception:
        pass
    time.sleep(2)
text = body.decode(errors="replace").strip()
print("health:", text.replace("\n", " | ") or "(no answer)")
if not body.startswith(b"ok"):
    sys.exit(1)
png = urllib.request.urlopen(base + "/kindle.png", timeout=15).read()
ihdr = (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big"), png[24], png[25], png[28])
print("kindle.png:", len(png), "bytes", "OK" if ihdr == (758, 1024, 8, 0, 0) else f"WRONG FORMAT {ihdr}")
if ihdr != (758, 1024, 8, 0, 0):
    sys.exit(1)
if "home_assistant: answered" not in text:
    print("WARNING: picture-maker is running, but Home Assistant is not answering. Check HA_URL and HA_TOKEN in .env.")
    sys.exit(2)
PY
rm -rf "$HOME/$1.replaced"
PI

if [ "$DRY" = 1 ]; then
  printf '\nDry run finished. Nothing was changed and the Pi was not contacted.\n'
else
  printf '\nDeploy finished. picture-maker is running on port %s.\n' "$PORT"
  printf 'To undo it, run: deploy/rollback.sh\n'
fi
