"""Offline checks for format_check.py and a11y_check.py. Made-up pages only."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a11y_check as a11y
import format_check as fc

GOOD_PAGE = """---
layout: assignment
title: "XX101: Thing"
permalink: /Assignments/Thing
tags:
  - x
info:
  goals: [a]
  points: 5
  purpose: p
---
## Purpose

- one

## What to Do

1. step

| A | B |
|---|---|
| 1 | 2 |
"""


def write(root, name, text):
    path = os.path.join(root, "_pages", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def rules(root):
    out = []
    for p in fc.page_files(root):
        out += [(r, w) for (_, _, r, _, w) in fc.check_file(p, root)]
    return out


def test_good_page_is_clean(tmp_path):
    write(tmp_path, "Assignments/a.md", GOOD_PAGE)
    assert rules(tmp_path) == []


def test_each_rule_fires(tmp_path):
    bad = GOOD_PAGE.replace("## Purpose", "# Purpose\n\nA dash \u2014 here.\n\n### **Bold**\n\n* star item\n") \
        .replace("permalink: /Assignments/Thing\n", "").replace("points: 5", "points: 5\n  due: 2026/3/5")
    write(tmp_path, "Assignments/a.md", bad)
    found = {r for r, _ in rules(tmp_path)}
    assert {"h1", "em-dash", "heading-bold", "list-marker", "front-matter", "date"} <= found


def test_code_blocks_decks_and_exercises_skipped(tmp_path):
    write(tmp_path, "Assignments/a.md", GOOD_PAGE + "\n```\n# comment \u2014 ok\n* x\n```\n")
    write(tmp_path, "Activities/deck.md", "<!--\nauthor: x\n-->\n# Title \u2014 fine\n")
    write(tmp_path, "Exercises/e.md", "no front matter \u2014\n")
    assert rules(tmp_path) == []


def test_order_and_info_are_warnings_only(tmp_path):
    swapped = GOOD_PAGE.replace("## Purpose", "## What to Do\n\n1. s\n\n## Purpose", 1).replace("goals: [a]", "x: 1")
    write(tmp_path, "Assignments/a.md", swapped)
    got = rules(tmp_path)
    assert got and all(w for _, w in got)
    assert fc.main(["--root", str(tmp_path)]) == 0


def test_exit_codes(tmp_path):
    write(tmp_path, "Assignments/a.md", "---\ntitle: t\n---\n# H\n")
    assert fc.main(["--root", str(tmp_path)]) == 1
    assert fc.main(["--root", str(tmp_path), "--warn-only"]) == 0


GOOD_HTML = """<html lang="en"><head><title>T</title></head><body><h1>A</h1><h2>B</h2>
<a href="x">go</a><img src="i" alt="pic"><label for="q">Q</label><input id="q">
<table><tr><th>h</th></tr></table></body></html>"""


def test_a11y_good_page():
    assert a11y.check_html(GOOD_HTML) == []


def test_a11y_each_rule():
    bad = """<html><head></head><body><h2>A</h2><h4>B</h4><h1>x</h1><h1>y</h1>
