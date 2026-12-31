#!/usr/bin/env python3
"""Build the syllabus quiz from a course's syllabus front matter.

Usage:
    python syllabus_quiz.py _pages/syllabus.md --questions quiz-questions.md --qti syllabus-quiz.zip

--questions writes the questions with their choices and no answers; it is safe to commit.
--qti writes a Canvas-importable quiz (QTI 1.2 zip) that carries the answer key. Never commit
that file: write it at deploy time (the repository's .gitignore already lists it) and import it
into Canvas. A run that writes neither file prints the questions to standard output.

The quiz always asks about four policies:
  1. the late penalty per day,
  2. when a deliverable closes (deliverable_lock_days after the due date, or the last class day),
  3. the On-Time Submissions category (by default 10% of the grade, 1 point off per late item),
  4. work submitted in final exams week or after the final class meeting (never accepted).
Set info.on_time_participation_points to count on-time work inside Participation. Choice order is shuffled with a fixed seed so
a rerun on the same syllabus gives the same quiz.

Needs PyYAML. Nothing contacts Canvas.
"""
import argparse
import os
import random
import re
import sys
import zipfile
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvas_deliverables as cdl  # noqa: E402

ON_TIME_WEIGHT = 10   # percent of the final grade
ON_TIME_DEDUCTION = 1  # points off the category per late item
SEED = 1217


def read_front_matter(path):
    import yaml
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    match = re.match(r"^---\s*\n(.*?)\n---\s*(\n|$)", text, re.S)
    if not match:
        raise ValueError("%s has no front matter" % path)
    return yaml.safe_load(match.group(1)) or {}


def late_penalty(front_matter):
    """(percent, period) from info.late_penalty_per_period; the quiz needs a whole percent."""
    info = front_matter.get("info") or {}
    raw = info.get("late_penalty_per_period", front_matter.get("late_penalty_per_period"))
    if raw is None or str(raw).strip() == "":
        raise ValueError("the syllabus sets no late_penalty_per_period")
    percent = int(str(raw).strip().rstrip("%"))
    period = str(info.get("late_penalty_period") or "day").strip() or "day"
    return percent, period


def _days(n):
    return "%d day%s" % (n, "" if n == 1 else "s")


