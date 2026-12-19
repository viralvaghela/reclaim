#!/usr/bin/env bash
# Restore testdata/main from the pristine testdata/backup (keeps file ages).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)/testdata"
if [[ ! -d "$root/backup" ]]; then
  echo "No backup yet: run scripts/make_testdata.py first." >&2
  exit 1
fi
if [[ -d "$root/main" ]]; then
  chmod -R u+w "$root/main"
  rm -rf "$root/main"
fi
cp -a "$root/backup" "$root/main"
# copying reads the backup, which bumps access times: put the intended ones back
if [[ -f "$root/times.json" ]]; then
  /usr/bin/python3 -I "$(dirname "$0")/restore_times.py" "$root/main" "$root/times.json"
fi
echo "testdata/main restored from backup ($(du -sh "$root/main" | cut -f1))."
