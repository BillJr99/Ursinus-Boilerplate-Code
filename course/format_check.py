#!/usr/bin/env python3
"""Check a course parent repo against STYLE.md (in Ursinus-Boilerplate-Layouts).

Usage (from the repo root):
    python3 code/course/format_check.py [--root .] [--warn-only]

Rules, each reported as file:line message:
  front-matter   every page under _pages needs layout, title, permalink and tags
  h1             no H1 heading in a page body (the layout prints the title)
  em-dash        no em dash anywhere in a page
  heading-bold   no bold markers inside a heading
  date           dates written YYYY/MM/DD with zero padding (front matter lines)
  list-marker    list items use "-", not "*" or "+"
  table-header   a table needs a header row followed by a separator row
  asmt-info      assignments need info goals, points, purpose (warning only)
  first-draft    a page with info.first_draft needs a final rubric row about the first draft (warning only)
  asmt-order     assignment headings follow Purpose, What to Do, What to Turn In,
                 How It Is Graded, Self-Check (warning only)

Skipped: LiaScript decks (files that start with an HTML comment), _pages/Exercises (a
shared submodule), code, _layouts, assets, files, vendored folders and fenced code blocks.
Errors give exit status 1. --warn-only reports them but exits 0, which is how a parent
runs the check until its pages are converted; remove the flag once it is clean.
Needs PyYAML.
"""
import argparse
import os
import re
import sys

import yaml

SKIP_DIRS = {"code", "_layouts", "assets", "files", "node_modules", "_site", ".git", "vendor", "Exercises"}
REQUIRED = ("layout", "title", "permalink", "tags")
ASMT_INFO = ("goals", "points", "purpose")
ASMT_ORDER = ["purpose", "what to do", "what to turn in", "how it is graded", "self-check"]
DATE_RE = re.compile(r"\b(\d{4})/(\d{1,2})/(\d{1,2})\b")


def split_front(text):
    if not text.startswith("---"):
        return None, text, 0
    end = text.find("\n---", 3)
    if end < 0:
        return None, text, 0
    front = text[3:end]
    body = text[end + 4:]
    return front, body, text[:end + 4].count("\n")


def page_files(root):
    base = os.path.join(root, "_pages")
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            if name.endswith(".md"):
                yield os.path.join(folder, name)


def check_file(path, root):
    rel = os.path.relpath(path, root)
    text = open(path, encoding="utf-8-sig").read()
    if text.lstrip().startswith("<!--"):
        return []  # LiaScript deck
    problems = []

    def add(line, rule, msg, warn=False):
        problems.append((rel, line, rule, msg, warn))

    front, body, offset = split_front(text)
    data = {}
    if front is None:
        add(1, "front-matter", "page has no YAML front matter")
    else:
        try:
            data = yaml.safe_load(front) or {}
        except yaml.YAMLError:
            add(1, "front-matter", "front matter is not valid YAML")
            data = {}
        if isinstance(data, dict):
            for key in REQUIRED:
                if key not in data:
                    add(1, "front-matter", f"missing {key}")
        for number, line in enumerate(front.splitlines(), 2):
            for y, m, d in DATE_RE.findall(line):
                if len(m) != 2 or len(d) != 2:
                    add(number, "date", f"date {y}/{m}/{d} needs zero padding (YYYY/MM/DD)")
    is_asmt = isinstance(data, dict) and data.get("layout") == "assignment"
    if is_asmt and isinstance(data.get("info"), dict):
        for key in ASMT_INFO:
            if key not in data["info"]:
                add(1, "asmt-info", f"assignment info is missing {key}", warn=True)

    if is_asmt and isinstance(data.get("info"), dict) and isinstance(data["info"].get("first_draft"), dict):
        rows = data["info"].get("rubric") or []
        if not any("first draft" in str(r.get("description", "")).lower().replace("-", " ") for r in rows if isinstance(r, dict)):
            add(1, "first-draft", "final rubric has no row about how the first draft was used", warn=True)

    in_code, headings, lines = False, [], body.splitlines()
    for index, line in enumerate(lines):
        number = offset + index + 1
        if line.lstrip().startswith(("```", "~~~")):
            in_code = not in_code
            continue
        if in_code:
            continue
        if "\u2014" in line:
            add(number, "em-dash", "em dash; use a spaced hyphen or rewrite")
        match = re.match(r"^(#{1,6})\s+(.*)$", line)
        if match:
            level, title = len(match.group(1)), match.group(2)
            if level == 1:
                add(number, "h1", "H1 in the page body repeats the layout title; start at H2")
            if "**" in title or "__" in title:
                add(number, "heading-bold", "bold markers inside a heading")
            if level == 2:
                headings.append(re.sub(r"[*_`:]", "", title).strip().lower())
        if re.match(r"^\s*[*+]\s+\S", line) and not re.match(r"^\s*\*\*", line):
            add(number, "list-marker", 'list item uses * or +; use "-"')
        if re.match(r"^\s*\|.*\|\s*$", line):
            prev = lines[index - 1] if index else ""
            is_sep = re.match(r"^\s*\|[\s:|-]+\|\s*$", line) is not None
            nxt = lines[index + 1] if index + 1 < len(lines) else ""
            first_row = not re.match(r"^\s*\|", prev)
            if first_row and not re.match(r"^\s*\|[\s:|-]+\|\s*$", nxt):
                add(number, "table-header", "table has no header row and separator row")
            elif first_row and is_sep:
                add(number, "table-header", "table starts with a separator row")
    if is_asmt:
        known = [h for h in headings if h in ASMT_ORDER]
        if known != sorted(known, key=ASMT_ORDER.index):
            add(1, "asmt-order", "assignment headings are out of order", warn=True)
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=".", help="course repo root (default .)")
    parser.add_argument("--warn-only", action="store_true", help="report errors but exit 0")
    args = parser.parse_args(argv)
    problems = []
    for path in page_files(args.root):
        problems.extend(check_file(path, args.root))
    errors = 0
    for rel, line, rule, msg, warn in problems:
        label = "warning" if warn else "error"
        errors += 0 if warn else 1
        print(f"{rel}:{line}: {label} [{rule}] {msg}")
    print(f"format_check: {errors} error(s), {len(problems) - errors} warning(s)")
    return 1 if errors and not args.warn_only else 0


if __name__ == "__main__":
    sys.exit(main())
