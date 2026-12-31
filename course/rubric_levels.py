"""Rubric rows to Canvas criteria, shared by every Ursinus Canvas script.

A page's final rubric is `info.rubric`: rows with description, weight and four levels
(preemerging 25%, beginning 50%, progressing 85%, proficient 100%).

A first-draft rubric is `info.first_draft.rubric`: a few rows with a description and three
levels, `one`, `two` and `three`, scored 1, 2 and 3. Every row counts the same, so a draft
with N rows is worth 3 * N points; Canvas gets the deliverable's points split evenly.

A syllabus deliverable chooses the section with `rubricsection: first_draft` (the default is
the final rubric), so a first draft is its own Canvas assignment with its own rubric.
"""

import math

FINAL_LEVELS = [
    ("Pre-Emerging", "preemerging", 0.25),
    ("Beginning", "beginning", 0.50),
    ("Progressing", "progressing", 0.85),
    ("Proficient", "proficient", 1.00),
]
FIRST_DRAFT_LEVELS = [
    ("1", "one", 1 / 3),
    ("2", "two", 2 / 3),
    ("3", "three", 1.0),
]
FIRST_DRAFT = "first_draft"


def deliverable_points(deliverable):
    """Read quoted or numeric syllabus points, preserving whole-number output."""
    points = float(deliverable.get("points", 100))
    if not math.isfinite(points):
        raise ValueError("Deliverable points must be finite")
    return int(points) if points.is_integer() else points


def rubric_rows(info, section=None):
    """The rubric rows for a section of an assignment page's info block, or None."""
    info = info or {}
    if section == FIRST_DRAFT:
        block = info.get(FIRST_DRAFT)
        return block.get("rubric") if isinstance(block, dict) else None
    return info.get("rubric")


def levels_for(section=None):
    return FIRST_DRAFT_LEVELS if section == FIRST_DRAFT else FINAL_LEVELS


def row_weight(row, count, section=None):
    """Percent of the points a row carries: its weight, or an equal share for a first draft."""
    return 100.0 / count if section == FIRST_DRAFT else float(row["weight"])


def build_criteria(rows, points, section=None):
    """The `criteria` dict of a Canvas rubric payload (the shape the scripts always sent)."""
    levels = levels_for(section)
    criteria = {}
    for index, row in enumerate(rows):
        row_points = points * row_weight(row, len(rows), section) / 100.0
        ratings = {}
        for rating_index, (label, key, fraction) in enumerate(levels):
            ratings[rating_index] = {
                "description": label,
                "long_description": row[key],
                "points": row_points * fraction,
            }
        criteria[index] = {
            "description": row["description"],
            "long_description": row["description"],
            "criterion_use_range": True,
            "points": row_points,
            "ratings": ratings,
        }
    return criteria
