#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for the headless-prefill gate (issue #205).

The prefill exists to collect the shader blocks no file contains. On a cache that already holds
them the run names nothing for the whole 40 s cap, is killed, and the step reported that as a failure - so every
update after the first one needed the shader cache deleted first.
"""
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_setup():
    spec = importlib.util.spec_from_file_location("xc3_setup", ROOT / "tools" / "setup" / "xc3_setup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PrefillGateTest(unittest.TestCase):
    def setUp(self):
        self.setup = load_setup()

    def test_an_install_without_a_recorded_size_always_runs_the_pass(self):
        self.assertEqual(self.setup.complete_shader_count({}), 0)
        self.assertEqual(self.setup.complete_shader_count({"shader_count": 0}), 0)
        self.assertEqual(self.setup.complete_shader_count({"shader_count": None}), 0)
        self.assertEqual(self.setup.complete_shader_count({"shader_count": "n/a"}), 0)
        self.assertEqual(self.setup.prefill_gate(23249, {}), (False, 0))

    def test_a_cache_at_its_recorded_size_is_skipped(self):
        self.assertEqual(self.setup.prefill_gate(23250, {"shader_count": 23250}), (True, 23250))

    def test_one_block_short_still_runs_the_pass(self):
        self.assertEqual(self.setup.prefill_gate(23249, {"shader_count": 23250}), (False, 23250))

    def test_the_installs_own_size_wins(self):
        # A cache that grew keeps being skipped; one that shrank below the recorded size runs the pass again.
        self.assertEqual(self.setup.prefill_gate(24000, {"shader_count": 23500}), (True, 23500))
        self.assertEqual(self.setup.prefill_gate(23000, {"shader_count": 23500}), (False, 23500))


if __name__ == "__main__":
    unittest.main()
