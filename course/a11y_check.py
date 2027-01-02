#!/usr/bin/env python3
"""Static accessibility check of a built Jekyll site (the _site folder).

Usage:
    python3 code/course/a11y_check.py [--site _site] [--warn-only] [--skip GLOB]
    python3 code/course/a11y_check.py --pages [_pages]

--skip GLOB skips files whose path below --site matches the glob (fnmatch);
repeat --skip for several patterns. Skipped files are not checked or counted.

--pages checks the source markdown instead of the built site, for the two faults a
built page cannot show:

  liquid-in-deck  Liquid in a LiaScript deck (_pages/Activities), which is served
                  raw to the viewer, so {{ site. ... }} and {% ... %} never fill in
  raw-markup      LiaScript quiz markup on a page Jekyll renders and no viewer opens,
                  which prints as text and shows the answer
  part-name      a link names Part N, Build Step N or Model N of another page by a
                  heading that page does not have (part_names_check)

It reads every .html file and reports the WCAG problems that can be found without a browser,
using only the standard library. It does not replace a WAVE or axe pass in a browser; it
catches the same automated failures early and in CI.

  lang        <html> has no lang attribute                       (WCAG 3.1.1)
  title       the page has no <title> text                       (WCAG 2.4.2)
  img-alt     an <img> has no alt attribute                      (WCAG 1.1.1)
  link-text   a link or button has no text, label or image alt   (WCAG 2.4.4, 4.1.2)
  heading     no h1, more than one h1, or a skipped level        (WCAG 1.3.1, 2.4.6)
  label       a form field has no label, aria-label or title     (WCAG 1.3.1, 3.3.2)
  th          a table has no <th> header cell; a layout table
              (role="presentation" or "none") must have no header
              cells, caption or scope                             (WCAG 1.3.1)
  id          the same id is used twice on a page                (WCAG 4.1.1)

Pages whose names start with "_" and folders named files, assets, code or viz are skipped
(vendored and generated material). Errors give exit status 1; --warn-only prints them and
exits 0, which is how a parent runs the check until its pages pass.
"""
import argparse
import fnmatch
import os
import re
import sys
from html.parser import HTMLParser

import part_names_check as part_names

SKIP = {"files", "assets", "code", "viz", "node_modules"}
PAGES = "_pages"
DECK_DIR = "Activities"
LIQUID_IN_DECK = re.compile(r"\{\{ *site\.|\{%")
RAW_MARKUP = re.compile(
    r"^\s*(\[\( ?\)\]|\[\(X\)\]|\[\[ ?\]\]|\[\[X\]\]|\[\[___|@Pyodide\.eval|@LIA\b)")
FIELDS = {"input", "select", "textarea"}
NO_LABEL_TYPES = {"hidden", "submit", "button", "reset", "image"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems = []
        self.lang = False
        self.title = ""
        self.in_title = False
        self.headings = []
        self.ids = {}
        self.labels_for = set()
        self.fields = []
        self.tables = []  # open <table> records, innermost last
        self.stack = []  # open links/buttons: [tag, has_text]
        self.in_label = 0

    def add(self, rule, msg):
        self.problems.append((self.getpos()[0], rule, msg))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html" and a.get("lang"):
            self.lang = True
        if tag == "title":
            self.in_title = True
        if tag == "img" and "alt" not in a:
            self.add("img-alt", "image has no alt attribute")
        if tag == "img" and a.get("alt") and self.stack:
            self.stack[-1][1] = True
        if tag in ("a", "button"):
            labeled = bool(a.get("aria-label") or a.get("title"))
            if tag == "a" and "href" not in a and "name" in a:
                labeled = True
            self.stack.append([tag, labeled, self.getpos()[0]])
        if len(tag) == 2 and tag[0] == "h" and tag[1] in "123456":
            self.headings.append((int(tag[1]), self.getpos()[0]))
        if "id" in a:
            self.ids[a["id"]] = self.ids.get(a["id"], 0) + 1
        if tag == "label":
            self.in_label += 1
            if a.get("for"):
                self.labels_for.add(a["for"])
        if tag in FIELDS and a.get("type", "").lower() not in NO_LABEL_TYPES \
                and not (tag == "input" and a.get("type", "").lower() == "checkbox"
                         and "disabled" in a
                         and "task-list-item-checkbox" in a.get("class", "").split()):
            labeled = bool(a.get("aria-label") or a.get("aria-labelledby") or a.get("title") or self.in_label)
            self.fields.append((a.get("id"), labeled, self.getpos()[0]))
        if tag == "table":
            role = a.get("role", "").strip().lower()
            self.tables.append({"line": self.getpos()[0], "th": False,
                               "caption": False, "scope": False,
                               "layout": role in ("presentation", "none")})
        if tag == "caption" and self.tables:
            self.tables[-1]["caption"] = True
        if tag == "th" and self.tables:
            self.tables[-1]["th"] = True
        if "scope" in a and self.tables:
            self.tables[-1]["scope"] = True

    def close_table(self, rec):
        header = rec["th"] or rec["caption"] or rec["scope"]
        if rec["layout"]:
            if header:
                self.problems.append((rec["line"], "th", "layout table has header cells"))
        elif not rec["th"]:
            self.problems.append((rec["line"], "th", "table has no header cells"))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "table" and self.tables:
            self.close_table(self.tables.pop())
        if tag == "label" and self.in_label:
            self.in_label -= 1
        if tag in ("a", "button") and self.stack and self.stack[-1][0] == tag:
            _, has_text, line = self.stack.pop()
            if not has_text:
                self.problems.append((line, "link-text", f"<{tag}> has no text or label"))

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if data.strip() and self.stack:
            self.stack[-1][1] = True


def check_html(text):
    page = Page()
    page.feed(text)
    page.close()
    out = list(page.problems)
    if not page.lang:
        out.append((1, "lang", "<html> has no lang attribute"))
    if not page.title.strip():
        out.append((1, "title", "page has no title text"))
    h1 = [h for h in page.headings if h[0] == 1]
    if not h1:
        out.append((1, "heading", "page has no h1"))
    elif len(h1) > 1:
        out.append((h1[1][1], "heading", "page has more than one h1"))
    previous = 0
    for level, line in page.headings:
        if previous and level > previous + 1:
            out.append((line, "heading", f"heading level jumps from h{previous} to h{level}"))
        previous = level
    for field_id, labeled, line in page.fields:
        if not labeled and field_id not in page.labels_for:
            out.append((line, "label", "form field has no label"))
    while page.tables:  # tables left open by malformed HTML
        page.close_table(page.tables.pop())
    for value, count in page.ids.items():
        if count > 1:
            out.append((1, "id", f"id {value} is used {count} times"))
    return sorted(out)


def html_files(site):
    for folder, dirs, files in os.walk(site):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith("."))
        for name in sorted(files):
            if name.endswith(".html") and not name.startswith("_"):
                yield os.path.join(folder, name)


