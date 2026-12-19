#!/usr/bin/env python3
"""Re-apply the access/modification times saved by make_testdata.py (deepest first)."""
import json
import os
import sys

root, manifest = sys.argv[1], sys.argv[2]
times = json.load(open(manifest))
for rel in sorted(times, key=lambda r: -r.count(os.sep)):
    p = os.path.join(root, rel)
    if os.path.lexists(p):
        os.utime(p, tuple(times[rel]), follow_symlinks=False)
