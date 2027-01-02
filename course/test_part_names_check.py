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
          "# A\n\nGo on to [Build Step 7](b.md).\n")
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
          "# A\n\nSee [Part V](b.md).\n")
    write(tmp_path, "Activities/b.md",
          "```\n## Part V: Fenced\n```\n")
    assert len(pnc.check(str(tmp_path))) == 1


def test_main_exit_codes(tmp_path, capsys):
    write(tmp_path, "Activities/a.md", "# A\n\nSee [Part II](b.md).\n")
    write(tmp_path, "Activities/b.md", "## Part II: The Second Part\n")
    assert pnc.main(["--root", str(tmp_path)]) == 0
    write(tmp_path, "Activities/b.md", "## Part I: The First Part\n")
    assert pnc.main(["--root", str(tmp_path)]) == 1
