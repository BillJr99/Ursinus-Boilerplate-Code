# Ursinus-Boilerplate-Code

Pull into individual website repository with:  
git submodule add <this url> code  

Update with:  
git submodule update --init --recursive  
git submodule update --remote --merge            
(automate with a workflow; use https link in .gitmodules file)
## Continuous integration

`.github/workflows/tests.yml` runs on every branch push and every pull request (Python 3.12, read-only
token, no secrets): the unit tests under `course/` (`cd course && python -m pytest -q test_syllabus2ical.py
test_ursinus_group_assignments.py test_ursinus_team_formation.py test_site_checks.py test_rubric_levels.py test_canvas_deliverables.py test_syllabus_quiz.py ursinus_inline_changes viz/tests`) and a scan that fails when a private key
or common token pattern is committed.

## Syllabus quiz

`course/syllabus_quiz.py` builds the warmup's syllabus quiz from a course's `_pages/syllabus.md` front matter, so the quiz follows the syllabus:

```
python course/syllabus_quiz.py _pages/syllabus.md --questions quiz-questions.md --qti syllabus-quiz.zip
```

Every quiz asks four questions: the late penalty per day (`late_penalty_per_period`), when a deliverable closes (`deliverable_lock_days` after the due date, or the last class day), the On-Time Submissions category (by default 10% of the final grade, 1 point off per late item), and that nothing is accepted during final exams week or after the final class meeting.

Set `info.on_time_participation_points` in the syllabus to count on-time work within Participation. For example, a value of 5 allocates five of the 100 course points. Leave it unset for the separate 10% category.

`--questions` writes the questions with no answers. `--qti` writes a Canvas quiz (QTI 1.2 zip) that carries the answer key. Generate the zip at deploy time and import it into Canvas. Never commit it: `.gitignore` lists `syllabus-quiz*.zip`, and the public repositories hold only the generator and its tests (`course/test_syllabus_quiz.py`, made-up data).

## Lock dates (deliverable_lock_days)

Set `deliverable_lock_days` in the syllabus front matter, under `info:` (a top-level key also works):

```yaml
info:
  deliverable_lock_days: 10
```

Each assignment then closes ("available until" in Canvas) that many days after it is due, but never
after the last class day:

    lock date = min(due date + deliverable_lock_days, last class day)

Without the variable, assignments close on the last class day, as they always did. The last class day is
`info.course_end_date`. A value that is not a whole number, or is negative, stops the script with an error.
Quizzes follow the same rule. Every Canvas script reads the variable through `course/canvas_deliverables.py`:

- `ursinus_canvas.py` sets `lock_at` on every assignment and quiz it creates.
- `ursinus_canvas_update_schedule_inplace.py` sets `lock_at` along with `due_at` when it moves dates.
  Its dry run lists both values for every assignment.
- `ursinus_canvas_inline_changes.py` reads the variable from the syllabus under `--generate`, so each generated
  `assignment.create` carries the right `lock:` and each `assignment.due` carries a `lock:` that moves with the
  new due date. When you apply a hand-written document, pass `--lock-days N` (the same number) so that a new
  assignment or discussion gets its lock date, and a moved due date moves its lock date. The cap is
  `--last-class-date`, or else the latest lock date already in the shell. A `lock:` on an operation always wins.

## CS374 proposal opening date

The Team Language Project proposal and team charter open at midnight Eastern on the
project handout date. A separate proposal handout takes precedence. If the chosen
title has conflicting dates, the tools leave the opening date unset. The inline
and in-place updates preserve an existing opening time. The first draft and demo
keep their own schedules.

## Graded discussion boards

A deliverable with `discussionboard: true` becomes a graded Canvas discussion instead of an assignment
submission:

```yaml
deliverables:
  - dtitle: "Informal Writing 1 Due"
    dlink: assignments/informal1
    points: 20
    discussionboard: true
```

