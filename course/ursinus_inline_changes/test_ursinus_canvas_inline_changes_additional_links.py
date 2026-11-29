"""Offline checks for the optional additional_links syllabus key: one Canvas module per
category after the class days, one ExternalUrl item per link. Reuses the fake course and
helpers of test_ursinus_canvas_inline_changes_generate.py. Nothing contacts Canvas."""
import contextlib
import io
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.dirname(_HERE), _HERE):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

import test_ursinus_canvas_inline_changes_generate as base

changes, deploy, HOMEPAGE = base.changes, base.deploy, base.HOMEPAGE

LINKS = """additional_links:
  - name: "Tutorials"
    description: "optional intro text"
    items:
      - title: "The Shell, in Full"
        link: "Tutorials/Shell"
      - title: "External Guide"
        link: "https://example.org/guide"
  - name: "Extras"
    items:
      - title: "Cheat Sheet"
        link: "extras/cheat"
"""
# the front matter closes with the last "---": put the key just before it
WITH_LINKS = base.SYLLABUS.rstrip("\n")[:-3] + LINKS + "---\n"

TUT, EXTRAS = "Tutorials", "Extras"


class AdditionalLinksTests(unittest.TestCase):
    setUp = base.GenerateModulesTests.setUp
    canvas = base.GenerateModulesTests.canvas
    generate = base.GenerateModulesTests.generate
    module = base.GenerateModulesTests.module
    item = base.GenerateModulesTests.item
    suggestions = staticmethod(base.GenerateModulesTests.suggestions)

    def deploy(self, text, **kwargs):
        if text == base.SYLLABUS:
            text = WITH_LINKS
        return base.GenerateModulesTests.deploy(self, text, **kwargs)

    def plan(self, text):
        with open(self.syllabus, "w", encoding="utf-8") as fh:
            fh.write(text)
        with contextlib.redirect_stdout(io.StringIO()):
            return changes.deploy_module_plan(self.syllabus)

    def test_category_modules_land_last_published_with_ordered_resolved_items(self):
        plan = self.plan(WITH_LINKS)
        names = [m["name"] for m in plan["modules"]]
        self.assertEqual(names, ["Resources", base.INTRO, base.RECURSION, TUT, EXTRAS])
        tut = plan["modules"][3]
        self.assertEqual((tut["tag"], tut["published"], tut["position"]), ("category", True, 4))
        self.assertEqual([(e["payload"]["title"], e["payload"]["external_url"],
                           e["payload"]["type"], e["payload"]["new_tab"], e["payload"]["published"])
                          for e in tut["items"]],
                         [("The Shell, in Full", HOMEPAGE + "/Tutorials/Shell", "ExternalUrl", True, True),
                          ("External Guide", "https://example.org/guide", "ExternalUrl", True, True)])
        self.assertEqual([m.name for m in self.course.modules], names)
        self.assertEqual([i.title for i in self.module(TUT).entries],
                         ["The Shell, in Full", "External Guide"])
        self.assertTrue(self.module(EXTRAS).published)

    def test_in_sync_gives_no_changes(self):
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertEqual(self.suggestions(text), [])

    def test_added_link_is_item_add(self):
        self.module(TUT).entries.remove(self.item(TUT, "External Guide"))
        _, ops = self.generate()
        self.assertEqual([(o["op"], o["module"], o["title"]) for o in ops],
                         [("item.add", TUT, "External Guide")])

    def test_renamed_link_is_item_update(self):
        self.item(TUT, "The Shell, in Full").title = "Shell"
        _, ops = self.generate()
        self.assertEqual([o["op"] for o in ops], ["item.update"])
        self.assertEqual((ops[0]["title"], ops[0]["rename"]), ("Shell", "The Shell, in Full"))

    def test_changed_url_is_item_update(self):
        self.item(TUT, "The Shell, in Full").external_url = HOMEPAGE + "/Tutorials/Old"
        _, ops = self.generate()
        self.assertEqual(ops, [{"op": "item.update", "module": TUT, "title": "The Shell, in Full",
                                "url": HOMEPAGE + "/Tutorials/Shell"}])

    def test_removed_link_is_commented_remove_and_unmanaged(self):
        self.module(TUT).create_module_item({"title": "Old", "type": "ExternalUrl",
                                             "external_url": "https://example.org/o",
                                             "published": True})
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertEqual(self.suggestions(text), ["#   - op: item.remove"])
        self.assertIn("UNMANAGED item", self.stderr)

    def test_reorder_is_only_suggested(self):
        entries = self.module(TUT).entries
        entries.reverse()
        for number, entry in enumerate(entries, 1):
            entry.position = number
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertTrue(self.suggestions(text))
        self.assertTrue(all(s == "#   - op: item.move" for s in self.suggestions(text)))

    def test_missing_category_module_is_module_create(self):
        self.course.modules.remove(self.module(EXTRAS))
        _, ops = self.generate()
        self.assertEqual(ops, [{"op": "module.create", "name": EXTRAS, "position": 5,
                                "published": True}])

    def test_renamed_category_is_create_plus_commented_delete(self):
        self.module(EXTRAS).name = "Bonus"
        text, ops = self.generate()
        self.assertEqual([(o["op"], o["name"]) for o in ops], [("module.create", EXTRAS)])
        self.assertEqual(self.suggestions(text)[-1:], ["#   - op: module.delete"])

    def test_course_without_the_key_is_unchanged(self):
        plan = self.plan(base.SYLLABUS)
        self.assertEqual([m["name"] for m in plan["modules"]],
                         ["Resources", base.INTRO, base.RECURSION])
        self.assertTrue(all(m["tag"] != "category" for m in plan["modules"]))
        # byte-identical generate output for a shell deployed without the key
        self.course = None
        base.GenerateModulesTests.deploy(self, base.SYLLABUS)
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("# No drift: Canvas matches the repository.", text)
        self.assertNotIn(TUT, text)


if __name__ == "__main__":
    unittest.main()
