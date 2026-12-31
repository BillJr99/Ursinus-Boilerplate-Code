"""Rules shared by every Ursinus Canvas script: lock dates and graded discussion boards.

ursinus_canvas.py, ursinus_canvas_update_schedule_inplace.py and
ursinus_inline_changes/ursinus_canvas_inline_changes.py all import this module (the
last one by putting course/ on sys.path), so a new feature is written once and every
script supports it. Standard library only; python-frontmatter and markdown are used
when they are installed.

Lock dates
----------
The syllabus front matter may set `deliverable_lock_days` (under `info:`, or at the
top level). A deliverable then closes ("available until" in Canvas) that many days
after its due date, but never after the last class day:

    lock = min(due + deliverable_lock_days, last class day)

With the variable absent the lock is the last class day, which is what the scripts
always did before.

Graded discussion boards
------------------------
A deliverable with `discussionboard: true` becomes a graded Canvas discussion topic
instead of an assignment submission. Its title and description come from the
deliverable's `_pages` file: `discussionpath:` names it, else `_pages/<dlink>.md`.
"""

import html
import os
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LOCK_DAYS_KEY = "deliverable_lock_days"


PROPOSAL = "Team Language Project: Proposal and Team Charter"


def proposal_unlock(course_number, handouts):
    """CS374 opens its proposal at local midnight on the project handout day."""
    if course_number != "CS374":
        return None
    for title in (PROPOSAL, "Team Language Project"):
        days = {day for name, day in handouts if name == title}
        if days:
            if len(days) != 1 or None in days:
                return None
            start = datetime.combine(days.pop(), datetime.min.time(), ZoneInfo("America/New_York"))
            return start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def lock_days(front_matter):
    """deliverable_lock_days from parsed syllabus front matter, as an int, or None.

    Looks in `info:` first, then at the top level. A missing, blank or non-numeric value
    means "not set"; a negative value is refused rather than silently locking early.
    """
    front_matter = front_matter or {}
    info = front_matter.get("info") or {}
    value = info.get(LOCK_DAYS_KEY, front_matter.get(LOCK_DAYS_KEY))
    if value is None or isinstance(value, bool) or str(value).strip() == "":
        return None
    try:
        days = int(str(value).strip())
    except ValueError:
        raise ValueError("%s must be a whole number of days, not %r" % (LOCK_DAYS_KEY, value))
    if days < 0:
        raise ValueError("%s must not be negative: %r" % (LOCK_DAYS_KEY, value))
    return days


def lock_date(due_day, last_class_day, days):
    """The day an assignment closes: min(due + days, last class day).

    All three arguments are plain days in one calendar (meeting days, or student-facing
    due days; the caller must not mix them). With days None the lock is the last class
    day. A due day after the last class day locks on the last class day.
    """
    if last_class_day is None:
        raise ValueError("lock_date needs the last class day")
    if days is None or due_day is None:
        return last_class_day
    return min(due_day + timedelta(days=days), last_class_day)


# --------------------------------------------------------------------------
# graded discussions
# --------------------------------------------------------------------------

def is_discussion(deliverable):
    """True for `discussionboard: true` (a YAML boolean or the string "true")."""
    value = (deliverable or {}).get("discussionboard", False)
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


def discussion_page_path(deliverable, root="."):
    """Where a discussion deliverable's `_pages` file lives, or None when it names none."""
    explicit = str(deliverable.get("discussionpath") or "").strip()
    if explicit:
        return os.path.join(root, explicit)
    dlink = str(deliverable.get("dlink") or "").strip().strip("/")
    if not dlink or dlink.lower() == "false" or "://" in dlink:
        return None
    return os.path.join(root, "_pages", dlink + ".md")


def _markdown_to_html(text):
    text = text.strip()
    try:
        import markdown
        return markdown.markdown(text)
    except ImportError:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        return "".join("<p>%s</p>" % html.escape(p).replace("\n", "<br>") for p in paragraphs)


def read_discussion_page(path, default_title):
    """(title, html description) from a `_pages` markdown file.

    The title is the page's front matter `title`, else `default_title`. The description is
    the page body as HTML. A missing file gives (default_title, "") so a dry run can still
    describe the topic.
    """
    if not path or not os.path.exists(path):
        return default_title, ""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    meta, body = {}, text
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if match:
        try:
            import yaml
            meta = yaml.safe_load(match.group(1)) or {}
        except Exception:
            meta = {}
        body = match.group(2)
    title = str(meta.get("title") or "").strip() or default_title
    return title, _markdown_to_html(body)


def discussion_payload(title, message, points, due_at=None, lock_at=None, unlock_at=None,
                       published=True):
    """The create_discussion_topic fields for a graded, threaded discussion.

    https://canvas.instructure.com/doc/api/discussion_topics.html#method.discussion_topics.create
    The assignment block makes it graded; the due and lock dates ride on it.
    """
    assignment = {"points_possible": points, "grading_type": "points"}
    if due_at:
        assignment["due_at"] = due_at
    if lock_at:
        assignment["lock_at"] = lock_at
    if unlock_at:
        assignment["unlock_at"] = unlock_at
    payload = {
        "title": title,
        "message": message,
        "discussion_type": "threaded",
        "published": published,
        "assignment": assignment,
    }
    if lock_at:
        payload["lock_at"] = lock_at
    if unlock_at:
        payload["delayed_post_at"] = unlock_at
    return payload
