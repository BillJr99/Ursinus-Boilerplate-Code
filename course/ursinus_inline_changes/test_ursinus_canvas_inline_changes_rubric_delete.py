"""Offline checks for rubric.delete and the orphan rubrics --generate suggests."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.dirname(_HERE), _HERE):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

import yaml
import ursinus_canvas_inline_changes as changes


class FakeCanvasRubrics(changes.Canvas):
    """A Canvas whose rubric bank is a list of dicts; no network."""

    def __init__(self, rubrics, assessments=None):
        self.course = type("C", (), {"id": 7})()
        self.rubrics = rubrics
        self.assessments = assessments or {}
        self.deleted = []

    def course_rubrics(self):
        return [dict(r) for r in self.rubrics]

    def rubric_detail(self, rubric_id):
        for r in self.rubrics:
            if str(r["id"]) == str(rubric_id):
                d = dict(r)
                d["assessments"] = self.assessments.get(r["id"], [])
                return d
        return None

    def delete_rubric(self, rubric_id):
        self.deleted.append(rubric_id)


BANK = [
    {"id": 11, "title": "Lab 1 rubric", "associations": []},
    {"id": 12, "title": "Essay rubric", "associations": [{"association_id": 5}]},
    {"id": 13, "title": "Old quiz rubric", "associations": None},
]


def op(**kw):
    kw.update({"op": "rubric.delete", "_index": 1})
    return kw


class RubricDeleteTests(unittest.TestCase):
    def plan(self, canvas, change):
        return changes.plan_operation(canvas, change)

    def test_op_is_known(self):
        self.assertIn("rubric.delete", changes.OPS)

    def test_dry_run_line_and_apply(self):
        canvas = FakeCanvasRubrics(BANK)
        lines, do = self.plan(canvas, op(id=11, title="Lab 1 rubric"))
        self.assertEqual(lines[0], "DELETE rubric 11 Lab 1 rubric")
        self.assertEqual(canvas.deleted, [])          # planning writes nothing
        self.assertIn("deleted rubric 11", do())
        self.assertEqual(canvas.deleted, [11])

    def test_refuses_rubric_with_an_association(self):
        canvas = FakeCanvasRubrics(BANK)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as err:
            self.plan(canvas, op(id=12))
        self.assertIn("association", err.getvalue())
        self.assertEqual(canvas.deleted, [])

    def test_refuses_rubric_with_assessments(self):
        canvas = FakeCanvasRubrics(BANK, assessments={11: [{"id": 1}]})
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as err:
            self.plan(canvas, op(id=11))
        self.assertIn("assessment", err.getvalue())

    def test_refuses_title_mismatch_missing_id_and_unknown_rubric(self):
        canvas = FakeCanvasRubrics(BANK)
        for change in (op(id=11, title="Wrong"), op(), op(id=999)):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.plan(canvas, change)

    def test_document_parsing_accepts_the_op(self):
        parsed = changes.parse_document("changes:\n  - op: rubric.delete\n    id: 11\n")
        self.assertEqual(parsed[0]["op"], "rubric.delete")

    def test_orphans_are_those_without_associations(self):
        canvas = FakeCanvasRubrics(BANK)
        self.assertEqual([r["id"] for r in changes.Canvas.orphan_rubrics(canvas)], [11, 13])

    def test_get_pages_follows_link_header(self):
        canvas = changes.Canvas.__new__(changes.Canvas)
        canvas.api_url, canvas.api_key = "https://x.example", "k"
        pages = {"https://x.example/a": ('[{"id": 1}]', '<https://x.example/b>; rel="next"'),
                 "https://x.example/b": ('[{"id": 2}]', '<https://x.example/a>; rel="prev"')}

        class Resp:
            def __init__(self, body, link):
                self.body, self.headers = body, {"Link": link}

            def read(self):
                return self.body.encode()

        with patch.object(changes.request, "urlopen",
                          side_effect=lambda req: Resp(*pages[req.full_url])), \
                patch.object(changes, "sleep_for_rate_limit"):
            self.assertEqual(canvas._get_pages("/a"), [{"id": 1}, {"id": 2}])


class GenerateOrphanRubricTests(unittest.TestCase):
    """generate() with the deploy-side work stubbed out: only the rubric tail matters."""

    def run_generate(self, canvas):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(changes, "syllabus_expectations",
                             return_value=({"A": {"day": None, "points": 1, "url": None}}, {})), \
                patch.object(changes, "deploy_module_plan", return_value=None), \
                patch.object(changes, "course_end_lock", return_value=None), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            md = os.path.join(tmp, "s.md")
            open(md, "w").close()
            canvas.modules = lambda: []
            canvas.assignments = lambda: []
            canvas._label = lambda m: ""
            canvas.group_set = None
            try:
                changes.generate(canvas, md, modules=False)
            except SystemExit:
                self.fail("generate exited: " + err.getvalue())
        return out.getvalue(), err.getvalue()

    def test_orphans_are_emitted_commented_out(self):
        text, _ = self.run_generate(FakeCanvasRubrics(BANK))
        self.assertIn("#   - op: rubric.delete", text)
        self.assertEqual(text.count("#   - op: rubric.delete"), 2)
        self.assertIn('#     id: 11   # "Lab 1 rubric"', text)
        self.assertIn('#     title: "Old quiz rubric"', text)
        self.assertNotIn("Essay rubric", text)
        # Nothing active: the document still parses and applies as no more than creates.
        active = [l for l in text.splitlines() if "rubric.delete" in l and not l.startswith("#")]
        self.assertEqual(active, [])
        # Uncommented, the suggestions are valid YAML ops.
        uncommented = "\n".join(l[2:] if l.startswith("#   ") else l for l in text.splitlines())
        ops = [c for c in yaml.safe_load(uncommented)["changes"] if c["op"] == "rubric.delete"]
        self.assertEqual([c["id"] for c in ops], [11, 13])

    def test_no_orphans_no_suggestion(self):
        text, _ = self.run_generate(FakeCanvasRubrics([BANK[1]]))
        self.assertNotIn("rubric.delete", text)

    def test_listing_failure_warns_and_does_not_break_generate(self):
        canvas = FakeCanvasRubrics(BANK)
        canvas.course_rubrics = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        text, err = self.run_generate(canvas)
        self.assertNotIn("rubric.delete", text)
        self.assertIn("could not list the course rubrics", err)


if __name__ == "__main__":
    unittest.main()