def check_pages(root="."):
    """Source checks the built site cannot show: Liquid in a deck, raw markup on a page."""
    findings = []
    base = os.path.join(root, PAGES)
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            lines = open(path, encoding="utf-8", errors="replace").read().split("\n")
            deck = rel.startswith(f"{PAGES}/{DECK_DIR}/") or (bool(lines) and lines[0].strip() == "<!--")
            in_fence = False
            for number, line in enumerate(lines, 1):
                if line.strip().startswith("```"):
                    in_fence = not in_fence
                    continue
                if in_fence:
                    continue
                if deck and LIQUID_IN_DECK.search(line):
                    findings.append((rel, number, "liquid-in-deck", line.strip()[:70],
                                     "A deck is served raw to the viewer, so Liquid is never filled in. "
                                     "Use the full https://www.billmongan.com/Ursinus-<COURSE>/... link."))
                elif not deck and RAW_MARKUP.match(line):
                    findings.append((rel, number, "raw-markup", line.strip()[:70],
                                     "Jekyll renders this page and no viewer opens it, so the LiaScript "
                                     "markup prints as text and shows the answer. Use a question, lettered "
                                     "options and a <details> answer."))
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", default="_site", help="built site folder (default _site)")
    parser.add_argument("--pages", action="store_true",
                        help="check the _pages source for deck Liquid and raw LiaScript markup")
    parser.add_argument("--warn-only", action="store_true", help="report problems but exit 0")
    parser.add_argument("--skip", action="append", default=[], metavar="GLOB",
                        help="skip files whose path below --site matches GLOB (fnmatch); "
                             "repeat for more patterns")
    args = parser.parse_args(argv)
    if args.pages:
        findings = check_pages(".")
        for rel, number, message in part_names.check("."):
            findings.append((rel, number, "part-name", message,
                             "The linked page has no such heading."))
        findings.sort()
        for rel, number, rule, snippet, hint in findings:
            print(f"{rel}:{number}: [{rule}] {snippet}")
            print(f"    {hint}")
        print(f"a11y_check: {len(findings)} source problem(s) under {PAGES}")
        return 1 if findings else 0
    if not os.path.isdir(args.site):
        print(f"a11y_check: {args.site} is not a folder; build the site first", file=sys.stderr)
        return 2
    count = pages = skipped = 0
    for path in html_files(args.site):
        rel = os.path.relpath(path, args.site).replace(os.sep, "/")
        if any(fnmatch.fnmatch(rel, pattern) for pattern in args.skip):
            skipped += 1
            continue
        pages += 1
        with open(path, encoding="utf-8", errors="replace") as stream:
            for line, rule, msg in check_html(stream.read()):
                count += 1
                print(f"{rel}:{line}: [{rule}] {msg}")
    summary = f"a11y_check: {pages} page(s), {count} problem(s)"
    if args.skip:
        summary += f", {skipped} skipped"
    print(summary)
    return 1 if count and not args.warn_only else 0


if __name__ == "__main__":
    sys.exit(main())
