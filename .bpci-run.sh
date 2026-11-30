set -e
cd /work
pip install -q pytest pyyaml python-dateutil requests canvasapi tzdata 2>&1 | tail -2
cd course && python -m pytest -q test_syllabus2ical.py test_ursinus_group_assignments.py ursinus_inline_changes viz/tests 2>&1 | tail -15
