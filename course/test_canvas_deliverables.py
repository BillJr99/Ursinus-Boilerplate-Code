"""Offline checks for the rules every Ursinus Canvas script shares: deliverable_lock_days and
graded discussion boards, plus how ursinus_canvas_update_schedule_inplace applies them.
Needs PyYAML, python-dateutil and requests; nothing contacts Canvas."""
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import canvas_deliverables as cdl
import ursinus_canvas_update_schedule_inplace as sched


class LockRuleTests(unittest.TestCase):
    last = date(2026, 12, 11)

    def test_lock_days_reads_info_then_top_level(self):
        self.assertEqual(cdl.lock_days({"info": {"deliverable_lock_days": 10}}), 10)
        self.assertEqual(cdl.lock_days({"deliverable_lock_days": "7", "info": {}}), 7)
        self.assertEqual(cdl.lock_days({"info": {"deliverable_lock_days": 3},
                                        "deliverable_lock_days": 9}), 3)

    def test_absent_or_blank_means_not_set(self):
        for fm in ({}, None, {"info": {}}, {"info": {"deliverable_lock_days": ""}},
                   {"info": {"deliverable_lock_days": None}}):
            self.assertIsNone(cdl.lock_days(fm))

    def test_bad_values_are_refused(self):
        for bad in ("ten", -1, "1.5"):
            with self.assertRaises(ValueError):
                cdl.lock_days({"info": {"deliverable_lock_days": bad}})

    def test_lock_is_due_plus_days(self):
        self.assertEqual(cdl.lock_date(date(2026, 9, 1), self.last, 10), date(2026, 9, 11))

    def test_lock_past_the_last_class_day_uses_the_last_class_day(self):
        self.assertEqual(cdl.lock_date(date(2026, 12, 9), self.last, 10), self.last)
        self.assertEqual(cdl.lock_date(date(2026, 12, 1), self.last, 10), self.last)  # exactly on it
        self.assertEqual(cdl.lock_date(date(2026, 12, 20), self.last, 10), self.last)

    def test_no_lock_days_means_the_last_class_day(self):
        self.assertEqual(cdl.lock_date(date(2026, 9, 1), self.last, None), self.last)

    def test_zero_days_locks_on_the_due_day(self):
        self.assertEqual(cdl.lock_date(date(2026, 9, 1), self.last, 0), date(2026, 9, 1))


class DiscussionHelperTests(unittest.TestCase):
    def test_is_discussion(self):
        self.assertTrue(cdl.is_discussion({"discussionboard": True}))
        self.assertTrue(cdl.is_discussion({"discussionboard": "true"}))
        for d in ({}, {"discussionboard": False}, {"discussionboard": "no"}, None):
            self.assertFalse(cdl.is_discussion(d))

    def test_page_path_prefers_discussionpath_then_dlink(self):
        self.assertEqual(cdl.discussion_page_path({"discussionpath": "_pages/x.md"}, "r"),
                         os.path.join("r", "_pages/x.md"))
        self.assertEqual(cdl.discussion_page_path({"dlink": "Assignments/Informal1"}, "r"),
                         os.path.join("r", "_pages", "Assignments/Informal1.md"))
        self.assertIsNone(cdl.discussion_page_path({"dlink": "https://example.org/x"}, "r"))
        self.assertIsNone(cdl.discussion_page_path({"dlink": "false"}, "r"))
        self.assertIsNone(cdl.discussion_page_path({}, "r"))

    def test_read_page_gives_title_and_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "p.md")
            with open(path, "w") as fh:
                fh.write('---\ntitle: "Informal 1"\n---\nFirst <b>paragraph</b>.\n\nSecond.\n')
            title, message = cdl.read_discussion_page(path, "Fallback")
            self.assertEqual(title, "Informal 1")
            self.assertIn("First", message)
            self.assertIn("Second", message)
            self.assertIn("<p>", message)

    def test_missing_page_falls_back_to_the_deliverable_title(self):
        self.assertEqual(cdl.read_discussion_page("/nonexistent/p.md", "Fallback"), ("Fallback", ""))
        self.assertEqual(cdl.read_discussion_page(None, "Fallback"), ("Fallback", ""))

    def test_payload_is_a_graded_threaded_discussion(self):
        payload = cdl.discussion_payload("T", "<p>m</p>", 20, "D", "L")
        self.assertEqual(payload["discussion_type"], "threaded")
        self.assertEqual(payload["assignment"],
                         {"points_possible": 20, "grading_type": "points", "due_at": "D", "lock_at": "L"})
        self.assertEqual(payload["lock_at"], "L")
        self.assertNotIn("due_at", cdl.discussion_payload("T", "", 5)["assignment"])


SYLLABUS = {
    "info": {"course_start_date": "2026/08/24", "course_end_date": "2026/12/11",
             "class_meets_days": {"isM": True, "isW": True}, "deliverable_lock_days": 10},
    "schedule": [
        {"week": 0, "date": 1, "title": "Recursion", "deliverables": [
            {"dtitle": "Lab 2 Due"},
            {"dtitle": "Informal 1 Due", "discussionboard": True}]},
        {"week": 15, "date": 1, "title": "Wrap up", "deliverables": [{"dtitle": "Final Due"}]},
    ],
}


