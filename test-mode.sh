#!/usr/bin/env bash
# Open Reclaim in TEST MODE on fake data. Your real files are never touched.
#
#   ./test-mode.sh          fresh copy of the fake home, then open the app
#   ./test-mode.sh --keep   open the app without resetting (keep what you cleaned last time)
#   ./test-mode.sh --new    rebuild the fake data from scratch, then open the app
#
# The fake home is testdata/main. testdata/backup is the master copy it's reset from.
set -euo pipefail
cd "$(dirname "$0")"
PY=/usr/bin/python3   # the system Python: it has GTK, WebKit and GdkPixbuf

mode="${1:-}"
case "$mode" in
  ""|--keep|--new) ;;
  -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
  *) echo "unknown option: $mode (use --keep, --new or --help)" >&2; exit 2 ;;
esac

if [[ "$mode" == "--new" || ! -d testdata/backup ]]; then
  echo "Building fake test data…"
  "$PY" scripts/make_testdata.py --force
elif [[ "$mode" != "--keep" || ! -d testdata/main ]]; then
  scripts/reset_testdata.sh
fi

echo "Opening Reclaim in test mode on $(pwd)/testdata/main"
exec bin/reclaim --home testdata/main