The topic's title and description come from the deliverable's `_pages` file, which is `_pages/<dlink>.md`
unless `discussionpath: _pages/other.md` names another. The page's `title` front matter becomes the topic title
(the deliverable's own title is used when the page has none), and the page body becomes the description, with a
link to the page. Points, the due date and the lock date work as they do for an assignment, and the module item is a
Discussion item on the due day. A full deployment creates the topic, the update-schedule script moves its dates
and files it in its module, and the inline-changes script changes it with JSON:

```json
{"changes": [
  {"op": "discussion.create", "name": "Informal Writing 2", "page": "_pages/assignments/informal2.md",
   "points": 20, "due": "2026-09-16"},
  {"op": "discussion.update", "name": "Informal Writing 2", "message": "<p>New prompt</p>", "points": 25},
  {"op": "discussion.due", "name": "Informal Writing 2", "due": "2026-09-23"},
  {"op": "discussion.delete", "name": "Informal Writing 2"}
]}
```

`discussion.due` moves the due date, the lock date and the module item together; `discussion.update` also takes
`rename`, `page`, `message`, `published`, `unlock`, `lock` and `module`. `discussion.delete` refuses a topic that has
replies unless `--allow-delete-with-submissions` is given. Under `--generate`, a missing discussion becomes a
`discussion.create`, and drifted dates become `discussion.due`.

When one of these scripts gains a feature, the others gain it too, and the inline-changes JSON can change it.

## Canvas group assignments

In the syllabus front matter, put `group: true` on the assignment's
deliverable, alongside `dtitle`, `dlink`, and `submission_types`.

```yaml
deliverables:
  - dtitle: "Project: Demo Due"
    dlink: projects/demo
    submission_types: presentation
    group: true
```

Omit the field or use `group: false` to leave the assignment's behavior
alone. This field belongs on the assignment deliverable, separate from
any quiz or handout row. Use a YAML boolean. A full deployment or an inline
`--apply` can attach the assignment to a Canvas group set before it has
members. The default set is **Project Groups**. Pass `--group-set NAME` or
set `CANVAS_GROUP_SET` to use a different set consistently across the tools.
A full deployment with `--noassignments` leaves assignments and group sets alone.

Run the inline script with `--generate` to see create and update operations
for group assignments. It names the intended set in the change document so
a later apply uses that same name. Inline `group: true` requests group
submissions, and a string such as `group: "Projects"` still selects a
gradebook assignment group. Use `group: true` with
`assignment_group: "Projects"` to set both on one inline operation.
With an existing assignment, the tools refuse
to change its group set if it has submissions or Canvas does not confirm
its submission state. If it belongs to a different set, resolve that
assignment in Canvas before applying the generated change.

Use `course/ursinus_group_assignments.py --help` to plan roster
assignments interactively or from a CSV or YAML file with `student` and
`group` fields. Use `--check` for offline validation, `--dry-run` to preview
changes, and `--apply` to write and verify them. Memberships are retained
by default. To remove memberships, supply a complete active roster mapping,
review the `--dry-run --prune` plan, and pass its digest to
`--apply --prune --expected-plan DIGEST`. Existing group objects are retained.
Run authorized Canvas operations through the institutional Canvas route.

## Format and accessibility checks

Each parent's `site-checks.yml` runs two checks. `course/format_check.py` reads `_pages` against `STYLE.md` (in
Ursinus-Boilerplate-Layouts): required front matter, no H1 in a page body, no em dashes, no bold in headings, zero padded
`YYYY/MM/DD` dates, `-` list markers, table header rows, and (as warnings) assignment info keys and heading order.
`course/a11y_check.py` reads the built `_site` for the failures an automated checker finds without a browser: page language
and title, image alt text, empty links and buttons, heading levels, form labels, table headers and duplicate ids. Both take
`--warn-only`, which a parent uses until its pages are converted; remove the flag once the check is clean. Run them by
hand from a parent's root:

```
python3 code/course/format_check.py
python3 code/course/a11y_check.py --site _site
```

Tests: `course/test_site_checks.py`, made-up pages only. The checks find only what a script can; a WAVE pass in a browser is
still part of a course's instructional-design review.

## Assignment points

In the syllabus, `points: "2.5"` and `points: 2.5` give the same score. The importer and both rubric tools
keep the fraction when they calculate each criterion. A 2.5-point draft and a 22.5-point final count for
25 points together. Whole numbers still display as integers. Omitting `points` gives the assignment 100 points.

## First-draft rubrics

A syllabus deliverable can score a first draft with its own rubric. Add a "First Draft Due" deliverable that names the same
assignment page and sets `rubricsection: first_draft`:

```yaml
- dtitle: "Essay First Draft Due"
  dlink: "Assignments/Essay"
  points: 6
  rubricpath: "_pages/Assignments/asmt-essay.md"
  rubricsection: first_draft
```

The rubric comes from the page's `info.first_draft.rubric` (rows with `description`, `one`, `two`, `three`; the layout in
Ursinus-Boilerplate-Layouts shows the format). Every row counts the same and scores 1, 2 or 3, so N rows are worth 3 times N
points. `ursinus_canvas.py`, `ursinus_canvas_update_rubrics.py`, `canvas_sync_rubrics.py` and the inline-changes script
(`rubric.replace` and `assignment.create` take `rubricsection` too) all build the rubric through `course/rubric_levels.py`, so
they always agree; final rubrics are unchanged. The final rubric should carry a row for how the student used the first-draft
feedback (`format_check.py` warns when it is missing). Tests: `course/test_rubric_levels.py`.

## Team formation

`course/ursinus_team_formation.py` forms project teams from the team survey and writes the `student,group` CSV that
`ursinus_group_assignments.py --mapping` reads:

```
python course/ursinus_team_formation.py survey.csv --size 4 --seed 357 --out mapping.csv
```

The survey CSV has `student` (the Canvas login id), `availability` (windows such as `Mon-18-20;Wed-18-20`), `deadline_style`
(`early` or `late`) and an optional `group_name` for students who are already placed. Teams are matched on overlapping
meeting windows and the same deadline style, as the team survey page tells students. The same survey, size and seed
always give the same teams. Leftover students join existing teams, so no team is more than one larger than `--size`.
Survey files hold student answers: keep them out of public repositories. Tests use made-up students only
(`course/test_ursinus_team_formation.py`).

### Viewer links on parent course sites

When you rebuild the viewer, code-viz uses the page's Jekyll permalink to link
each example to its lesson. An activity deck without a permalink opens in
LiaScript. Keep the permalink in the page's front matter when you rename a file.
