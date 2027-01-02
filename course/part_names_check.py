#!/usr/bin/env python3
"""Source check: a page that names a part, build step or model of another page.

Usage:
    python3 course/part_names_check.py [--root DIR]

A markdown link names another page when the words just before it, its label, or
the words just after it say "Part N of", "Build Step N" or "Model N". The linked
page is read, and the check fails when no heading on it carries that part, step
or model number.

Targets may be relative paths, a Jekyll permalink from the front matter of a
_pages file, a root-relative path, "{{ site.baseurl }}/...", an absolute
https://www.billmongan.com/Ursinus-<course>/... link, a LiaScript viewer URL or a
raw.githubusercontent.com URL. Only targets in this course and in the scanned
_pages tree are checked. Other hosts cannot be resolved offline and are skipped,
as is text inside code fences, for both links and headings.

Exit status is 1 when a reference has no matching heading, 0 when none does.
"""
import argparse
import os
import re
import sys

PAGES = "_pages"
CONFIG = "_config.yml"
LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
BEFORE = re.compile(r"\b(Part|Build Step|Model)\s+([0-9]+|[IVXLCivxlc]+)\s+of\s*$", re.I)
AFTER = re.compile(r"^\s*,\s*(Part|Build Step|Model)\s+([0-9]+|[IVXLCivxlc]+)\b")
BASEURL_LIQUID = re.compile(r"^\{\{\s*site\.baseurl\s*\}\}")
RAW_FILE = re.compile(r"raw\.githubusercontent\.com/[^/]+/[^/]+/[^/]+/(.+)$")
BILLMONGAN = re.compile(r"https?://www\.billmongan\.com/([^/#?]+)(?:/(.*))?$")
VIEWER = re.compile(r"https?://www\.billmongan\.com/LiaScript/\?\s*(.+)$")
PERMALINK = re.compile(r"^permalink:\s*[\"']?([^\"'#\s]+)")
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


def front_permalink(text):
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = PERMALINK.match(line)
        if match:
            return match.group(1)
    return None


def course_family(root):
    """The Ursinus-<course> slug of this tree, from _config.yml or the pages."""
    slug = None
    config = os.path.join(root, CONFIG)
    if os.path.isfile(config):
        match = re.search(r"^\s*title\s*:\s*[\"']?([A-Za-z]+-\d+|[A-Za-z]+\d+)",
                          open(config, encoding="utf-8", errors="replace").read(), re.M)
        if match:
            slug = match.group(1)
    votes = {}
    base = os.path.join(root, PAGES)
    for folder, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if not name.endswith(".md"):
                continue
            try:
                text = open(os.path.join(folder, name), encoding="utf-8",
                            errors="replace").read()
            except OSError:
                continue
            match = re.search(r"^\s*coursenum\s*:\s*[\"']?([A-Za-z]+\d+)", text, re.M)
            if match:
                votes[match.group(1)] = votes.get(match.group(1), 0) + 1
    if slug is None and votes:
        slug = max(sorted(votes), key=votes.get)
    return ("Ursinus-" + slug) if slug else None


def normalize_permalink(value):
    return value.strip().rstrip("/").lstrip("/") if value else value


def permalink_map(pages):
    """Map every front-matter permalink form to its file."""
    mapping = {}
    for path in pages:
        try:
            text = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        value = front_permalink(text)
        if not value:
            continue
        key = normalize_permalink(value)
        mapping.setdefault(key, path)
        mapping.setdefault("/" + key, path)
    return mapping


def same_course(slug, family):
    return family is None or slug == family or slug.startswith(family + "-")


def resolve_from_path(root, source, path, mapping):
    """Resolve a repository-relative path through permalinks and file layouts."""
    key = normalize_permalink(path)
    if key in mapping:
        return mapping[key]
    if "/" + key in mapping:
        return mapping["/" + key]
    rel = path.lstrip("/")
    for candidate in (rel, rel + ".md", os.path.join(rel, "index.md"),
                      os.path.join(PAGES, rel), os.path.join(PAGES, rel + ".md"),
                      os.path.join(PAGES, rel, "index.md")):
        full = os.path.normpath(os.path.join(root, candidate))
        if os.path.isfile(full):
            return full
    return None


def resolve(root, source, target, mapping, family):
    """Map a link target to a file in the scanned tree, or None."""
    target = target.strip().split("#")[0]
    target = BASEURL_LIQUID.sub("", target).strip()
    if not target or "{{" in target or "{%" in target:
        return None
    viewer = VIEWER.match(target)
    if viewer:
        target = viewer.group(1)
    raw = RAW_FILE.search(target)
    if raw:
        repo = re.search(r"raw\.githubusercontent\.com/[^/]+/([^/]+)/", target)
        if repo and family and not same_course(repo.group(1), family):
            return None
        return resolve_from_path(root, source, raw.group(1), mapping)
    if target.startswith("http"):
        mount = BILLMONGAN.match(target)
        if not mount:
            return None
        slug = mount.group(1)
        if not same_course(slug, family):
            return None
        return resolve_from_path(root, source, mount.group(2) or "", mapping)
    if target.startswith("/"):
        return resolve_from_path(root, source, target, mapping)
    base = os.path.dirname(source)
    for candidate in (target, target + ".md", os.path.join(target, "index.md")):
        local = os.path.normpath(os.path.join(base, candidate))
        if os.path.isfile(local):
            return local
    return resolve_from_path(root, source, target, mapping)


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
    mapping = permalink_map(pages)
    family = course_family(root)
    findings = set()
    for path in pages:
        text = open(path, encoding="utf-8", errors="replace").read()
        norm = os.path.normpath(path)
        for line_number, line in outside_fences(text):
            for match in LINK.finditer(line):
                before = line[max(0, match.start() - 60):match.start()]
                after = line[match.end():match.end() + 40]
                named = BEFORE.search(before) or AFTER.match(after)
                if not named:
                    continue
                kind = named.group(1)
                value = number(named.group(2))
                if value is None:
                    continue
                target = resolve(root, path, match.group(2), mapping, family)
                if not target:
                    continue
                target = os.path.normpath(target)
                if target == norm or target not in heading_map:
                    continue
                if not has_heading(heading_map[target], kind, value):
                    rel = os.path.relpath(path, root).replace(os.sep, "/")
                    linked = os.path.relpath(target, root).replace(os.sep, "/")
                    findings.add((rel, line_number,
                                  f"{kind} {named.group(2)} is named here but "
                                  f"{linked} has no such heading"))
    return sorted(findings)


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
