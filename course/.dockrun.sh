set -e
cd /work/course

python -m pytest -q ursinus_inline_changes 2>&1 | tail -25
python -m pyflakes ursinus_inline_changes/*.py 2>/dev/null || true
