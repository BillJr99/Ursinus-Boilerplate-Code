"""Offline checks for --generate's modules-page comparison. Also runnable with Python.

A fake course stands in for Canvas. The "in sync" shell is built by running the real
deploy (ursinus_canvas.process_markdown) against it, so these tests also hold the deploy
and --generate to the same plan. Needs canvasapi, python-frontmatter, pytz, requests,
PyYAML, and python-dateutil installed; nothing contacts Canvas.
"""
import contextlib
import copy
import io
import itertools
import os
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import yaml

import sys

# These tests live in course/ursinus_inline_changes/ beside the tool; the Canvas modules it uses
# (ursinus_canvas.py and friends) stay in course/, this folder's parent.
_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.dirname(_HERE), _HERE):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

import ursinus_canvas as deploy
import ursinus_canvas_inline_changes as changes

HOMEPAGE = "https://example.edu/course"

SYLLABUS = """---
info:
  course_number: CS 100
  course_title: Testing
  course_start_date: 2026/08/24
  course_end_date: 2026/12/11
  course_homepage: %s
  class_notebook: https://onenote.example/notebook
  late_penalty_per_period: 10
  late_penalty_period: day
  class_meets_days:
    isM: true
    isT: false
    isW: true
    isR: false
    isF: false
    isS: false
    isU: false
  class_meets_locations: []
schedule:
  - week: 0
    date: 0
    title: Introduction
    link: activities/intro
    deliverables:
      - dtitle: "Written Assignment: Essay Handed Out"
        dlink: assignments/essay
    readings:
      - rtitle: Chapter 1
        rlink: https://example.org/ch1
      - rtitle: Think about it
  - week: 0
    date: 1
    title: Recursion
    deliverables:
      - dtitle: "Written Assignment: Essay Due"
        dlink: assignments/essay
        points: 50
      - dtitle: "Lab 1 due"
        points: 10
    readings:
      - rtitle: Chapter 2
        rlink: readings/ch2
      - rtitle: Style guide
        rlink: https://example.org/style
        module: resource
---
""" % HOMEPAGE

INTRO = "Mon, Aug 24, 2026 - Introduction"
RECURSION = "Wed, Aug 26, 2026 - Recursion"
ESSAY = "Written Assignment: Essay"
LAB = "Lab 1 due"     # a lowercase " due" stays on the name, in the deploy and here alike

_ids = itertools.count(100)


class FakeModule:
    """A Canvas module, as both canvasapi callers in this repo use one."""

    def __init__(self, name, published=False):
        self.id, self.name, self.published = next(_ids), name, published
        self.position = None
        self.entries = []

    def create_module_item(self, module_item):
        fields = dict(module_item)
        position = fields.pop("position", None)
        item = SimpleNamespace(id=next(_ids), **fields)
        item.delete = lambda: self.entries.remove(item)
        item.edit = lambda module_item: [setattr(item, k, v) for k, v in module_item.items()]
        index = len(self.entries) if position is None else int(position) - 1
        self.entries.insert(index, item)
        for number, entry in enumerate(self.entries, 1):
            entry.position = number
        return item

    def get_module_items(self):
        return list(self.entries)

    def edit(self, module):
        for key, value in module.items():
            setattr(self, key, value)


class FakeAssignment(SimpleNamespace):
    def edit(self, assignment):
        self.edits.append(assignment.copy())
        for key, value in assignment.items():
            setattr(self, key, value)

    def get_submissions(self, **kwargs):
        return []


class FakeTopic(SimpleNamespace):
    """A graded discussion topic; its grade and dates live on its assignment."""

    def __init__(self, course, assignment, fields):
        super().__init__(id=next(_ids), title=fields["title"], message=fields.get("message"),
                         published=fields.get("published"), lock_at=fields.get("lock_at"),
                         assignment_id=assignment.id, assignment=assignment,
                         discussion_subentry_count=0, updates=[], deleted=False)
        self._course = course

    def update(self, **fields):
        self.updates.append(fields)
        block = fields.pop("assignment", {})
        for key, value in fields.items():
            setattr(self, key, value)
        for key, value in block.items():
            setattr(self.assignment, key, value)
        if "title" in fields:
            self.assignment.name = fields["title"]

    def delete(self):
        self._course.topics.remove(self)
        self._course.assignments.remove(self.assignment)
        self.deleted = True


class FakeCourse:
    id, name = 4242, "CS 100 Testing"

    def __init__(self):
        self.modules, self.assignments, self.topics = [], [], []
        self.categories = []
        self.category_reads = 0

    def get_group_categories(self):
        self.category_reads += 1
        return iter(self.categories)

    def create_group_category(self, name):
        category = SimpleNamespace(id=next(_ids), name=name)
        self.categories.append(category)
        return category

    def get_assignments(self):
        return iter(self.assignments)

    def get_assignment(self, assignment_id):
        return next(a for a in self.assignments if a.id == assignment_id)

    def update(self, **kwargs):
        pass

    def create_module(self, inputdict):
        module = FakeModule(inputdict["name"], inputdict.get("published", False))
        self.modules.append(module)
        return module

    def get_modules(self):
        return iter(self.modules)

    def get_discussion_topics(self):
        return iter(self.topics)

    def get_discussion_topic(self, topic_id):
        return next(t for t in self.topics if t.id == topic_id)

    def create_discussion_topic(self, **fields):
        """A graded topic, plus the assignment Canvas keeps for its grade and dates."""
        block = fields.get("assignment") or {}
        assignment = FakeAssignment(id=next(_ids), name=fields["title"],
                                    due_at=block.get("due_at"), lock_at=block.get("lock_at"),
                                    points_possible=block.get("points_possible"),
                                    description=None, group_category_id=None,
                                    has_submitted_submissions=False, edits=[])
        self.assignments.append(assignment)
        topic = FakeTopic(self, assignment, fields)
        self.topics.append(topic)
        return topic

    def create_assignment(self, inputdict):
        assignment = FakeAssignment(id=next(_ids), name=inputdict["name"],
                                    unlock_at=inputdict.get("unlock_at"),
                                    due_at=inputdict.get("due_at"),
                                    lock_at=inputdict.get("lock_at"),
                                    points_possible=inputdict.get("points_possible"),
                                    description=inputdict.get("description"),
                                    group_category_id=inputdict.get("group_category_id"),
                                    has_submitted_submissions=False,
                                    edits=[])
        self.assignments.append(assignment)
        return assignment


def quiet(*names):
    """Patch out every deploy step that is not modules or assignments."""
    return [patch.object(deploy, name, return_value=None) for name in names]


class GenerateModulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.makedirs(os.path.join(self.tmp.name, "_pages"))
        self.syllabus = os.path.join(self.tmp.name, "_pages", "syllabus.md")
        here = os.getcwd()
        os.chdir(self.tmp.name)            # no stray _config.yml is read
        self.addCleanup(os.chdir, here)

        network = patch("socket.socket.connect", side_effect=AssertionError("no network"))
        network.start()
        self.addCleanup(network.stop)
        for patcher in quiet("delete_old_data", "add_discussion_topic", "create_calendar_event",
                             "create_late_policy", "reconcile_attendance_grade",
                             "add_assignments_to_groups", "delete_assignment_group_by_name",
                             "create_assignmentgroup", "create_rubric"):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.deploy(SYLLABUS)

    def deploy(self, text, **kwargs):
        """The shell a full deploy writes from this syllabus."""
        with open(self.syllabus, "w", encoding="utf-8") as fh:
            fh.write(text)
        self.course = FakeCourse()
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.process_markdown(self.syllabus, None, self.course, self.course.id, HOMEPAGE, **kwargs)

    # -- helpers -----------------------------------------------------------

    def canvas(self):
        canvas = changes.Canvas.__new__(changes.Canvas)
        canvas.course = self.course
        canvas._assignments = list(self.course.assignments)
        canvas._modules = list(self.course.modules)
        canvas._groups, canvas._items, canvas._lock_at = None, {}, False
        canvas.modules_enabled, canvas.last_class_date, canvas.unfiled = True, None, []
        return canvas

    def generate(self, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(changes.generate(self.canvas(), self.syllabus, **kwargs), 0)
        text = out.getvalue()
        self.stderr = err.getvalue()
        doc = yaml.safe_load(text)
        # Suggestions must stay valid YAML once uncommented.
        uncommented = "\n".join(line[2:] if line.startswith("#   ") else line
                                 for line in text.splitlines())
        self.assertIsInstance(yaml.safe_load(uncommented)["changes"] or [], list)
        return text, doc["changes"] or []

    def module(self, name):
        return next(m for m in self.course.modules if m.name == name)

    def item(self, module, title):
        return next(i for i in self.module(module).entries if i.title == title)

    @staticmethod
    def suggestions(text):
        return [line for line in text.splitlines() if line.startswith("#   - op:")]

    # -- the deploy and the plan agree ---------------------------------------

    def test_cs374_proposal_opens_on_project_handout(self):
        name = "Team Language Project: Proposal and Team Charter"
        text = SYLLABUS.replace(ESSAY + " Handed Out", "Team Language Project Handed Out")
        text = text.replace(ESSAY + " Due", name + " Due")
        self.deploy(text)
        self.assertTrue(all(a.unlock_at is None for a in self.course.assignments))
        self.deploy(text.replace("CS 100", "CS374"))
        proposal = next(a for a in self.course.assignments if a.name == name)
        self.assertEqual(proposal.unlock_at, "2026-08-24T04:00:00Z")
        self.assertEqual(self.generate()[1], [])
        proposal.unlock_at = None
        self.assertEqual(self.generate()[1], [{"op": "assignment.update", "name": name,
                                             "unlock": "2026-08-24T04:00:00Z"}])
        self.course.assignments.remove(proposal)
        create = next(op for op in self.generate()[1] if op["op"] == "assignment.create")
        self.assertEqual(create["unlock"], "2026-08-24T04:00:00Z")

    def test_deploy_writes_exactly_the_plan(self):
        with contextlib.redirect_stdout(io.StringIO()):
            plan = changes.deploy_module_plan(self.syllabus)
        self.assertEqual([m["name"] for m in plan["modules"]],
                         ["Resources", INTRO, RECURSION])
        self.assertEqual([m.name for m in self.course.modules],
                         [m["name"] for m in plan["modules"]])
        for planned, live in zip(plan["modules"], self.course.modules):
            got = [{k: v for k, v in vars(i).items()
                    if k not in ("id", "position", "delete", "edit", "content_id")}
                   for i in live.entries]
            self.assertEqual(got, [e["payload"] for e in planned["items"]], planned["name"])
        reading = self.item(INTRO, "Chapter 1")
        self.assertEqual((reading.type, reading.new_tab, reading.published),
                         ("ExternalUrl", True, True))

    # -- generate ------------------------------------------------------------

    def test_in_sync_shell_yields_no_changes(self):
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("# No drift: Canvas matches the repository.", text)
        self.assertEqual(self.suggestions(text), [])

    def test_missing_reading_yields_one_item_add_with_the_deploy_fields(self):
        self.module(RECURSION).entries.remove(self.item(RECURSION, "Chapter 2"))
        text, ops = self.generate()
        self.assertEqual(ops, [{
            "op": "item.add", "module": RECURSION, "title": "Chapter 2",
            "type": "ExternalUrl", "url": HOMEPAGE + "/readings/ch2", "new_tab": True,
            "position": 3, "published": True}])
        self.assertEqual(self.suggestions(text), [])

    def test_changed_url_yields_an_item_update(self):
        self.item(INTRO, "Chapter 1").external_url = "https://example.org/old"
        text, ops = self.generate()
        self.assertEqual(ops, [{"op": "item.update", "module": INTRO, "title": "Chapter 1",
                                "url": "https://example.org/ch1"}])
        self.assertIn("Canvas has https://example.org/old", text)

    def test_unpublished_item_is_only_suggested_and_retitled_link_is_active(self):
        self.item(INTRO, "Think about it").published = False
        self.item(INTRO, "Chapter 1").title = "Ch. 1"
        text, ops = self.generate()
        self.assertEqual(ops, [{"op": "item.update", "module": INTRO, "title": "Ch. 1",
                                "rename": "Chapter 1"}])
        self.assertIn("is unpublished in Canvas; publish?", text)
        self.assertEqual(self.suggestions(text), ["#   - op: item.update"])

    def test_extra_live_item_is_only_a_commented_remove(self):
        self.module(INTRO).create_module_item({"title": "Bonus", "type": "SubHeader",
                                               "published": True})
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertEqual(self.suggestions(text), ["#   - op: item.remove"])
        self.assertIn('#     title: "Bonus"', text)

    def test_unmanaged_hand_added_item_is_reported_on_stderr_not_removed(self):
        self.module(INTRO).create_module_item({"title": "Bonus", "type": "ExternalUrl",
                                               "external_url": "https://example.org/x",
                                               "published": True})
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("UNMANAGED item", self.stderr)
        self.assertIn("Bonus", self.stderr)
        self.assertEqual(self.suggestions(text), ["#   - op: item.remove"])

    def test_removed_reading_is_added_back_and_renamed_reading_is_renamed(self):
        self.module(INTRO).entries.remove(self.item(INTRO, "Chapter 1"))
        self.item(RECURSION, "Chapter 2").title = "Ch 2 old"
        _, ops = self.generate()
        self.assertEqual([o["op"] for o in ops], ["item.add", "item.update"])
        self.assertEqual(ops[0]["title"], "Chapter 1")
        self.assertEqual(ops[1]["rename"], "Chapter 2")

    def test_reading_in_the_wrong_module_is_add_plus_commented_remove(self):
        reading = self.item(RECURSION, "Chapter 2")
        self.module(RECURSION).entries.remove(reading)
        self.module(INTRO).entries.append(reading)
        text, ops = self.generate()
        self.assertEqual([(o["op"], o["module"], o["title"]) for o in ops],
                         [("item.add", RECURSION, "Chapter 2")])
        self.assertEqual(self.suggestions(text), ["#   - op: item.remove"])
        self.assertIn("UNMANAGED item", self.stderr)

    def test_extra_live_module_is_only_a_commented_delete(self):
        self.course.modules.append(FakeModule("Fri, Aug 28, 2026 - Extra", True))
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertEqual(self.suggestions(text), ["#   - op: module.delete"])

    def test_missing_module_yields_module_create_and_commented_items(self):
        self.course.modules.remove(self.module(RECURSION))
        text, ops = self.generate()
        self.assertEqual(ops, [{"op": "module.create", "name": RECURSION, "position": 3,
                                "published": True}])
        # its items wait for a second pass, the assignment's item among them
        self.assertEqual(self.suggestions(text), ["#   - op: item.add"] * 3)
        self.assertIn('#     content: "%s"' % ESSAY, text)

    def test_renamed_module_is_matched_by_date_and_renamed(self):
        self.module(RECURSION).name = "Wed, Aug 26, 2026 - Recursion (moved)"
        _, ops = self.generate()
        self.assertEqual(ops, [{"op": "module.update",
                                "name": "Wed, Aug 26, 2026 - Recursion (moved)",
                                "rename": RECURSION}])

    def test_reorder_is_only_suggested(self):
        entries = self.module(INTRO).entries
        entries.reverse()
        for number, entry in enumerate(entries, 1):
            entry.position = number
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertTrue(self.suggestions(text))
        self.assertTrue(all(s == "#   - op: item.move" for s in self.suggestions(text)))

    def test_assignments_are_unaffected(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        essay.points_possible = 40
        with_modules, ops = self.generate()
        without_modules, ops_without = self.generate(modules=False)
        self.assertEqual(ops, ops_without)
        self.assertEqual(ops, [{"op": "assignment.update", "name": ESSAY, "points": 50}])
        self.assertIn("--no-modules: the modules page was not compared", without_modules)

    def test_assignment_being_created_is_not_filed_twice(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        self.course.assignments.remove(essay)
        for module in self.course.modules:
            module.entries = [e for e in module.entries
                              if not (getattr(e, "content_id", None) == essay.id
                                      or e.title.endswith("Handed Out"))]
        text, ops = self.generate()
        self.assertEqual([op["op"] for op in ops], ["assignment.create"])
        self.assertEqual(self.suggestions(text), [])

    def test_generated_document_resolves_and_applies(self):
        self.module(RECURSION).entries.remove(self.item(RECURSION, "Chapter 2"))
        self.item(INTRO, "Chapter 1").external_url = "https://example.org/old"
        text, _ = self.generate()
        parsed = changes.parse_document(text)
        changes.check_dependencies(parsed)
        canvas = self.canvas()
        with patch.object(changes, "sleep_for_rate_limit"), \
                contextlib.redirect_stdout(io.StringIO()):
            actions = [changes.plan_operation(canvas, c)[1] for c in parsed]
            edits = []
            self.item(INTRO, "Chapter 1").edit = lambda module_item: edits.append(module_item)
            for action in actions:
                action()
        added = self.item(RECURSION, "Chapter 2")
        self.assertEqual((added.position, added.new_tab, added.external_url),
                         (3, True, HOMEPAGE + "/readings/ch2"))
        self.assertEqual(edits, [{"external_url": "https://example.org/ch1"}])


    @staticmethod
    def group_syllabus(flag="true"):
        return SYLLABUS.replace('        points: 50', '        points: 50\n        group: ' + flag)

    def set_group_syllabus(self):
        with open(self.syllabus, "w", encoding="utf-8") as fh:
            fh.write(self.group_syllabus())

    def test_deploy_fractional_points(self):
        self.deploy(SYLLABUS.replace("points: 50", 'points: "2.5"')
                    .replace("points: 10", "points: 22.5"))
        self.assertEqual({a.name: a.points_possible for a in self.course.assignments},
                         {ESSAY: 2.5, LAB: 22.5})

    def test_deploy_group_assignment_uses_category_and_false_does_not_read_categories(self):
        self.deploy(self.group_syllabus("false"))
        self.assertEqual(self.course.category_reads, 0)
        self.deploy(self.group_syllabus(), group_set="Studio teams")
        self.assertEqual([category.name for category in self.course.categories], ["Studio teams"])
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        lab = next(a for a in self.course.assignments if a.name == LAB)
        self.assertEqual(essay.group_category_id, self.course.categories[0].id)
        self.assertIsNone(lab.group_category_id)

    def test_deploy_skipping_assignments_does_not_touch_group_sets(self):
        with patch.object(deploy, "skipassignments", True):
            self.deploy(self.group_syllabus())
        self.assertEqual(self.course.category_reads, 0)
        self.assertFalse(self.course.categories)
        self.assertFalse(self.course.assignments)

    def test_group_syllabus_rejects_strings_before_writes(self):
        with self.assertRaisesRegex(ValueError, "YAML boolean"):
            self.deploy(self.group_syllabus('"false"'))
        self.assertFalse(self.course.modules)
        self.assertFalse(self.course.categories)

    def test_generated_group_update_creates_set_only_on_apply_and_settles(self):
        self.set_group_syllabus()
        text, ops = self.generate(modules=False)
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        self.assertEqual(ops, [{"op": "assignment.update", "name": ESSAY, "id": essay.id,
                                "group": True, "group_set": "Project Groups"}])
        canvas = self.canvas()
        canvas.modules_enabled = False
        lines, apply = changes.plan_operation(canvas, changes.parse_document(text)[0])
        self.assertIn("create group set on apply", "\n".join(lines))
        self.assertFalse(self.course.categories)
        self.assertFalse(essay.edits)
        with patch.object(changes, "sleep_for_rate_limit"):
            apply()
        self.assertEqual(essay.edits, [{"group_category_id": self.course.categories[0].id}])
        self.assertEqual(self.generate(modules=False)[1], [])

    def test_generated_group_creation_is_carried_and_read_back(self):
        self.set_group_syllabus()
        self.course.assignments = [a for a in self.course.assignments if a.name != ESSAY]
        text, ops = self.generate(modules=False)
        self.assertEqual(ops[0]["op"], "assignment.create")
        self.assertIs(ops[0]["group"], True)
        canvas = self.canvas()
        canvas.modules_enabled = False
        _, apply = changes.plan_operation(canvas, changes.parse_document(text)[0])
        with patch.object(changes, "sleep_for_rate_limit"):
            apply()
        created = next(a for a in self.course.assignments if a.name == ESSAY)
        self.assertEqual(created.group_category_id, self.course.categories[0].id)

    def test_group_update_refuses_submissions_before_any_category_write(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        essay.has_submitted_submissions = True
        change = {"op": "assignment.update", "id": essay.id, "group": True, "_index": 1}
        with self.assertRaisesRegex(ValueError, "has submissions"):
            changes.plan_operation(self.canvas(), change)
        self.assertFalse(essay.edits)
        self.assertFalse(self.course.categories)

    def test_group_update_refuses_an_existing_other_set_before_writing(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        essay.group_category_id = 404
        change = {"op": "assignment.update", "id": essay.id, "group": True, "_index": 1}
        with self.assertRaisesRegex(ValueError, "a different group set"):
            changes.plan_operation(self.canvas(), change)
        self.assertFalse(essay.edits)
        self.assertFalse(self.course.categories)

    def test_group_update_refuses_a_planned_name_or_category_change(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        category = self.course.create_group_category("Project Groups")
        change = {"op": "assignment.update", "id": essay.id, "group": True, "_index": 1}
        _, apply = changes.plan_operation(self.canvas(), change)
        changed = copy.copy(essay)
        changed.name = "Renamed"
        with patch.object(self.course, "get_assignment", return_value=changed):
            with self.assertRaisesRegex(ValueError, "assignment changed"):
                apply()
        self.course.categories = [SimpleNamespace(id=category.id + 1, name=category.name)]
        with self.assertRaisesRegex(ValueError, "group set changed"):
            apply()
        self.assertFalse(essay.edits)

    def test_group_update_requires_readback(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        change = {"op": "assignment.update", "id": essay.id, "group": True, "_index": 1}
        _, apply = changes.plan_operation(self.canvas(), change)
        with patch.object(changes, "sleep_for_rate_limit"), patch.object(essay, "edit"):
            with self.assertRaisesRegex(ValueError, "did not verify"):
                apply()

    def test_ambiguous_category_refuses_before_deployment_writes(self):
        course = FakeCourse()
        course.create_group_category("Project Groups")
        course.create_group_category("Project Groups")
        self.set_group_syllabus()
        with self.assertRaisesRegex(ValueError, "multiple Canvas group sets"):
            deploy.process_markdown(self.syllabus, None, course, course.id, HOMEPAGE)
        self.assertFalse(course.modules)
        self.assertFalse(course.assignments)

    def test_inline_false_leaves_categories_alone_and_string_still_means_gradebook_group(self):
        canvas = self.canvas()
        canvas.modules_enabled = False
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        change = {"op": "assignment.update", "id": essay.id, "group": False, "_index": 1}
        changes.plan_operation(canvas, change)[1]()
        self.assertEqual(self.course.category_reads, 0)
        self.assertFalse(essay.edits)
        with patch.object(canvas, "find_group", return_value=SimpleNamespace(id=12, name="Labs")):
            payload, _, _ = changes.assignment_payload(canvas, {"group": "Labs"})
        self.assertEqual(payload, {"assignment_group_id": 12})

    def test_inline_group_submissions_and_gradebook_group_share_one_operation(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        change = changes.parse_document(
            "- op: assignment.update\n  id: %s\n  group: true\n  assignment_group: Projects\n" % essay.id
        )[0]
        canvas = self.canvas()
        canvas.modules_enabled = False
        with patch.object(canvas, "find_group", return_value=SimpleNamespace(id=12, name="Projects")):
            _, apply = changes.plan_operation(canvas, change)
        with patch.object(changes, "sleep_for_rate_limit"):
            apply()
        self.assertEqual(essay.edits, [{
            "assignment_group_id": 12, "group_category_id": self.course.categories[0].id,
        }])

    def test_inline_duplicate_group_fields_are_refused(self):
        with self.assertRaises(SystemExit):
            changes.parse_document(
                "- op: assignment.create\n  name: Example\n  group: Projects\n  group: true\n"
            )

    def test_inline_apply_refuses_externally_created_group_set(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        change = {"op": "assignment.update", "id": essay.id, "group": True, "_index": 1}
        _, apply = changes.plan_operation(self.canvas(), change)
        self.course.create_group_category("Project Groups")
        with patch.object(changes, "sleep_for_rate_limit"):
            with self.assertRaisesRegex(ValueError, "group set appeared since planning"):
                apply()
        self.assertFalse(essay.edits)

    def test_inline_apply_reuses_group_set_created_in_same_run(self):
        canvas = self.canvas()
        plan = ("Project Groups", None)
        first = changes.apply_assignment_group_set(canvas, plan)
        self.assertEqual(changes.apply_assignment_group_set(canvas, plan), first)
        self.assertEqual(len(self.course.categories), 1)

    # -- review findings (one test each) --------------------------------------

    def test_1_new_session_cannot_steal_a_module_matched_by_name(self):
        live = FakeModule("Mon, Nov 03, 2025 - Topic Y", True)
        plan = [{"name": "Mon, Nov 03, 2025 - Topic X", "tag": None},
                {"name": "Mon, Nov 03, 2025 - Topic Y", "tag": None}]
        pairs, leftover, by_date = changes.match_modules(changes.Canvas, plan, [live])
        self.assertEqual([hit for _, hit in pairs], [None, live])
        self.assertEqual((leftover, by_date), ([], set()))

    def test_1_date_fallback_needs_one_planned_and_one_live_module(self):
        a, b = FakeModule("Mon, Nov 03, 2025 - A", True), FakeModule("Mon, Nov 03, 2025 - B", True)
        plan = [{"name": "Mon, Nov 03, 2025 - C", "tag": None}]
        pairs, _, _ = changes.match_modules(changes.Canvas, plan, [a, b])
        self.assertEqual(pairs[0][1], None)
        pairs, _, by_date = changes.match_modules(changes.Canvas, plan, [a])
        self.assertIs(pairs[0][1], a)
        self.assertEqual(by_date, {id(plan[0])})

    def test_1_topics_shifted_a_day_are_only_suggested(self):
        self.module(RECURSION).name = "Wed, Aug 26, 2026 - Introduction"
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("#   - op: module.update", self.suggestions(text))
        self.assertIn("topics may have moved", text)

    def test_1_many_date_renames_are_only_suggested(self):
        self.module(RECURSION).name = "Wed, Aug 26, 2026 - Something else"
        with patch.object(changes, "DATE_RENAME_LIMIT", 0):
            text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("match the plan only by date", text)

    def test_2_unpublished_module_and_assignment_item_are_only_suggested(self):
        self.module(RECURSION).published = False
        self.item(RECURSION, ESSAY).published = False
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("is unpublished in Canvas; publish?", text)
        self.assertIn("publishing it publishes the assignment too", text)
        self.assertEqual(sorted(self.suggestions(text)),
                         ["#   - op: item.update", "#   - op: module.update"])

    def test_3_urls_are_compared_normalized(self):
        self.item(RECURSION, "Chapter 2").external_url = "HTTPS://Example.EDU/course/readings/ch%32/"
        _, ops = self.generate()
        self.assertEqual(ops, [])

    def test_3_homepage_mismatch_holds_back_every_url_update(self):
        for module in self.course.modules:
            for entry in module.entries:
                url = getattr(entry, "external_url", "") or ""
                if url.startswith(HOMEPAGE):
                    entry.external_url = url.replace(HOMEPAGE, "https://other.example/c")
        text, ops = self.generate()
        self.assertEqual([op for op in ops if op["op"] == "item.update"], [])
        self.assertIn("Link updates held back", text)
        self.assertIn("--homepage", self.stderr)
        # passing --homepage says the comparison is deliberate, so the updates are active
        _, ops = self.generate(homepage=HOMEPAGE)
        self.assertTrue([op for op in ops if op["op"] == "item.update"])

    def test_3_many_url_updates_are_held_back(self):
        self.item(INTRO, "Chapter 1").external_url = "https://example.org/old"
        with patch.object(changes, "URL_UPDATE_LIMIT", 0):
            text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("likelier a homepage mismatch", text)

    def test_4_assignment_item_moved_by_hand_is_only_suggested_back(self):
        essay = self.item(RECURSION, ESSAY)
        self.module(RECURSION).entries.remove(essay)
        self.module(INTRO).entries.append(essay)
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn('#     to_module: "%s"' % RECURSION, text)

    def test_5_empty_resource_link_is_skipped_with_a_comment(self):
        self.deploy(SYLLABUS.replace("  late_penalty_per_period", '  chatlink: ""\n  late_penalty_per_period'))
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("has no link in the syllabus", text)
        resources = self.module("Resources")
        resources.entries.remove(self.item("Resources", "Access the Class Group Chat"))
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("skipped", text)

    def test_6_positions_are_left_off_when_an_assignment_op_touches_the_module(self):
        next(a for a in self.course.assignments if a.name == ESSAY).due_at = "2026-09-03T03:59:59Z"
        self.module(RECURSION).entries.remove(self.item(RECURSION, "Chapter 2"))
        text, ops = self.generate()
        self.assertEqual([op["op"] for op in ops], ["assignment.due", "item.add"])
        self.assertNotIn("position", ops[1])
        self.assertIn("so this is appended", text)

    # -- near-duplicate notes are retitled in place ------------------------------

    def note(self, module, title):
        return self.module(module).create_module_item({"title": title, "type": "SubHeader",
                                                       "published": True})

    def test_reworded_note_is_one_rename_not_an_add_plus_unaccounted(self):
        new = ("Preview of the Essay 2 Assignment Sheet and Sample Student Essays; in-class "
               "brainstorming workshop.  The assignment sheet is formally handed out Thursday")
        old = "Essay 2 Assignment Sheet and Sample Student Essays; in-class brainstorming workshop"
        self.deploy(SYLLABUS.replace("      - rtitle: Think about it\n",
                                     "      - rtitle: Think about it\n      - rtitle: %s\n" % new.replace(":", "")))
        self.item(INTRO, "Think about it")
        entry = self.item(INTRO, new.replace(":", ""))
        entry.title = old
        text, ops = self.generate()
        self.assertEqual(ops, [{"op": "item.update", "module": INTRO, "title": old,
                                "rename": new}])
        self.assertEqual(self.suggestions(text), [])
        self.assertNotIn("UNMANAGED", self.stderr)

    def test_note_with_one_changed_date_is_one_rename(self):
        want = "Read God Is Red before your first draft is due on 12/3."
        self.deploy(SYLLABUS.replace("      - rtitle: Think about it\n",
                                     "      - rtitle: Think about it\n      - rtitle: %s\n" % want))
        self.item(INTRO, want).title = "Read God Is Red before your first draft is due on 12/1."
        text, ops = self.generate()
        self.assertEqual([(o["op"], o["rename"]) for o in ops], [("item.update", want)])
        self.assertEqual(self.suggestions(text), [])

    def test_unrelated_note_is_still_an_add_and_an_unaccounted_suggestion(self):
        self.item(INTRO, "Think about it").title = "Bring a laptop and a charger to the lab"
        text, ops = self.generate()
        self.assertEqual([o["op"] for o in ops], ["item.add"])
        self.assertEqual(self.suggestions(text), ["#   - op: item.remove"])

    def test_two_near_duplicate_candidates_fall_back_to_add_plus_suggestion(self):
        want = "Read God Is Red before your first draft is due on 12/3."
        self.deploy(SYLLABUS.replace("      - rtitle: Think about it\n",
                                     "      - rtitle: Think about it\n      - rtitle: %s\n" % want))
        self.item(INTRO, want).title = "Read God Is Red before your first draft is due on 12/1."
        self.note(INTRO, "Read God Is Red before your first draft is due on 12/2.")
        text, ops = self.generate()
        self.assertEqual([o["op"] for o in ops], ["item.add"])
        self.assertEqual(len(self.suggestions(text)), 2)

    def test_near_duplicate_in_another_module_is_never_matched(self):
        want = "Read God Is Red before your first draft is due on 12/3."
        self.deploy(SYLLABUS.replace("      - rtitle: Think about it\n",
                                     "      - rtitle: Think about it\n      - rtitle: %s\n" % want))
        item = self.item(INTRO, want)
        self.module(INTRO).entries.remove(item)
        self.note(RECURSION, "Read God Is Red before your first draft is due on 12/1.")
        _, ops = self.generate()
        self.assertEqual([(o["op"], o["module"]) for o in ops], [("item.add", INTRO)])

    def test_near_duplicate_notes_rule(self):
        near = changes.near_duplicate_notes
        self.assertTrue(near("Due on 12/1 for everyone in class", "Due on 12/3 for everyone in class"))
        self.assertTrue(near("Sample essays and workshop", "Sample essays and workshop today, in class"))
        self.assertFalse(near("Bonus", "Bring a laptop"))
        self.assertFalse(near("", ""))

    def test_7_suggestions_only_document_is_block_yaml_and_applies_as_a_no_op(self):
        self.module(INTRO).create_module_item({"title": "Bonus", "type": "SubHeader",
                                               "published": True})
        text, _ = self.generate()
        self.assertNotIn("changes: []", text)
        self.assertIn("\nchanges:\n", text)
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as stop:
                changes.parse_document(text)
        self.assertEqual(stop.exception.code, 0)

    def test_8_lowercase_due_names_match_the_deploy(self):
        self.assertIn(LAB, [a.name for a in self.course.assignments])
        expected, _ = changes.syllabus_expectations(self.syllabus)
        self.assertIn(LAB, expected)
        self.assertNotIn("Lab 1", expected)
        _, ops = self.generate()
        self.assertEqual(ops, [])


    # -- re-review: adding to what is hidden ---------------------------------

    def test_add_into_an_unpublished_module_is_only_suggested_and_not_counted(self):
        self.module(RECURSION).published = False
        self.module(RECURSION).entries.remove(self.item(RECURSION, "Chapter 2"))
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("is unpublished in Canvas; adding", text)
        self.assertIn("#   - op: item.add", self.suggestions(text))
        self.assertIn("# items:      0 to add,", text)

    def test_add_of_an_unpublished_assignment_item_is_only_suggested(self):
        essay = next(a for a in self.course.assignments if a.name == ESSAY)
        essay.published = False
        self.module(RECURSION).entries.remove(self.item(RECURSION, ESSAY))
        text, ops = self.generate()
        self.assertEqual(ops, [])
        self.assertIn("would publish it", text)
        self.assertIn("# items:      0 to add,", text)

    def test_missing_module_items_are_not_counted_as_adds(self):
        self.course.modules.remove(self.module(RECURSION))
        text, _ = self.generate()
        self.assertIn("# items:      0 to add,", text)

    def test_item_add_leaves_the_module_published_state_unless_asked(self):
        module = self.module(RECURSION)
        module.published = False
        canvas = self.canvas()
        with patch.object(changes, "sleep_for_rate_limit"):
            lines, action = changes.plan_operation(canvas, {
                "op": "item.add", "module": RECURSION, "title": "Extra",
                "type": "SubHeader", "_index": 1})
            action()
            self.assertIs(module.published, False)
            self.assertIn("stays so", " ".join(lines))
            lines, action = changes.plan_operation(canvas, {
                "op": "item.add", "module": RECURSION, "title": "Extra 2",
                "type": "SubHeader", "publish_module": True, "_index": 2})
            action()
        self.assertIs(module.published, True)
        self.assertIn("and publish module", " ".join(lines))


class CanvasLikeModule(FakeModule):
    """Models what course 22336 showed: create_module_item ignores "published" (a new
    item starts unpublished), only item.edit sets it, and publishing a module publishes
    the items in it."""

    def create_module_item(self, module_item):
        fields = dict(module_item)
        fields.pop("published", None)
        item = super().create_module_item(fields)
        item.published = False

        def edit(module_item):
            if "published" in module_item:
                item.published = module_item["published"]
        item.edit = edit
        return item

    def edit(self, module):
        super().edit(module)
        if module.get("published"):
            for entry in self.entries:
                entry.published = True


class AddItemPublishTests(unittest.TestCase):
    def setUp(self):
        self.canvas = changes.Canvas.__new__(changes.Canvas)
        self.canvas._items, self.canvas.unfiled = {}, []
        self.module = CanvasLikeModule("Wed, Aug 26, 2026 - Recursion", published=True)
        self.canvas._modules = [self.module]
        sleep = patch.object(changes, "sleep_for_rate_limit")
        sleep.start()
        self.addCleanup(sleep.stop)

    def add(self, change):
        change = dict({"op": "item.add", "module": self.module.name, "type": "ExternalUrl",
                       "url": "https://example.org/r", "_index": 1}, **change)
        with contextlib.redirect_stdout(io.StringIO()):
            _, action = changes.plan_operation(self.canvas, change)
            action()
        return next(i for i in self.module.entries if i.title == change["title"])

    def test_item_add_into_a_published_module_ends_published(self):
        self.assertIs(self.add({"title": "Reading", "published": True}).published, True)

    def test_item_add_without_published_ends_published(self):
        self.assertIs(self.add({"title": "Reading"}).published, True)

    def test_item_add_published_false_stays_unpublished(self):
        self.assertIs(self.add({"title": "Hidden", "published": False}).published, False)
        self.assertIs(self.module.published, True)

    def test_filing_that_publishes_the_module_keeps_a_hidden_item_hidden(self):
        # the assignment.create filing and the item.move fallback both publish the module
        created = self.canvas.add_item(self.module, {"title": "A", "type": "Assignment",
                                                     "content_id": 7, "published": False})
        self.assertIs(created.published, False)
        created = self.canvas.add_item(self.module, {"title": "B", "type": "SubHeader",
                                                     "published": True})
        self.assertIs(created.published, True)

    def test_move_fallback_recreates_the_item_published(self):
        source = CanvasLikeModule("Source", published=True)
        old = source.create_module_item({"title": "Moved", "type": "SubHeader"})
        old.published = True
        self.canvas._modules.append(source)
        with contextlib.redirect_stderr(io.StringIO()):
            moved = self.canvas.move_item(old, source, self.module,
                                          changes.move_payload(old, "Moved"), keep_id=False)
        self.assertIs(moved.published, True)
        self.assertNotIn(old, source.entries)


class ItemOpsTests(unittest.TestCase):
    def test_item_ops_into_a_module_created_in_the_same_document_are_refused(self):
        doc = changes.parse_document(
            '{"changes": [{"op": "module.create", "name": "New"},'
            ' {"op": "item.add", "module": "New", "title": "x", "type": "SubHeader"}]}')
        with contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit):
                changes.check_dependencies(doc)
        self.assertIn("creates in this same run", err.getvalue())

    def test_item_update_rename_only_is_unchanged(self):
        self.assertEqual(changes.item_update_fields({"rename": " New "}), {"title": "New"})

    def test_item_update_requires_a_field(self):
        self.assertEqual(changes.item_update_fields({"title": "x"}), {})


LOCK_SYLLABUS = """---
info:
  course_number: CS 100
  course_title: Testing
  course_start_date: 2026/08/24
  course_end_date: 2026/12/11
  course_homepage: https://example.edu/course
  deliverable_lock_days: 10
  late_penalty_per_period: 10
  late_penalty_period: day
  class_meets_days:
    isM: true
    isT: false
    isW: true
    isR: false
    isF: false
    isS: false
    isU: false
  class_meets_locations: []
schedule:
  - week: 0
    date: 1
    title: Recursion
    deliverables:
      - dtitle: "Lab 2 Due"
      - dtitle: "Informal Writing 1 Due"
        dlink: assignments/informal1
        points: 20
        discussionboard: true
  - week: 15
    date: 1
    title: Wrap up
    deliverables:
      - dtitle: "Final Due"
---
"""

PAGE = """---
title: "Informal Writing: First Thoughts"
---
What surprised you this week?

Reply to two classmates.
"""

LAB_LOCK = "2026-09-06T03:59:59Z"       # Wed Aug 26 + 10 days = Sep 5, at the 11:59 PM EDT convention
FINAL_LOCK = "2026-12-12T04:59:59Z"     # Dec 9 + 10 days passes Dec 11, the last class day: capped


class LockAndDiscussionTests(unittest.TestCase):
    """deliverable_lock_days and discussionboard: true, through the deploy and the change tool."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.makedirs(os.path.join(self.tmp.name, "_pages", "assignments"))
        self.syllabus = os.path.join(self.tmp.name, "_pages", "syllabus.md")
        with open(os.path.join(self.tmp.name, "_pages", "assignments", "informal1.md"), "w") as fh:
            fh.write(PAGE)
        here = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, here)
        network = patch("socket.socket.connect", side_effect=AssertionError("no network"))
        network.start()
        self.addCleanup(network.stop)
        for patcher in quiet("delete_old_data", "add_discussion_topic", "create_calendar_event",
                             "create_late_policy", "reconcile_attendance_grade",
                             "add_assignments_to_groups", "delete_assignment_group_by_name",
                             "create_assignmentgroup", "create_rubric"):
            patcher.start()
            self.addCleanup(patcher.stop)
        sleep = patch.object(changes, "sleep_for_rate_limit")
        sleep.start()
        self.addCleanup(sleep.stop)

    def deploy(self, text):
        with open(self.syllabus, "w", encoding="utf-8") as fh:
            fh.write(text)
        self.course = FakeCourse()
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.process_markdown(self.syllabus, None, self.course, self.course.id, HOMEPAGE)

    def canvas(self, lock_days=None, last_class_date=None):
        canvas = changes.Canvas.__new__(changes.Canvas)
        canvas.course = self.course
        canvas._assignments = list(self.course.assignments)
        canvas._modules = list(self.course.modules)
        canvas._groups, canvas._items, canvas._lock_at = None, {}, False
        canvas._discussions = None
        canvas.modules_enabled, canvas.unfiled = True, []
        canvas.last_class_date, canvas.lock_days = last_class_date, lock_days
        return canvas

    def assignment(self, name):
        return next(a for a in self.course.assignments if a.name == name)

    def run_op(self, canvas, **change):
        change.setdefault("_index", 1)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            lines, action = changes.plan_operation(canvas, change)
            return lines, action()

    # -- the deploy ----------------------------------------------------------

    def test_deploy_locks_after_the_lock_days_and_caps_at_the_last_class_day(self):
        self.deploy(LOCK_SYLLABUS)
        self.assertEqual(self.assignment("Lab 2").lock_at, LAB_LOCK)
        self.assertEqual(self.assignment("Final").lock_at, FINAL_LOCK)

    def test_deploy_without_lock_days_locks_on_the_last_class_day(self):
        self.deploy(LOCK_SYLLABUS.replace("  deliverable_lock_days: 10\n", ""))
        self.assertEqual(self.assignment("Lab 2").lock_at, FINAL_LOCK)
        self.assertEqual(self.assignment("Final").lock_at, FINAL_LOCK)

    def test_lock_days_may_sit_at_the_top_of_the_front_matter(self):
        text = LOCK_SYLLABUS.replace("  deliverable_lock_days: 10\n", "")
        self.deploy(text.replace("info:\n", "deliverable_lock_days: 10\ninfo:\n", 1))
        self.assertEqual(self.assignment("Lab 2").lock_at, LAB_LOCK)

    def test_deploy_makes_a_graded_discussion_from_the_pages_file(self):
        self.deploy(LOCK_SYLLABUS)
        (topic,) = self.course.topics
        self.assertEqual(topic.title, "Informal Writing: First Thoughts")
        self.assertIn("What surprised you this week?", topic.message)
        self.assertIn("https://example.edu/course/assignments/informal1", topic.message)
        self.assertEqual((topic.assignment.points_possible, topic.assignment.due_at,
                          topic.assignment.lock_at), (20, "2026-08-27T03:59:59Z", "2026-09-06T03:59:59Z"))
        # not an assignment submission: nothing is named for the deliverable itself
        self.assertNotIn("Informal Writing 1", [a.name for a in self.course.assignments])
        item = self.item("Wed, Aug 26, 2026 - Recursion", "Informal Writing: First Thoughts")
        self.assertEqual((item.type, item.content_id), ("Discussion", topic.id))

    def item(self, module, title):
        mod = next(m for m in self.course.modules if m.name == module)
        return next(i for i in mod.entries if i.title == title)

    # -- --generate ------------------------------------------------------------

    def generate(self, canvas):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            changes.generate(canvas, self.syllabus, modules=False)
        return yaml.safe_load(out.getvalue())["changes"] or []

    def test_generate_is_quiet_for_a_deployed_shell(self):
        self.deploy(LOCK_SYLLABUS)
        self.assertEqual(self.generate(self.canvas()), [])

    def test_generate_creates_a_missing_discussion_and_locks_by_days(self):
        self.deploy(LOCK_SYLLABUS)
        self.course.topics.clear()
        self.course.assignments[:] = [a for a in self.course.assignments
                                      if a.name != "Informal Writing: First Thoughts"]
        ops = self.generate(self.canvas())
        self.assertEqual([o["op"] for o in ops], ["discussion.create"])
        self.assertEqual(ops[0]["page"], os.path.join("_pages", "assignments", "informal1.md"))
        self.assertEqual((ops[0]["name"], ops[0]["lock"]),
                         ("Informal Writing: First Thoughts", "2026-09-06T03:59:59Z"))

    def test_generate_moves_a_drifted_due_date_with_its_lock_date(self):
        self.deploy(LOCK_SYLLABUS)
        self.assignment("Lab 2").due_at = "2026-08-20T03:59:59Z"
        (op,) = self.generate(self.canvas())
        self.assertEqual((op["op"], op["name"], op["lock"]), ("assignment.due", "Lab 2", LAB_LOCK))

    # -- the change tool: lock dates ---------------------------------------------

    def test_new_assignment_closes_lock_days_after_it_is_due(self):
        self.deploy(LOCK_SYLLABUS)
        canvas = self.canvas(lock_days=10)
        lines, _ = self.run_op(canvas, op="assignment.create", name="Extra Lab",
                               points=22.5, due="2026-10-01")
        self.assertIn("22.5 points,", "\n".join(lines))
        self.assertEqual(self.assignment("Extra Lab").points_possible, 22.5)
        # Oct 1 + 10 days = Oct 11, 11:59 PM EDT
        self.assertEqual(self.assignment("Extra Lab").lock_at, "2026-10-12T03:59:59Z")

    def test_new_assignment_is_capped_at_the_last_class_day(self):
        self.deploy(LOCK_SYLLABUS)
        canvas = self.canvas(lock_days=10)
        self.run_op(canvas, op="assignment.create", name="Late Lab", due="2026-12-08")
        self.assertEqual(self.assignment("Late Lab").lock_at, FINAL_LOCK)

    def test_last_class_date_overrides_the_shell_when_capping(self):
        self.deploy(LOCK_SYLLABUS)
        canvas = self.canvas(lock_days=10, last_class_date="2026-10-05")
        self.run_op(canvas, op="assignment.create", name="Early Cap", due="2026-10-01")
        self.assertEqual(self.assignment("Early Cap").lock_at, "2026-10-06T03:59:59Z")

    def test_without_lock_days_the_old_default_stands(self):
        self.deploy(LOCK_SYLLABUS)
        self.run_op(self.canvas(), op="assignment.create", name="Plain", due="2026-08-30")
        self.assertEqual(self.assignment("Plain").lock_at, LAB_LOCK)   # the shell's most common lock

    def test_a_moved_due_date_moves_the_lock_date(self):
        self.deploy(LOCK_SYLLABUS)
        canvas = self.canvas(lock_days=10)
        self.run_op(canvas, op="assignment.due", name="Lab 2", due="2026-09-15")
        lab = self.assignment("Lab 2")
        self.assertEqual(lab.edits[-1]["lock_at"], "2026-09-26T03:59:59Z")
        self.assertEqual(lab.lock_at, "2026-09-26T03:59:59Z")

    def test_an_explicit_lock_beats_the_rule_on_a_move(self):
        self.deploy(LOCK_SYLLABUS)
        self.run_op(self.canvas(lock_days=10), op="assignment.due", name="Lab 2",
                    due="2026-09-15", lock="2026-09-16")
        self.assertEqual(self.assignment("Lab 2").lock_at, "2026-09-17T03:59:59Z")

    # -- the change tool: discussions --------------------------------------------

    def test_discussion_create_reads_the_page_and_files_the_item(self):
        self.deploy(LOCK_SYLLABUS)
        canvas = self.canvas(lock_days=10)
        lines, _ = self.run_op(canvas, op="discussion.create", name="Informal Writing 2",
                               page=os.path.join("_pages", "assignments", "informal1.md"),
                               points=2.5, due="2026-09-02")
        self.assertIn("2.5 points,", "\n".join(lines))
        topic = next(t for t in self.course.topics if t.id != self.course.topics[0].id)
        self.assertEqual(topic.title, "Informal Writing 2")   # an explicit name is kept
        self.assertIn("Reply to two classmates", topic.message)
        self.assertEqual((topic.assignment.points_possible, topic.assignment.lock_at),
                         (2.5, "2026-09-13T03:59:59Z"))
        self.assertTrue(any("creates graded discussion" in l or "create graded discussion" in l
                            for l in lines))

    def test_discussion_create_refuses_a_duplicate_title(self):
        self.deploy(LOCK_SYLLABUS)
        with self.assertRaises(SystemExit):
            self.run_op(self.canvas(), op="discussion.create",
                        name="Informal Writing: First Thoughts", due="2026-09-02")

    def test_discussion_update_changes_text_points_and_published(self):
        self.deploy(LOCK_SYLLABUS)
        self.run_op(self.canvas(), op="discussion.update", name="Informal Writing: First",
                    message="<p>New prompt</p>", points=30, published=False)
        (topic,) = self.course.topics
        self.assertEqual((topic.message, topic.published, topic.assignment.points_possible),
                         ("<p>New prompt</p>", False, 30.0))

    def test_discussion_due_moves_the_date_the_lock_and_the_module_item(self):
        self.deploy(LOCK_SYLLABUS)
        canvas = self.canvas(lock_days=10)
        _, result = self.run_op(canvas, op="discussion.due", name="Informal Writing: First",
                                due="2026-12-09")
        (topic,) = self.course.topics
        self.assertEqual((topic.assignment.due_at, topic.assignment.lock_at),
                         ("2026-12-10T04:59:59Z", FINAL_LOCK))
        self.assertIn("moved", result)
        wrap = next(m for m in self.course.modules if m.name.endswith("Wrap up"))
        self.assertTrue(any(i.type == "Discussion" and i.content_id == topic.id for i in wrap.entries))

    def test_discussion_update_renames_its_module_item(self):
        self.deploy(LOCK_SYLLABUS)
        self.run_op(self.canvas(), op="discussion.update", name="Informal Writing: First",
                    rename="Informal Writing: Renamed")
        self.assertEqual(self.course.topics[0].title, "Informal Writing: Renamed")
        self.item("Wed, Aug 26, 2026 - Recursion", "Informal Writing: Renamed")

    def test_discussion_delete_removes_the_topic_and_its_module_item(self):
        self.deploy(LOCK_SYLLABUS)
        canvas = self.canvas()
        lines, result = self.run_op(canvas, op="discussion.delete", name="Informal Writing: First")
        self.assertEqual(self.course.topics, [])
        recursion = next(m for m in self.course.modules if m.name.endswith("Recursion"))
        self.assertFalse(any(i.type == "Discussion" for i in recursion.entries))
        self.assertIn("deleted discussion", result)

    def test_discussion_ops_parse_and_name_a_title(self):
        doc = changes.parse_document(
            "changes:\n  - op: discussion.create\n    title: Prompt\n    due: 2026-09-02\n")
        self.assertEqual(doc[0]["name"], "Prompt")
        with self.assertRaises(SystemExit):
            changes.parse_document("changes:\n  - op: discussion.bogus\n")

    def test_discussion_delete_with_replies_needs_the_submission_flag(self):
        self.deploy(LOCK_SYLLABUS)
        self.course.topics[0].discussion_subentry_count = 3
        change = {"op": "discussion.delete", "name": "Informal Writing: First", "_index": 1}
        with contextlib.redirect_stdout(io.StringIO()):
            lines, _ = changes.plan_operation(self.canvas(), change)
        self.assertEqual(change["_submissions"], 3)
        self.assertTrue(any("3 replies" in l for l in lines))


if __name__ == "__main__":
    unittest.main(verbosity=2)