def build_questions(front_matter):
    """A list of {"prompt", "choices", "answer"} dicts; answer indexes choices."""
    percent, period = late_penalty(front_matter)
    lock = cdl.lock_days(front_matter)
    participation = (front_matter.get("info") or {}).get("on_time_participation_points")
    weight = ON_TIME_WEIGHT if participation is None else int(participation)
    questions = []

    wrong = [p for p in (percent // 2, percent * 2, percent + 5) if p > 0 and p != percent]
    questions.append({
        "prompt": "How much is taken off a late deliverable for each %s it is late?" % period,
        "choices": ["%d%% per %s" % (percent, period)] + ["%d%% per %s" % (p, period) for p in wrong[:3]],
        "answer": 0,
    })

    if lock is None:
        closing = "On the last class day"
        other = ["Never; late work is always open", "The day after it is due", "Ten days after the last class day"]
    else:
        closing = "%s after its due date, or the last class day if that comes first" % _days(lock)
        other = ["%s after its due date" % _days(lock + 5),
                 "The day after it is due",
                 "It never closes, so I can submit at any time"]
    questions.append({
        "prompt": "When does a deliverable close, so that Canvas no longer accepts it?",
        "choices": [closing] + other,
        "answer": 0,
    })

    questions.append({
        "prompt": ("How does the On-Time Submissions category affect my grade?"
                   if participation is None else "How do On-Time Submissions count toward Participation?"),
        "choices": [
            "It is worth %d%% of the final grade, and each late item takes %d point off it" % (weight, ON_TIME_DEDUCTION),
            "It is worth %d%% of the final grade, and each late item takes %d points off it" % (weight, ON_TIME_DEDUCTION * 5),
            "It is worth %d%% of the final grade, and it only counts missed deliverables" % (weight * 2),
            "It is extra credit and cannot lower my grade",
        ],
        "answer": 0,
    })

    questions.append({
        "prompt": "Will work be accepted during final exams week or after the final class meeting?",
        "choices": [
            "No. Nothing is accepted then, even with a late penalty or an accommodation",
            "Yes, with the usual late penalty",
            "Yes, if I email the instructor first",
            "Only during final exams week, not after it",
        ],
        "answer": 0,
    })
    return questions


def shuffle(questions, seed=SEED):
    """Reorder each question's choices with a fixed seed; the answer index follows."""
    rng = random.Random(seed)
    out = []
    for q in questions:
        order = list(range(len(q["choices"])))
        rng.shuffle(order)
        out.append({"prompt": q["prompt"],
                    "choices": [q["choices"][i] for i in order],
                    "answer": order.index(q["answer"])})
    return out


def questions_markdown(questions):
    """The student-facing quiz, with no answers."""
    lines = []
    for number, q in enumerate(questions, 1):
        lines.append("%d.  %s" % (number, q["prompt"]))
        for letter, choice in zip("abcd", q["choices"]):
            lines.append("    - %s) %s" % (letter, choice))
        lines.append("")
    return "\n".join(lines)


def qti_xml(questions, title="Syllabus Quiz"):
    items = []
    for n, q in enumerate(questions, 1):
        idents = ["q%d_c%d" % (n, i) for i in range(len(q["choices"]))]
        labels = "".join(
            '<response_label ident="%s"><material><mattext texttype="text/plain">%s</mattext></material></response_label>'
            % (idents[i], escape(c)) for i, c in enumerate(q["choices"]))
        items.append(
            '<item ident="q%d" title="Question %d"><itemmetadata><qtimetadata><qtimetadatafield>'
            '<fieldlabel>question_type</fieldlabel><fieldentry>multiple_choice_question</fieldentry>'
            '</qtimetadatafield><qtimetadatafield><fieldlabel>points_possible</fieldlabel>'
            '<fieldentry>1</fieldentry></qtimetadatafield></qtimetadata></itemmetadata>'
            '<presentation><material><mattext texttype="text/plain">%s</mattext></material>'
            '<response_lid ident="response1" rcardinality="Single"><render_choice>%s</render_choice></response_lid>'
            '</presentation><resprocessing><outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/>'
            '</outcomes><respcondition continue="No"><conditionvar><varequal respident="response1">%s</varequal>'
            '</conditionvar><setvar action="Set" varname="SCORE">100</setvar></respcondition></resprocessing></item>'
            % (n, n, escape(q["prompt"]), labels, idents[q["answer"]]))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">'
            '<assessment ident="syllabus_quiz" title="%s"><section ident="root_section">%s</section></assessment>'
            '</questestinterop>\n' % (escape(title, {'"': "&quot;"}), "".join(items)))


MANIFEST = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<manifest identifier="syllabus_quiz_manifest" xmlns="http://www.imsglobal.org/xsd/imscp_v1p1">'
            '<resources><resource identifier="syllabus_quiz_res" type="imsqti_xmlv1p2" href="syllabus_quiz.xml">'
            '<file href="syllabus_quiz.xml"/></resource></resources></manifest>\n')


def write_qti(questions, path, title="Syllabus Quiz"):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", MANIFEST)
        zf.writestr("syllabus_quiz.xml", qti_xml(questions, title))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("syllabus", help="path to _pages/syllabus.md")
    ap.add_argument("--questions", help="write the student-facing questions (no answers) here")
    ap.add_argument("--qti", help="write the Canvas QTI zip with the answer key here; never commit it")
    args = ap.parse_args(argv)
    fm = read_front_matter(args.syllabus)
    title = "%s Syllabus Quiz" % ((fm.get("info") or {}).get("course_number") or "Course")
    questions = shuffle(build_questions(fm))
    text = questions_markdown(questions)
    if args.questions:
        with open(args.questions, "w", encoding="utf-8") as fh:
            fh.write(text)
    if args.qti:
        write_qti(questions, args.qti, title)
    if not (args.questions or args.qti):
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
