#!/usr/bin/env bash
# Keeps the launch plan (content/launch.yaml and content/launch/) unreadable in this public repository.
#   lock    packs the plan into content/plan.enc (AES-256, password = secret PLAN_PASSWORD) and takes the readable files out of git
#   unlock  opens it for this run only; the readable files are in .gitignore, so they are never saved back
# To change the plan: upload the new launch.yaml or pictures, then run "Lock the launch plan". A readable file always wins over the locked one.
set -euo pipefail
cd "$(dirname "$0")/.."
ENC=content/plan.enc
MODE="${1:-}"
crypt() { openssl enc -aes-256-cbc -md sha256 -pbkdf2 -iter 600000 -pass env:PLAN_PASSWORD "$@"; }
need() { if [ -z "${PLAN_PASSWORD:-}" ]; then echo "The secret PLAN_PASSWORD is missing"; exit 1; fi; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

unlock() {
  if [ ! -f "$ENC" ]; then echo "the plan is not locked"; return 0; fi
  need
  if ! crypt -d -in "$ENC" -out "$TMP/open.tgz" 2>/dev/null || ! gzip -t "$TMP/open.tgz" 2>/dev/null; then
    echo "The plan could not be opened: PLAN_PASSWORD is not the password it was locked with"; exit 1
  fi
  tar -xzf "$TMP/open.tgz" -C content --skip-old-files
  test -s content/launch.yaml
  echo "plan opened for this run"
}

case "$MODE" in
  unlock) unlock ;;
  lock)
    need; unlock
    tar -czf "$TMP/plan.tgz" -C content launch.yaml launch
    crypt -salt -in "$TMP/plan.tgz" -out "$TMP/plan.enc"
    crypt -d -in "$TMP/plan.enc" -out "$TMP/check.tgz"
    cmp "$TMP/plan.tgz" "$TMP/check.tgz"               # opens again, byte for byte, before anything readable is taken away
    mkdir "$TMP/check"; tar -xzf "$TMP/check.tgz" -C "$TMP/check"
    cmp content/launch.yaml "$TMP/check/launch.yaml"; diff -r content/launch "$TMP/check/launch"
    mv "$TMP/plan.enc" "$ENC"
    git rm -r -q --cached --ignore-unmatch content/launch.yaml content/launch
    echo "plan locked and checked" ;;
  *) echo "use: plan.sh lock | unlock"; exit 2 ;;
esac
