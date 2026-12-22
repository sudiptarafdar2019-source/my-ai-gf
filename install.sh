#!/bin/bash
# Installs Tara on a Linux server, in her own folder, separate from everything else on it.
#   curl -fsSL https://raw.githubusercontent.com/sudiptarafdar2019-source/my-ai-gf/main/install.sh | sudo bash
# Look first, change nothing:  ... | sudo bash -s -- --check
# Safe to run again: keys and memory are kept.
set -euo pipefail
main() {
REPO=${TARA_REPO:-https://github.com/sudiptarafdar2019-source/my-ai-gf.git}
DIR=${TARA_DIR:-/opt/tara}
say() { echo; echo ">> $*"; }
stop() { echo; echo "STOPPED: $*"; exit 1; }
[ "$(id -u)" = 0 ] || stop "please run it as root (add sudo in front of bash)."

# ---- look at the server
. /etc/os-release 2>/dev/null || true
free_mb=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
disk_mb=$(df -Pm /var/lib | awk 'NR==2{print $4}')
used() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null || ss -Hltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]$1\$"; }
say "This server"
echo "System:       ${PRETTY_NAME:-unknown}, $(uname -m)"
echo "Free memory:  ${free_mb} MB      Free disk: ${disk_mb} MB"
echo "Docker:       $(docker version -f '{{.Server.Version}}' 2>/dev/null || echo 'not running')"
echo "Containers:"; docker ps --format '  {{.Names}}  {{.Image}}  {{.Ports}}' 2>/dev/null || true
for p in 80 443 5678 8443; do echo "Port $p:  $(used $p && echo 'in use' || echo free)"; done
if [ "${1:-}" = --check ]; then echo; echo "Nothing was changed. This is safe to paste to Claude."; exit 0; fi

[ "$free_mb" -ge 400 ] || stop "less than 400 MB of memory is free, so Tara could slow your other apps down. Nothing was changed."
[ "$disk_mb" -ge 2500 ] || stop "Tara needs about 2.5 GB of free disk. Nothing was changed."
docker info >/dev/null 2>&1 || stop "Docker isn't running here. Install or start it first: https://docs.docker.com/engine/install/  Nothing was changed."
if docker inspect --type container tara >/dev/null 2>&1 && [ ! -d "$DIR" ]; then stop "another container is already called 'tara'. Nothing was changed."; fi
for tool in git curl; do
  command -v $tool >/dev/null && continue
  say "Installing $tool"
  if command -v dnf >/dev/null; then dnf install -y -q $tool; elif command -v apt-get >/dev/null; then apt-get update -qq && apt-get install -y -qq $tool; else stop "please install $tool."; fi
done

# ---- the code, in its own folder
say "Getting Tara into $DIR"
if [ -d "$DIR/.git" ] && [ -f "$DIR/install.sh" ]; then
  git -C "$DIR" pull -q --ff-only || stop "files in $DIR were edited by hand. Run:  tara update"
else
  mkdir -p "$DIR"; git -C "$DIR" init -q -b main
  git -C "$DIR" remote add origin "$REPO" 2>/dev/null || git -C "$DIR" remote set-url origin "$REPO"
  git -C "$DIR" fetch -q origin main || stop "the code couldn't be downloaded from GitHub."
  git -C "$DIR" checkout -q -f -B main --track origin/main           # an older Tara's data folder stays where it is
fi
mkdir -p "$DIR/data" "$DIR/caddy"; chown -R 10077:10077 "$DIR/data"; chmod 700 "$DIR/data"
chmod 755 "$DIR/bin/tara"; ln -sf "$DIR/bin/tara" "${TARA_BIN:-/usr/local/bin}/tara"
tara="$DIR/bin/tara"

say "Building her container (2 to 5 minutes the first time)"
docker build -q -t tara:current --build-arg VERSION="$(git -C "$DIR" rev-parse --short HEAD)" "$DIR" >/dev/null

# ---- how you will open her
if [ ! -f "$DIR/server.conf" ]; then
  ip=${TARA_IP:-$(curl -4fsS -m 8 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')}
  if [ -n "${TARA_DOMAIN:-}" ]; then WEB=https HOST=$TARA_DOMAIN
  elif ! used 80 && ! used 443; then WEB=https HOST=${ip//./-}.sslip.io       # a free name that points to this server, so https works
  else WEB=direct HOST=$ip; fi
  PORT=8443; while used $PORT; do PORT=$((PORT+1)); done
  LOCAL=8088; while used $LOCAL; do LOCAL=$((LOCAL+1)); done
  printf 'WEB=%s\nHOST=%s\nPORT=%s\nLOCAL=%s\nIP=%s\n' "$WEB" "$HOST" "$PORT" "$LOCAL" "$ip" > "$DIR/server.conf"
fi
. "$DIR/server.conf"
set_url() {
  local f="$DIR/data/.env"; touch "$f"; sed -i '/^PUBLIC_URL=/d' "$f"
  [ "$WEB" = https ] && echo "PUBLIC_URL=https://$HOST" >> "$f" || echo "PUBLIC_URL=https://$HOST:$PORT" >> "$f"
  chown 10077:10077 "$f"; chmod 600 "$f"
}
set_url

# ---- database, keys, start
say "Creating or upgrading her database"
if [ -f "$DIR/data/tara.db" ]; then
  docker stop tara >/dev/null 2>&1 || true
  docker run --rm -v "$DIR/data:/app/data:Z" tara:current python -c "
import sqlite3; a=sqlite3.connect('/app/data/tara.db'); b=sqlite3.connect('/app/data/before-install-$(date +%Y%m%d-%H%M%S).db'); a.backup(b); b.close()"
fi
docker run --rm -v "$DIR/data:/app/data:Z" tara:current python -m tara migrate
say "Your keys"
"$tara" setup --missing || stop "she is installed but not set up yet. Run:  tara setup"

if [ "$WEB" = https ]; then
  say "Getting a free https certificate for $HOST"
  ok=; for _ in $(seq 1 "${TARA_HTTPS_WAIT:-45}"); do curl -fsS -m 4 "https://$HOST/health" >/dev/null 2>&1 && { ok=1; break; }; sleep 2; done
  if [ -z "$ok" ]; then
    echo "That didn't work, probably because ports 80 and 443 are closed in Bluehost's firewall. Using https with a private certificate instead."
    HOST=$IP WEB=direct; sed -i "s/^WEB=.*/WEB=direct/; s/^HOST=.*/HOST=$IP/" "$DIR/server.conf"; set_url; rm -f "$DIR/data/https.crt" "$DIR/data/https.key"
    "$tara" restart >/dev/null
  fi
fi
say "Done"
"$tara" status
if [ "$WEB" = direct ]; then echo "Your browser will warn about the certificate once. That is expected: choose Advanced, then continue."; fi
grep -q '^TG_API_ID=.' "$DIR/data/.env" || echo "For chat and calls on Telegram, make her an account there, then run:  tara telegram"
echo "All commands:  tara"
}
main "$@"
