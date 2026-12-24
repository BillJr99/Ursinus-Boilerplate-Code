"""batch_limits keeps the one-at-a-time container cap unless a caller asks.

Run in a throwaway container (never on a teaching machine's own Python):
  docker run --rm -v $PWD:/w -w /w python:3.12-slim python3 -m unittest discover -s course/viz/tests -p test_batch_limits.py -v
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(HERE, "code-viz")


def load():
    # code-viz has no .py suffix, so spec_from_file_location returns None.
    loader = importlib.machinery.SourceFileLoader("code_viz_cli", CLI)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class BatchLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load()

    def test_one_matches_the_old_cap(self):
        self.assertEqual(self.mod.batch_limits(1), ("1", "1g", "256", []))

    def test_four_raises_the_cap(self):
        self.assertEqual(self.mod.batch_limits(4), ("4", "4g", "1024", ["-e", "CODE_VIZ_JOBS=4"]))

    def test_rejects_zero_and_nine(self):
        for n in (0, 9, -1):
            with self.assertRaises(ValueError):
                self.mod.batch_limits(n)

    def test_build_accepts_jobs_and_rejects_nine(self):
        help_run = subprocess.run([sys.executable, CLI, "build", "--help"], capture_output=True, text=True)
        self.assertEqual(help_run.returncode, 0)
        self.assertIn("--jobs", help_run.stdout)
        bad = subprocess.run([sys.executable, CLI, "build", "--jobs", "9"], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
