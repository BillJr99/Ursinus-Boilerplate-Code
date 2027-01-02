"""Offline checks for part_names_check.py. Made-up pages only."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import part_names_check as pnc


def write(root, name, text):
    path = os.path.join(root, "_pages", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def test_matching_part_is_clean(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\nRead [Part II](b.md) next.\n")
    write(tmp_path, "Activities/b.md",
          "## Part II: The Second Part\n\nBody.\n")
    assert pnc.check(str(tmp_path)) == []


def test_missing_part_is_reported(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\nThis continues the build from Part VI of [B](b.md).\n")
    write(tmp_path, "Activities/b.md",
          "## Part I: The First Part\n\nBody.\n")
    found = pnc.check(str(tmp_path))
    assert len(found) == 1
    assert "Part VI" in found[0][2]


def test_missing_build_step_is_reported(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\nGo on to Build Step 7 of [B](b.md).\n")
    write(tmp_path, "Activities/b.md",
          "## Build Step 6: The Sixth Step\n\nBody.\n")
    assert len(pnc.check(str(tmp_path))) == 1


def test_missing_model_is_reported(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\nSee Model 3 of [B](https://www.billmongan.com/LiaScript/?https://raw.githubusercontent.com/BillJr99/Ursinus-XX101/gh-pages/_pages/Activities/b.md).\n")
    write(tmp_path, "Activities/b.md",
          "## Model 2: The Second Model\n\nBody.\n")
    assert len(pnc.check(str(tmp_path))) == 1


def test_link_to_the_same_page_is_skipped(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\nSee [Part IX](a.md) here.\n")
    assert pnc.check(str(tmp_path)) == []


def test_unresolvable_links_are_skipped(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\nSee [Part II]({{ site.baseurl }}/Tutorials/X) and "
          "[Model 4](https://www.billmongan.com/Ursinus-XX101/Tutorials/Y).\n")
    assert pnc.check(str(tmp_path)) == []


def test_links_inside_code_fences_are_ignored(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\n```\nSee [Part VI of B](b.md).\n```\n")
    write(tmp_path, "Activities/b.md",
          "## Part I: The First Part\n\nBody.\n")
    assert pnc.check(str(tmp_path)) == []


def test_fenced_headings_do_not_satisfy_a_reference(tmp_path):
    write(tmp_path, "Activities/a.md",
          "# A\n\nSee Part V of [B](b.md).\n")
    write(tmp_path, "Activities/b.md",
          "```\n## Part V: Fenced\n```\n")
    assert len(pnc.check(str(tmp_path))) == 1


def test_main_exit_codes(tmp_path, capsys):
    write(tmp_path, "Activities/a.md", "# A\n\nSee Part II of [B](b.md).\n")
    write(tmp_path, "Activities/b.md", "## Part II: The Second Part\n")
    assert pnc.main(["--root", str(tmp_path)]) == 0
    write(tmp_path, "Activities/b.md", "## Part I: The First Part\n")
    assert pnc.main(["--root", str(tmp_path)]) == 1


PAGE = """---
coursenum: XX101
---

%s
"""


def page(body):
    return PAGE % body


def test_permalink_link_is_checked(tmp_path):
    write(tmp_path, "Activities/a.md", page("# A\n\nRead [Part II](/Tutorials/X).\n"))
    write(tmp_path, "Tutorials/X.md",
          "---\npermalink: /Tutorials/X\n---\n\n## Part II: The Second Part\n")
    assert pnc.check(str(tmp_path)) == []


def test_permalink_link_with_wrong_number_is_reported(tmp_path):
    write(tmp_path, "Activities/a.md", page("# A\n\nRead Part VI of [B](/Tutorials/X).\n"))
    write(tmp_path, "Tutorials/X.md",
          "---\npermalink: /Tutorials/X\n---\n\n## Part II: The Second Part\n")
    assert len(pnc.check(str(tmp_path))) == 1


def test_relative_parent_permalink_is_checked(tmp_path):
    write(tmp_path, "Activities/a.md", page("# A\n\nRead [Part II](../Tutorials/X).\n"))
    write(tmp_path, "Tutorials/X.md",
          "---\npermalink: /Tutorials/X\n---\n\n## Part II: The Second Part\n")
    assert pnc.check(str(tmp_path)) == []


def test_absolute_course_link_with_anchor_is_checked(tmp_path):
    write(tmp_path, "Activities/a.md",
          page("# A\n\nRead [Part III](https://www.billmongan.com/Ursinus-XX101/Tutorials/Y#part-iii).\n"))
    write(tmp_path, "Tutorials/Y.md",
          "---\npermalink: /Tutorials/Y\n---\n\n## Part III: The Third Part\n")
    assert pnc.check(str(tmp_path)) == []


def test_baseurl_liquid_link_is_checked(tmp_path):
    write(tmp_path, "Assignments/a.md",
          page("# A\n\nRead [Part IV]({{ site.baseurl }}/Assignments/Z).\n"))
    write(tmp_path, "Assignments/Z.md",
          "---\npermalink: /Assignments/Z\n---\n\n## Part IV: The Fourth Part\n")
    assert pnc.check(str(tmp_path)) == []


def test_name_after_the_link_is_checked(tmp_path):
    write(tmp_path, "Activities/a.md", page("# A\n\nSee [B](b.md), Part II.\n"))
    write(tmp_path, "Activities/b.md", page("## Part II: The Second Part\n"))
    assert pnc.check(str(tmp_path)) == []


def test_name_after_the_link_missing_heading_is_reported(tmp_path):
    write(tmp_path, "Activities/a.md", page("# A\n\nSee [B](b.md), Part VII.\n"))
    write(tmp_path, "Activities/b.md", page("## Part II: The Second Part\n"))
    assert len(pnc.check(str(tmp_path))) == 1


def test_other_course_link_is_skipped(tmp_path):
    write(tmp_path, "Activities/a.md",
          page("# A\n\nRead [Part II](https://www.billmongan.com/Ursinus-YY202/Tutorials/X).\n"))
    assert pnc.check(str(tmp_path)) == []


def test_colon_after_the_link_is_not_a_part_reference(tmp_path):
    write(tmp_path, "Assignments/a.md",
          page("# A\n\nSee the [written problems]({{ site.baseurl }}/Assignments/P): Part 3 about 2.\n"))
    write(tmp_path, "Assignments/P.md",
          "---\npermalink: /Assignments/P\n---\n\n## Problem 1: First\n")
    assert pnc.check(str(tmp_path)) == []


def test_bare_label_alone_is_not_a_part_reference(tmp_path):
    write(tmp_path, "Activities/a.md", page("# A\n\nHand in [Part 1](b.md) early.\n"))
    write(tmp_path, "Activities/b.md", page("## What to Hand In\n"))
    assert pnc.check(str(tmp_path)) == []
