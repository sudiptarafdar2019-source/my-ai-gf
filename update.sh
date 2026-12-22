#!/bin/bash
# Gets the newest Tara from GitHub. If anything fails, the old version and her memory are put back.
set -euo pipefail
main() {
DIR=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); tara="$DIR/bin/tara"; cd "$DIR"
say() { echo; echo ">> $*"; }
[ "$(id -u)" = 0 ] || { echo "Please run it as root:  sudo tara update"; exit 1; }
old=$(git rev-parse HEAD); stamp=$(date +%Y%m%d-%H%M%S)
if ! git diff --quiet HEAD; then
  git diff HEAD > "data/my-edits-$stamp.patch"; git stash -q
  say "You had edited some files. Your edits are saved in data/my-edits-$stamp.patch"
fi
say "Getting the newest version"
git pull -q --ff-only || { echo "GitHub couldn't be reached or the history differs. Nothing was changed."; exit 1; }
new=$(git rev-parse HEAD)
[ "$old" = "$new" ] && echo "The code is already the newest. Rebuilding anyway." || git --no-pager log --oneline "$old..$new"

docker tag tara:current tara:previous
say "Building"
docker build -q -t tara:new --build-arg VERSION="$(git rev-parse --short HEAD)" . >/dev/null || { git reset -q --hard "$old"; echo "The new version didn't build. The old one is still running."; exit 1; }

say "Saving her memory, then upgrading the database"
docker stop tara >/dev/null 2>&1 || true
save="data/before-update-$stamp.db"
docker run --rm --user 10077 -v "$DIR/data:/app/data:Z" tara:previous python -c "
import sqlite3; a=sqlite3.connect('/app/data/tara.db'); b=sqlite3.connect('/app/$save'); a.backup(b); b.close()"
undo() {
  echo; echo "!! $1 Putting the old version and her memory back."
  docker logs --tail 15 tara 2>&1 | tail -15 || true
  docker rm -f tara >/dev/null 2>&1 || true
  rm -f data/tara.db-wal data/tara.db-shm; cp -p "$save" data/tara.db
  git reset -q --hard "$old"; docker tag tara:previous tara:current
  "$tara" start || echo "The old version didn't start either. Paste the output of  tara logs  to Claude."
  exit 1
}
docker run --rm -v "$DIR/data:/app/data:Z" tara:new python -m tara migrate || undo "The database upgrade failed."
docker tag tara:new tara:current
"$tara" start || undo "The new version didn't start."
docker rmi tara:new >/dev/null 2>&1 || true
ls -1t data/before-update-*.db | tail -n +6 | xargs -r rm -f
say "Tara is updated. Her memory and your keys are unchanged."
}
main "$@"
