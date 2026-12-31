"""Offline checks for syllabus_quiz.py. Needs PyYAML; made-up syllabus data only."""
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import syllabus_quiz as sq

SYLLABUS = """---
layout: syllabus
info:
  course_number: XX101
  late_penalty_per_period: 10
  late_penalty_period: "day"
  deliverable_lock_days: 10
---
body
"""


def fm(**info):
    return {"info": info}


class QuizTests(unittest.TestCase):
    def quiz(self, **info):
        base = {"late_penalty_per_period": 10, "late_penalty_period": "day"}
        base.update(info)
        return sq.shuffle(sq.build_questions(fm(**base)))

    def correct(self, q):
        return q["choices"][q["answer"]]

    def test_four_required_topics_with_one_correct_answer_each(self):
        qs = self.quiz(deliverable_lock_days=10)
        self.assertEqual(len(qs), 4)
        text = " ".join(q["prompt"] for q in qs).lower()
        for word in ("late", "close", "on-time submissions", "final exams week"):
            self.assertIn(word, text)
        for q in qs:
            self.assertEqual(len(set(q["choices"])), len(q["choices"]))
            self.assertTrue(0 <= q["answer"] < len(q["choices"]))

    def test_numbers_come_from_the_front_matter(self):
        qs = self.quiz(late_penalty_per_period=8, deliverable_lock_days=12)
        self.assertEqual(self.correct(qs[0]), "8% per day")
        self.assertIn("12 days after its due date", self.correct(qs[1]))
        self.assertIn("last class day", self.correct(qs[1]))

    def test_without_lock_days_it_closes_on_the_last_class_day(self):
        self.assertEqual(self.correct(self.quiz()[1]), "On the last class day")

    def test_on_time_and_finals_week_answers(self):
        qs = self.quiz(deliverable_lock_days=10)
        self.assertIn("10% of the final grade", self.correct(qs[2]))
        self.assertIn("1 point off", self.correct(qs[2]))
        self.assertTrue(self.correct(qs[3]).startswith("No."))

    def test_on_time_points_can_belong_to_participation(self):
        default = self.quiz()
        changed = self.quiz(on_time_participation_points=5)
        self.assertIn("Participation", changed[2]["prompt"])
        self.assertIn("5% of the final grade", self.correct(changed[2]))
        self.assertIn("1 point off", self.correct(changed[2]))
        self.assertEqual(default[:2] + default[3:], changed[:2] + changed[3:])
        self.assertEqual(default, self.quiz())

    def test_rerun_gives_the_same_quiz(self):
        self.assertEqual(self.quiz(deliverable_lock_days=10), self.quiz(deliverable_lock_days=10))

    def test_missing_late_penalty_is_refused(self):
        with self.assertRaises(ValueError):
            sq.build_questions(fm())

    def test_student_markdown_has_no_answer_marker(self):
        qs = self.quiz(deliverable_lock_days=10)
        text = sq.questions_markdown(qs)
        self.assertNotIn("correct", text.lower())
        self.assertIn("1.  ", text)
        for q in qs:
            self.assertIn(q["prompt"], text)

    def test_cli_writes_questions_and_qti_key(self):
        with tempfile.TemporaryDirectory() as d:
            syl = os.path.join(d, "syllabus.md")
            with open(syl, "w") as fh:
                fh.write(SYLLABUS)
            qmd, qti = os.path.join(d, "q.md"), os.path.join(d, "q.zip")
            self.assertEqual(sq.main([syl, "--questions", qmd, "--qti", qti]), 0)
            with open(qmd) as fh:
                self.assertNotIn("<varequal", fh.read())
            with zipfile.ZipFile(qti) as zf:
                self.assertEqual(sorted(zf.namelist()), ["imsmanifest.xml", "syllabus_quiz.xml"])
                xml = zf.read("syllabus_quiz.xml").decode()
            self.assertEqual(xml.count("<varequal"), 4)
            self.assertIn("XX101 Syllabus Quiz", xml)

    def test_qti_escapes_markup(self):
        xml = sq.qti_xml([{"prompt": "a < b & c", "choices": ["x", "y"], "answer": 1}])
        self.assertIn("a &lt; b &amp; c", xml)
        self.assertIn('varequal respident="response1">q1_c1<', xml)


if __name__ == "__main__":
    unittest.main()
