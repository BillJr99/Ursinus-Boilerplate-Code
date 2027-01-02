#!/usr/bin/env python3
"""Source check: a page that names a part, build step or model of another page.

Usage:
    python3 course/part_names_check.py [--root DIR]

A markdown link names another page when the words just before it (or its label)
say "Part N of", "Build Step N" or "Model N". The linked page is read, and the
check fails when no heading on it carries that part, step or model number.

Only links that resolve to a markdown file inside the scanned _pages tree are
checked. Liquid links, Jekyll permalinks and outside sites cannot be resolved
offline, so they are skipped rather than guessed at. Text inside code fences is
ignored, both for links and for headings.

Exit status is 1 when a reference has no matching heading, 0 when none does.
"""
import argparse
import os
import re
import sys

PAGES = "_pages"
LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
BEFORE = re.compile(r"\b(Part|Build Step|Model)\s+([0-9]+|[IVXLCivxlc]+)\s+of\s*$", re.I)
IN_LABEL = re.compile(r"^\s*(Part|Build Step|Model)\s+([0-9]+|[IVXLCivxlc]+)\b")
RAW_FILE = re.compile(r"raw\.githubusercontent\.com/[^/]+/[^/]+/[^/]+/(.+)$")
SITE = re.compile(r"https?://www\.billmongan\.com/([^/]+)/(.*)$")
VIEWER = re.compile(r"https?://www\.billmongan\.com/LiaScript/\?\s*(.+)$")
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7,
         "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12, "XIII": 13,
         "XIV": 14, "XV": 15}


def outside_fences(text):
    """Yield (line number, line) for lines that are not inside a code fence."""
    lines = []
    fenced = False
    for number, line in enumerate(text.split("\n"), 1):
        if line.strip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced:
            lines.append((number, line))
    return lines


def number(token):
    token = token.strip().upper()
    if token.isdigit():
        return int(token)
    return ROMAN.get(token)


def headings(path):
    """Markdown ATX headings of a file, as (line number, text) pairs."""
    found = []
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return found
    for line_number, line in outside_fences(text):
        match = re.match(r"^\s{0,3}#{1,6}\s+(.*)$", line)
        if match:
            found.append((line_number, match.group(1).strip()))
    return found


def has_heading(page_headings, kind, value):
    pattern = re.compile(r"^(" + kind + r")\s+([0-9]+|[IVXLCivxlc]+)\b", re.I)
    for _, text in page_headings:
        match = pattern.match(text)
        if match and number(match.group(2)) == value:
            return True
    return False


def resolve(root, source, target):
    """Map a link target to a file in the scanned tree, or None."""
    target = target.strip().split("#")[0]
    if not target or "{{" in target or "{%" in target:
        return None
    viewer = VIEWER.match(target)
    if viewer:
        target = viewer.group(1)
    raw = RAW_FILE.search(target)
    if raw:
        path = os.path.join(root, raw.group(1))
        return path if os.path.isfile(path) else None
    if target.startswith("http"):
        site = SITE.match(target)
        if not site:
            return None
        rel = site.group(2)
        for candidate in (rel, rel + ".md", os.path.join(rel, "index.md")):
            path = os.path.join(root, candidate)
            if os.path.isfile(path):
                return path
        return None
    base = os.path.dirname(source)
    for candidate in (target, target + ".md", os.path.join(target, "index.md")):
        path = os.path.normpath(os.path.join(base, candidate))
        if os.path.isfile(path):
            return path
    return None


def page_files(root):
    base = os.path.join(root, PAGES)
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.endswith(".md"):
                yield os.path.join(folder, name)


def check(root="."):
    """Return (file, line, message) for every named part missing from its page."""
    pages = list(page_files(root))
    heading_map = {os.path.normpath(p): headings(p) for p in pages}
    findings = []
    for path in pages:
        text = open(path, encoding="utf-8", errors="replace").read()
        norm = os.path.normpath(path)
        for line_number, line in outside_fences(text):
            for match in LINK.finditer(line):
                before = line[max(0, match.start() - 60):match.start()]
                named = BEFORE.search(before) or IN_LABEL.match(match.group(1))
                if not named:
                    continue
                kind = named.group(1)
                value = number(named.group(2))
                if value is None:
                    continue
                target = resolve(root, path, match.group(2))
                if not target:
                    continue
                target = os.path.normpath(target)
                if target == norm or target not in heading_map:
                    continue
                if not has_heading(heading_map[target], kind, value):
                    rel = os.path.relpath(path, root).replace(os.sep, "/")
                    linked = os.path.relpath(target, root).replace(os.sep, "/")
                    findings.append((rel, line_number,
                                     f"{kind} {named.group(2)} is named here but "
                                     f"{linked} has no such heading"))
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=".", help="repository root (default: current directory)")
    args = parser.parse_args(argv)
    findings = check(args.root)
    for rel, line, message in findings:
        print(f"{rel}:{line}: [part-name] {message}")
    print(f"part_names_check: {len(findings)} missing part name(s) under {PAGES}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