class FakeClient:
    api_url, course_id = "https://canvas.example", "1"

    def __init__(self, assignments):
        self.assignments, self.updates = assignments, []

    def list_assignments(self):
        return self.assignments

    def update_assignment(self, assignment_id, **fields):
        self.updates.append((assignment_id, fields))
        return {"id": assignment_id}


class UpdateScheduleTests(unittest.TestCase):
    def plan(self, fm=SYLLABUS):
        return sched._extract_plan(fm, tempfile.gettempdir())

    def test_proposal_uses_project_handout_only_for_cs374(self):
        fm = {"info": dict(SYLLABUS["info"], course_number="CS374"), "schedule": [
            {"week": 0, "date": 0, "title": "Intro", "deliverables": [
                {"dtitle": "Team Language Project Handed Out"}]},
            {"week": 0, "date": 1, "title": "Teams", "deliverables": [
                {"dtitle": cdl.PROPOSAL + " Due"}]}]}
        plan = self.plan(fm)
        opening = sched.proposal_opening(plan)
        self.assertEqual(opening, "2026-08-24T04:00:00Z")
        due = sched.build_due_map(plan, "America/New_York")
        client = FakeClient([{"id": 1, "name": cdl.PROPOSAL, "due_at": next(iter(due.values()))}])
        sched.apply_due_dates(client, due, True, proposal_open=opening)
        self.assertEqual(client.updates, [(1, {"unlock_at": opening})])
        client.assignments[0]["unlock_at"] = "2026-08-23T14:00:00Z"
        sched.apply_due_dates(client, due, True, proposal_open=opening)
        self.assertEqual(len(client.updates), 1)
        plan.course_number = "CS375"
        self.assertIsNone(sched.proposal_opening(plan))

    def test_proposal_specific_day_wins_and_ambiguous_days_are_skipped(self):
        rows = [("Team Language Project", date(2026, 12, 1)),
                (cdl.PROPOSAL, date(2026, 12, 2))]
        self.assertEqual(cdl.proposal_unlock("CS374", rows), "2026-12-02T05:00:00Z")
        self.assertIsNone(cdl.proposal_unlock("CS374", rows + [(cdl.PROPOSAL, date(2026, 12, 3))]))
        self.assertIsNone(cdl.proposal_unlock("CS374", [("Team Language Project: First Draft", date.today())]))

    def test_lock_map_follows_the_rule(self):
        locks = sched.build_lock_map(self.plan(), "America/New_York")
        # Wed Aug 26 + 10 days = Sep 5, 11:59 PM EDT; Dec 9 + 10 passes Dec 11, so Dec 11, 11:59 PM EST
        self.assertEqual(locks["lab 2"], "2026-09-06T03:59:59Z")
        self.assertEqual(locks["final"], "2026-12-12T04:59:59Z")

    def test_lock_map_without_the_variable_uses_the_last_class_day(self):
        fm = {**SYLLABUS, "info": {k: v for k, v in SYLLABUS["info"].items()
                                   if k != "deliverable_lock_days"}}
        locks = sched.build_lock_map(self.plan(fm), "America/New_York")
        self.assertEqual(set(locks.values()), {"2026-12-12T04:59:59Z"})

    def test_apply_updates_due_and_lock_together(self):
        plan = self.plan()
        due, locks = sched.build_due_map(plan, "America/New_York"), sched.build_lock_map(plan, "America/New_York")
        client = FakeClient([{"id": 1, "name": "Lab 2", "due_at": None, "lock_at": None}])
        actions = sched.apply_due_dates(client, {"lab 2": due["lab 2"]}, True, {"lab 2": locks["lab 2"]})
        self.assertEqual(client.updates, [(1, {"due_at": "2026-08-27T03:59:59Z",
                                              "lock_at": "2026-09-06T03:59:59Z"})])
        self.assertTrue(any("lock_at" in a for a in actions))

    def test_apply_dry_run_and_already_correct_write_nothing(self):
        locks = {"lab 2": "2026-09-06T03:59:59Z"}
        client = FakeClient([{"id": 1, "name": "Lab 2", "due_at": "2026-08-27T03:59:59Z", "lock_at": None}])
        sched.apply_due_dates(client, {"lab 2": "2026-08-27T03:59:59Z"}, False, locks)
        self.assertEqual(client.updates, [])
        client.assignments[0]["lock_at"] = locks["lab 2"]
        sched.apply_due_dates(client, {"lab 2": "2026-08-27T03:59:59Z"}, True, locks)
        self.assertEqual(client.updates, [])

    def test_discussion_deliverable_is_found_by_its_page_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "_pages"))
            with open(os.path.join(tmp, "_pages", "informal1.md"), "w") as fh:
                fh.write('---\ntitle: "Informal Writing: One"\n---\nBody\n')
            fm = {**SYLLABUS, "schedule": [{"week": 0, "date": 1, "title": "R", "deliverables": [
                {"dtitle": "Informal 1 Due", "dlink": "informal1", "discussionboard": True}]}]}
            plan = sched._extract_plan(fm, tmp)
        (deliverable,) = plan.deliverables_due
        self.assertTrue(deliverable.discussion)
        self.assertEqual(deliverable.title, "Informal Writing: One Due")


if __name__ == "__main__":
    unittest.main(verbosity=2)