<a href="x"></a><button></button><img src="i"><input id="z"><table><tr><td>c</td></tr></table>
<p id="d"></p><p id="d"></p></body></html>"""
    found = {r for _, r, _ in a11y.check_html(bad)}
    assert {"lang", "title", "img-alt", "link-text", "heading", "label", "th", "id"} <= found


def test_a11y_link_with_image_alt_and_aria_label():
    ok = '<html lang="en"><title>T</title><h1>x</h1><a href="a"><img src="i" alt="home"></a><button aria-label="Close"></button>'
    assert a11y.check_html(ok) == []


def test_a11y_task_list_checkbox_not_flagged():
    html = ('<html lang="en"><head><title>T</title></head><body><h1>A</h1>'
            '<ul><li><input type="checkbox" class="task-list-item-checkbox" disabled="disabled"> done</li></ul>'
            '</body></html>')
    assert a11y.check_html(html) == []


def test_a11y_unlabeled_text_input_still_flagged():
    bad = '<html lang="en"><head><title>T</title></head><body><h1>A</h1><input type="text"></body></html>'
    found = {r for _, r, _ in a11y.check_html(bad)}
    assert "label" in found


def test_a11y_labeled_input_passes():
    ok = ('<html lang="en"><head><title>T</title></head><body><h1>A</h1>'
          '<label for="q">Q</label><input id="q" type="text"></body></html>')
    assert a11y.check_html(ok) == []


def test_a11y_checkbox_exception_requires_checkbox_type_and_class_token():
    # a disabled text input whose class merely contains the substring is still flagged
    bad = ('<html lang="en"><head><title>T</title></head><body><h1>A</h1>'
           '<input type="text" class="not-task-list-item-checkbox" disabled></body></html>')
    found = {r for _, r, _ in a11y.check_html(bad)}
    assert "label" in found
    # a disabled checkbox without the kramdown class is still flagged
    bad2 = ('<html lang="en"><head><title>T</title></head><body><h1>A</h1>'
            '<input type="checkbox" disabled></body></html>')
    found2 = {r for _, r, _ in a11y.check_html(bad2)}
    assert "label" in found2


def test_a11y_main(tmp_path):
    (tmp_path / "index.html").write_text(GOOD_HTML)
    assert a11y.main(["--site", str(tmp_path)]) == 0
    (tmp_path / "bad.html").write_text("<p>x</p>")
    assert a11y.main(["--site", str(tmp_path)]) == 1
    assert a11y.main(["--site", str(tmp_path), "--warn-only"]) == 0
    assert a11y.main(["--site", str(tmp_path / "nope")]) == 2


def test_a11y_skip_glob(tmp_path, capsys):
    (tmp_path / "index.html").write_text(GOOD_HTML)
    (tmp_path / "bad.html").write_text("<p>x</p>")
    deck = tmp_path / "_pages" / "Activities"
    deck.mkdir(parents=True)
    (deck / "liascript-demo.html").write_text("<p>x</p>")
    # no skip: both bad pages are checked and reported
    assert a11y.main(["--site", str(tmp_path)]) == 1
    # skip only the deck: bad.html still fails
    assert a11y.main(["--site", str(tmp_path), "--skip", "*liascript*"]) == 1
    # skip deck and bad page: clean, and the summary counts both skipped files
    assert a11y.main(["--site", str(tmp_path), "--skip", "*liascript*", "--skip", "bad.html"]) == 0
    assert "2 skipped" in capsys.readouterr().out
    # a pattern that matches nothing reports 0 skipped
    assert a11y.main(["--site", str(tmp_path), "--skip", "nothing-*"]) == 1
    assert "0 skipped" in capsys.readouterr().out


LAYOUT_PAGE = '<html lang="en"><title>T</title><h1>x</h1>{}</body></html>'


def test_a11y_layout_table_without_header_cells_is_clean():
    html = LAYOUT_PAGE.format('<table role="presentation"><tr><td>a</td></tr></table>')
    assert a11y.check_html(html) == []
    html = LAYOUT_PAGE.format('<table role="none"><tr><td>a</td></tr></table>')
    assert a11y.check_html(html) == []


def test_a11y_layout_table_with_header_cells_is_reported():
    for cell in ('<tr><th>h</th></tr>', '<caption>c</caption><tr><td>a</td></tr>',
                 '<tr><td scope="col">a</td></tr>'):
        html = LAYOUT_PAGE.format(f'<table role="presentation">{cell}</table>')
        assert "layout table has header cells" in [m for _, _, m in a11y.check_html(html)]


def test_a11y_nested_tables_are_judged_alone():
    outer_bad = ('<table id="o"><tr><td>'
                 '<table role="presentation"><tr><th>h</th></tr></table>'
                 '</td></tr></table>')
    msgs = [m for _, _, m in a11y.check_html(LAYOUT_PAGE.format(outer_bad))]
    assert "table has no header cells" in msgs
    assert "layout table has header cells" in msgs
    outer_good = ('<table id="o"><tr><th>h</th><td>'
                  '<table role="presentation"><tr><td>a</td></tr></table>'
                  '</td></tr></table>')
    assert a11y.check_html(LAYOUT_PAGE.format(outer_good)) == []


def test_first_draft_needs_a_final_row(tmp_path):
    fd = GOOD_PAGE.replace("  purpose: p\n", "  purpose: p\n  rubric:\n    - description: Argument\n  first_draft:\n    rubric: []\n")
    write(tmp_path, "Assignments/a.md", fd)
    assert ("first-draft", True) in rules(tmp_path)
    for description in ("Use of first draft feedback", "Use of first-draft feedback"):
        write(tmp_path, "Assignments/a.md", fd.replace("Argument", description))
        assert ("first-draft", True) not in rules(tmp_path)


def test_pages_good_page(tmp_path):
    write(tmp_path, "Assignments/a.md", GOOD_PAGE)
    write(tmp_path, "Activities/deck.md",
          "<!--\nauthor: x\n-->\n# Title\n\nA [link](https://www.billmongan.com/Ursinus-XX101/Tutorials/X).\n")
    assert a11y.check_pages(str(tmp_path)) == []


def test_pages_each_fault(tmp_path):
    write(tmp_path, "Assignments/a.md", GOOD_PAGE + "\n[( )] a\n[(X)] b\n")
    write(tmp_path, "Activities/deck.md",
          "<!--\nauthor: x\n-->\n# Title\n\nA [link]({{ site.baseurl }}/Tutorials/X).\n")
    found = {r for _, _, r, _, _ in a11y.check_pages(str(tmp_path))}
    assert {"liquid-in-deck", "raw-markup"} <= found


def test_pages_ignores_markup_in_code_fences(tmp_path):
    write(tmp_path, "Assignments/a.md", GOOD_PAGE + "\n```\n[( )] a\n@LIA.eval(x)\n```\n")
    assert a11y.check_pages(str(tmp_path)) == []


def test_pages_includes_part_name_fault(tmp_path, monkeypatch, capsys):
    write(tmp_path, "Activities/a.md", GOOD_PAGE + "\nSee Part VI of [B](../Tutorials/X).\n")
    write(tmp_path, "Tutorials/X.md",
          "---\npermalink: /Tutorials/X\n---\n## Part II: The Second Part\n")
    monkeypatch.chdir(tmp_path)
    assert a11y.main(["--pages"]) == 1
    assert "[part-name]" in capsys.readouterr().out


def test_pages_part_name_clean(tmp_path, monkeypatch, capsys):
    write(tmp_path, "Activities/a.md", GOOD_PAGE + "\nSee Part II of [B](../Tutorials/X).\n")
    write(tmp_path, "Tutorials/X.md",
          "---\npermalink: /Tutorials/X\n---\n## Part II: The Second Part\n")
    monkeypatch.chdir(tmp_path)
    assert a11y.main(["--pages"]) == 0
    assert "0 source problem" in capsys.readouterr().out
