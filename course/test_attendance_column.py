"""Offline checks that attendance is a gradebook column in every course (Roll Call row)."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
pytest.importorskip("canvasapi")
pytest.importorskip("frontmatter")
import ursinus_canvas as uc


class FakeAssignment:
    def __init__(self, name):
        self.name, self.id, self.edits = name, 7, []

    def edit(self, assignment):
        self.edits.append(assignment)


def course(*assignments):
    return SimpleNamespace(get_assignments=lambda: list(assignments))


def test_category_found_by_name_even_at_zero_percent():
    post = {"grade_breakdown": [{"category": "Labs", "weight": "50%"}, {"category": "Attendance", "weight": "0%"}]}
    assert uc.get_attendance_category(post) == "Attendance"
    assert uc.get_attendance_category({"grade_breakdown": [{"category": "Participation"}]}) is None
    assert uc.get_attendance_category({}) is None


def test_unweighted_attendance_keeps_the_column_but_does_not_count_it():
    row = FakeAssignment(uc.ATTENDANCE_ASSIGNMENT_NAME)
    got = uc.reconcile_attendance_grade(course(row), {"grade_breakdown": [{"category": "Labs"}]})
    assert got is row
    assert row.edits and row.edits[0]["omit_from_final_grade"] is True


def test_weighted_attendance_stays_counted():
    row = FakeAssignment(uc.ATTENDANCE_ASSIGNMENT_NAME)
    got = uc.reconcile_attendance_grade(course(row), {"grade_breakdown": [{"category": "Attendance"}]})
    assert got is row
    assert not any(e.get("omit_from_final_grade") for e in row.edits)


def test_no_roll_call_row_yet_is_not_an_error():
    assert uc.reconcile_attendance_grade(course(), {"grade_breakdown": []}) is None
