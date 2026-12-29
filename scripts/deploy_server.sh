#!/usr/bin/env bash
# Update the API on the server, check it, and go back to the previous version if a check fails.
# Run it on the server:
#   bash ~/SeoulMate/scripts/deploy_server.sh              update to the newest main
#   bash ~/SeoulMate/scripts/deploy_server.sh --migrate    the same, and run waiting migrations first
#   bash ~/SeoulMate/scripts/deploy_server.sh --rollback   back to the version before the last update
#   bash ~/SeoulMate/scripts/deploy_server.sh --status     what runs now, and what would change
# Migrations are never undone, so a new one must also work with the previous code (only add things).
set -euo pipefail

REPO=${SEOULMATE_DIR:-$HOME/SeoulMate}
API=${SEOULMATE_LOCAL_API:-http://127.0.0.1:8001}
RESTART=${SEOULMATE_RESTART_CMD:-sudo systemctl restart seoulmate-api}
# Loading the search model takes one to two minutes.
WAIT_SECONDS=${SEOULMATE_DEPLOY_WAIT:-300}
# deploy_index_to_vm.sh takes the same lock: a catalog release restarts the API too.
LOCK=${SEOULMATE_DEPLOY_LOCK:-$HOME/.seoulmate-deploy.lock}
PYTHON=.venv/bin/python
PACKAGES=backend/requirements-server.txt
PREVIOUS=backend/runtime_data/deploy_previous

# "|| true": when the SSH connection drops, there is no screen left to write to, but the update must finish.
say() { echo "$*" 2>/dev/null || true; }
stop() { say "STOPPED: $*"; exit 1; }
short() { git log -1 --format='%h %s' "$1" 2>/dev/null || echo "$1"; }

running_commit() {
  curl -fsS -m 10 "$API/health" 2>/dev/null | "$PYTHON" -c 'import json, sys; print(json.load(sys.stdin).get("commit") or "")' 2>/dev/null || true
}

packages_changed() { ! git diff --quiet "$1" "$2" -- "$PACKAGES"; }

# Move the code to commit $1, coming from $2, with the packages it needs. No restart yet.
switch_to() {
  git reset -q --keep "$1" || return 1
  if packages_changed "$2" "$1"; then
    say "The package list changed: installing..."
    "$PYTHON" -m pip install -q -r "$PACKAGES" || return 1
  fi
}

# Everything that can be checked while the old version still answers.
check_before_restart() {
  "$PYTHON" -m compileall -q backend/*.py backend/database || return 1
  (cd backend && "../$PYTHON" -c "import community, list_extras, user_library, wrapped") || return 1
}

database_is_current() { "$PYTHON" -m alembic current 2>/dev/null | grep -q '(head)'; }

# Wait until commit $1 answers, then try one search.
healthy() {
  local deadline=$((SECONDS + WAIT_SECONDS)) code
  while true; do
    [ "$(running_commit)" = "$1" ] && break
    # Versions from before /health existed: the start page is all there is to check.
    code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$API/health" 2>/dev/null || true)
    if [ "$code" = 404 ] && curl -fsS -m 10 -o /dev/null "$API/" 2>/dev/null; then break; fi
    [ $SECONDS -lt $deadline ] || { say "The API did not answer with the right version within $WAIT_SECONDS seconds."; return 1; }
    sleep "${SEOULMATE_DEPLOY_POLL:-3}"
  done
  curl -fsS -m 30 "$API/recommend?title=Goblin&top_n=3" 2>/dev/null \
    | "$PYTHON" -c 'import json, sys; sys.exit(not json.load(sys.stdin)["recommendations"])' 2>/dev/null \
    || { say "The test search failed."; return 1; }
}

go_back() {  # from commit $1 to commit $2
  say "Going back to $(short "$2")..."
  switch_to "$2" "$1" || stop "could not go back. The code is at $(short HEAD); look at 'git status'."
  $RESTART || stop "went back to $(short "$2"), but the restart failed. See: journalctl -u seoulmate-api -n 50"
  if healthy "$2"; then
    stop "the update failed and the previous version is running again: $(short "$2")"
  fi
  stop "the previous version does not pass the checks either, so the cause may be the database or the server itself. See: journalctl -u seoulmate-api -n 50"
}

main() {
  local migrate=0 mode=update
  for option in "$@"; do
    case $option in
      --migrate) migrate=1 ;;
      --rollback) mode=rollback ;;
      --status) mode=status ;;
      *) stop "unknown option $option" ;;
    esac
  done

  cd "$REPO"
  trap '' HUP  # a dropped SSH connection must not leave the update half done

  if [ $mode = status ]; then
    say "Code:     $(short HEAD)"
    say "Running:  $(short "$(running_commit)")"
    git fetch -q origin main
    say "Waiting:  $(git rev-list --count HEAD..origin/main) commits on main"
    git log --oneline HEAD..origin/main | head -20
    exit 0
  fi

  exec 9>"$LOCK"
  flock -w 60 9 || stop "another deploy or catalog release is running."

  local changed
  changed=$(git status --porcelain --untracked-files=no)
  [ -z "$changed" ] || stop "files were changed on the server. Look at them first (git diff):"$'\n'"$changed"

  local before target
  before=$(git rev-parse HEAD)
  if [ $mode = rollback ]; then
    [ -s "$PREVIOUS" ] || stop "no earlier version is saved: nothing was deployed with this script yet."
    target=$(cat "$PREVIOUS")
  else
    git fetch -q origin main
    target=$(git rev-parse origin/main)
    git merge-base --is-ancestor "$before" "$target" || stop "the server has commits that are not on main."
  fi
  if [ "$target" = "$before" ] && [ "$(running_commit)" = "$target" ]; then
    say "Already running the newest version: $(short "$target")"
    exit 0
  fi

  say "From: $(short "$before")"
  say "To:   $(short "$target")"
  # Nothing was restarted yet, so when one of these fails, only the files have to go back.
  if ! switch_to "$target" "$before" || ! check_before_restart; then
    switch_to "$before" "$target" || stop "could not restore the files; look at 'git status'."
    stop "the new version did not pass the checks. Nothing was restarted; the old version keeps running."
  fi
  if [ $mode = update ] && ! database_is_current; then
    if [ $migrate = 0 ]; then
      switch_to "$before" "$target" || stop "could not restore the files; look at 'git status'."
      stop "this update has a database migration (or the database can't be reached). Nothing was changed. When a fresh backup exists, run it again with --migrate."
    fi
    say "Running the migrations..."
    if ! "$PYTHON" -m alembic upgrade head; then
      switch_to "$before" "$target" || stop "could not restore the files; look at 'git status'."
      stop "the migration failed and PostgreSQL undid it. Nothing was restarted; the old version keeps running."
    fi
  fi

  say "Restarting (search is offline for one to two minutes)..."
  $RESTART || go_back "$target" "$before"
  healthy "$target" || go_back "$target" "$before"

  if [ "$target" != "$before" ]; then
    mkdir -p "$(dirname "$PREVIOUS")"
    echo "$before" > "$PREVIOUS"
  fi
  say "Done. Running: $(short "$target")"
  [ "$target" = "$before" ] || say "To undo: bash scripts/deploy_server.sh --rollback"
}

# In a function, so bash has read the whole script before the update replaces this file.
main "$@"
exit
