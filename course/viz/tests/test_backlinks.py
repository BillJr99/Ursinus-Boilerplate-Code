"""Viewer backlinks for published pages, raw decks and non-page examples."""
from pathlib import Path
from runpy import run_path


def test_source_links(tmp_path):
    link = run_path(str(Path(__file__).parents[1] / "code-viz"))["source_link"]
    site = "https://billjr99.github.io/Ursinus-CS170"
    page = "_pages/Activities/activity-example.md"
    path = tmp_path / page
    path.parent.mkdir(parents=True)
    path.write_text('---\npermalink: "/Activities/Example"\n---\n')
    assert link(tmp_path, site, page) == site + "/Activities/Example"
    path.write_text("---\npermalink: Activities/Other # note\n---\n")
    assert link(tmp_path, site, page) == site + "/Activities/Other"
    path.write_text("Example\npermalink: /ignored")
    assert link(tmp_path, site, page) == site + "/Activities/activity-example"
    deck = "_pages/Activities/liascript-example.md"
    (tmp_path / deck).write_text("<!-- deck -->")
    assert link(tmp_path, site, deck) == (
        "https://www.billmongan.com/LiaScript/?https://raw.githubusercontent.com/"
        "BillJr99/Ursinus-CS170/gh-pages/" + deck)
    assert link(tmp_path, site, "files/example.py") == ""
    assert link(tmp_path, site + "-Fall2026", deck) == site + "-Fall2026/Activities/liascript-example"
