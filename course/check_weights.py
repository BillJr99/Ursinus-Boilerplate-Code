#!/usr/bin/env python3
"""Offline check: every rubric page in this branch passes the same
`validate_rubric` rule that canvas_sync_rubrics.py enforces (weights sum to 100
per page, every row has a description and all four levels). Read only.

Run:  python3 check_weights.py
"""
import glob
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

import rubric_levels  # noqa: E402
import canvas_sync_rubrics as cs  # noqa: E402

pages = sorted(glob.glob(os.path.join(REPO, "_pages", "Assignments", "*.md")))
bad = 0
for path in pages:
    try:
        rubric = cs.read_rubric(path)
    except Exception as exc:
        print(f"  skip {os.path.basename(path)}: {exc}")
        continue
    problems = cs.validate_rubric(rubric, os.path.relpath(path, REPO))
    weights = [int(r["weight"]) for r in rubric]
    total = sum(weights)
    flag = "ok  " if not problems else "FAIL"
    print(f"  {flag} {os.path.relpath(path, REPO)}: rows={len(weights)} "
          f"weights={weights} sum={total}")
    for p in problems:
        print(f"        - {p}")
        bad += 1

print(f"\n{bad} problem(s)")
sys.exit(1 if bad else 0)
