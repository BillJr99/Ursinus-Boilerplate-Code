"""Offline checks for ursinus_team_formation.py. Made-up students only."""
import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ursinus_team_formation as tf
import ursinus_group_assignments as ga


def write_survey(path, count, with_group=False):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["student", "availability", "deadline_style"] + (["group_name"] if with_group else []))
        for i in range(count):
            slot = "Mon-18-20;Wed-18-20" if i % 2 else "Tue-9-11;Thu-9-11"
            w.writerow([f"s{i:02d}", slot, "early" if i % 3 == 0 else "late"] + ([""] if with_group else []))


def teams_of(mapping):
    out = {}
    for s, g in mapping.items():
        out.setdefault(g, []).append(s)
    return out


def test_parse_windows():
    assert tf.parse_windows("Mon-18-20") == {(0, 18), (0, 19)}
    assert tf.parse_windows("") == set()
    for bad in ("Mon-18", "Xyz-1-2", "Mon-20-18", "Mon-a-b", "Mon-1-30"):
        with pytest.raises(ValueError):
            tf.parse_windows(bad)


def test_same_seed_same_teams(tmp_path):
    p = tmp_path / "s.csv"
    write_survey(p, 16)
    rows = tf.read_survey(p)
    assert tf.apply_prefilled(rows, 4, 7, "Team") == tf.apply_prefilled(rows, 4, 7, "Team")


def test_sizes_when_class_does_not_divide(tmp_path):
    p = tmp_path / "s.csv"
    write_survey(p, 18)
    sizes = sorted(len(v) for v in teams_of(tf.apply_prefilled(tf.read_survey(p), 4, 1, "Team")).values())
    assert sum(sizes) == 18 and min(sizes) >= 3 and max(sizes) <= 5


def test_overlap_groups_matching_availability(tmp_path):
    p = tmp_path / "s.csv"
    write_survey(p, 16)
    for members in teams_of(tf.apply_prefilled(tf.read_survey(p), 4, 3, "Team")).values():
        assert len({int(m[1:]) % 2 for m in members}) == 1


def test_prefilled_group_kept(tmp_path):
    p = tmp_path / "s.csv"
    write_survey(p, 8, with_group=True)
    rows = tf.read_survey(p)
    rows[0]["group"] = "Team 1"
    mapping = tf.apply_prefilled(rows, 4, 1, "Team")
    assert mapping["s00"] == "Team 1"
    assert len(set(mapping.values())) >= 2


def test_bad_survey(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("student,availability\ns1,Mon-1-2\ns1,Mon-1-2\n")
    with pytest.raises(ValueError):
        tf.read_survey(p)
    p.write_text("name,availability\n")
    with pytest.raises(ValueError):
        tf.read_survey(p)


def test_output_feeds_group_assignments(tmp_path, capsys):
    s, m = tmp_path / "s.csv", tmp_path / "m.csv"
    write_survey(s, 8)
    assert tf.main([str(s), "--size", "4", "--seed", "2", "--out", str(m)]) == 0
    assert len(ga.read_mapping(m)) == 8


def test_error_exit(tmp_path, capsys):
    assert tf.main([str(tmp_path / "missing.csv")]) == 1
