#!/usr/bin/env python3
"""Form project teams from a team survey CSV and write a group mapping CSV.

Usage:
    python ursinus_team_formation.py survey.csv --size 4 --seed 357 --out mapping.csv

The survey CSV has one row per student and these columns:
    student         the Canvas login id (or user id) used in a group mapping
    availability    meeting windows, separated by semicolons, written Day-HH-HH
                    (24 hour clock), for example "Mon-18-20;Wed-18-20;Sat-10-13"
    deadline_style  "early" or "late" (blank counts as "late")
    group_name      optional; a student already placed on a team keeps it

Teams are homogenized on logistics, as the team survey page tells students: members are
placed so that their meeting windows overlap and their deadline styles match. Interests are
not used. The same survey, size and seed always give the same teams, so a rerun is safe.

The output has the student and group columns that ursinus_group_assignments.py reads with
--mapping, so the two scripts chain: form teams, read the mapping, then run the dry run.
Group names are "Team 1", "Team 2", and so on (--prefix changes "Team").
When the class does not divide evenly, the leftover students join existing teams (a team
grows by one) instead of forming a team that is too small; no team is larger than size + 1,
and no team is smaller than size - 1 unless there are fewer students than --size.

Nothing contacts Canvas. Survey files hold student answers: keep them out of public repos.
"""
import argparse
import csv
import random
import sys

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def parse_windows(text):
    """Return a set of (day index, hour) one-hour slots from 'Mon-18-20;Wed-9-11'."""
    slots = set()
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        pieces = part.split("-")
        if len(pieces) != 3 or pieces[0][:3].lower() not in DAYS:
            raise ValueError(f"availability window '{part}' must look like Mon-18-20")
        try:
            start, end = int(pieces[1]), int(pieces[2])
        except ValueError:
            raise ValueError(f"availability window '{part}' must look like Mon-18-20") from None
        if not (0 <= start < end <= 24):
            raise ValueError(f"availability window '{part}' has hours outside 0 to 24")
        day = DAYS.index(pieces[0][:3].lower())
        slots.update((day, hour) for hour in range(start, end))
    return slots


def read_survey(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if "student" not in (reader.fieldnames or []) or "availability" not in reader.fieldnames:
            raise ValueError("survey CSV needs student and availability columns")
        rows, seen = [], set()
        for number, row in enumerate(reader, 1):
            student = (row.get("student") or "").strip()
            if not student:
                raise ValueError(f"survey row {number} has no student")
            if student in seen:
                raise ValueError(f"survey row {number} repeats a student")
            seen.add(student)
            style = (row.get("deadline_style") or "late").strip().lower()
            if style not in ("early", "late"):
                raise ValueError(f"survey row {number} deadline_style must be early or late")
            rows.append({"student": student, "slots": parse_windows(row.get("availability")),
                         "style": style, "group": (row.get("group_name") or "").strip()})
    if not rows:
        raise ValueError("survey CSV has no students")
    return rows


def affinity(a, b):
    """Higher means a better pair: shared meeting hours, plus a bonus for the same style."""
    return len(a["slots"] & b["slots"]) + (3 if a["style"] == b["style"] else 0)


def team_score(members, candidate):
    return sum(affinity(candidate, m) for m in members)


def form_teams(rows, size, seed):
    """Greedy, seeded team formation. Returns a list of lists of rows."""
    if size < 2:
        raise ValueError("team size must be at least 2")
    rng = random.Random(seed)
    pool = sorted(rows, key=lambda r: r["student"])
    rng.shuffle(pool)
    count = max(1, len(pool) // size)
    # Seed each team with the students who have the least in common with the others already
    # seeded, so teams start spread out, then fill each team with its best-fitting students.
    teams = []
    seeds = [pool.pop(0)]
    while len(seeds) < count and pool:
        best = min(range(len(pool)), key=lambda i: (sum(affinity(pool[i], s) for s in seeds), i))
        seeds.append(pool.pop(best))
    teams = [[s] for s in seeds]
    for team in teams:
        while len(team) < size and pool:
            best = max(range(len(pool)), key=lambda i: (team_score(team, pool[i]), -i))
            team.append(pool.pop(best))
    # Leftovers (fewer than size, so fewer than the number of teams) join the best fitting team.
    for student in pool:
        best = max(range(len(teams)), key=lambda i: (team_score(teams[i], student), -i))
        teams[best].append(student)
    return teams


def apply_prefilled(rows, size, seed, prefix):
    """Keep students who already have group_name; form teams for the rest."""
    fixed = {}
    for row in rows:
        if row["group"]:
            fixed.setdefault(row["group"], []).append(row)
    free = [r for r in rows if not r["group"]]
    mapping = {r["student"]: r["group"] for r in rows if r["group"]}
    teams = form_teams(free, size, seed) if free else []
    used = {int(n[len(prefix) + 1:]) for n in fixed if n.startswith(prefix + " ") and n[len(prefix) + 1:].isdigit()}
    number = 0
    for team in teams:
        number += 1
        while number in used:
            number += 1
        for member in team:
            mapping[member["student"]] = f"{prefix} {number}"
    return mapping


def natural_key(item):
    name = item[1]
    tail = name.rsplit(" ", 1)[-1]
    return (name.rsplit(" ", 1)[0], int(tail) if tail.isdigit() else 0, item[0])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("survey", help="team survey CSV")
    parser.add_argument("--size", type=int, default=4, help="target team size (default 4)")
    parser.add_argument("--seed", type=int, default=0, help="random seed; the same seed gives the same teams")
    parser.add_argument("--prefix", default="Team", help="group name prefix (default Team)")
    parser.add_argument("--out", help="write the mapping CSV here (default: standard output)")
    args = parser.parse_args(argv)
    try:
        mapping = apply_prefilled(read_survey(args.survey), args.size, args.seed, args.prefix)
    except (ValueError, OSError, csv.Error) as exc:
        msg = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(f"Team formation failed: {msg}", file=sys.stderr)
        return 1
    out = open(args.out, "w", encoding="utf-8", newline="") if args.out else sys.stdout
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["student", "group"])
    for student, group in sorted(mapping.items(), key=natural_key):
        writer.writerow([student, group])
    if args.out:
        out.close()
    print(f"Formed {len(set(mapping.values()))} teams for {len(mapping)} students.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
