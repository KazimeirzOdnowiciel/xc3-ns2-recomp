#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for the shader blocks recorded while playing: Set up translates them into the cache and empties the folder."""
import importlib.util
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_setup():
    spec = importlib.util.spec_from_file_location("xc3_setup", ROOT / "tools" / "setup" / "xc3_setup.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["xc3_setup"] = module
    spec.loader.exec_module(module)
    return module


class FakeRun:
    """Stands in for the setup runner: records the command and, like build_cache.py, writes one .spv per block."""

    def __init__(self, spirv, rc=0, make=True):
        self.spirv, self.rc, self.make, self.cmds, self.lines = spirv, rc, make, [], []

    def log(self, text):
        self.lines.append(text)

    def note_progress(self, text):
        pass

    def run(self, cmd, cwd=None, on_line=None, env=None):
        self.cmds.append(cmd)
        if self.make:
            folder = pathlib.Path(cmd[cmd.index("--blocks") + 1])
            for code in folder.glob("code_*.bin"):
                (self.spirv / (code.stem[5:] + ".spv")).write_bytes(b"spv")
        return self.rc


class PlayedBlocksTest(unittest.TestCase):
    def setUp(self):
        self.setup = load_setup()
        self.tmp = tempfile.TemporaryDirectory()
        self.install = pathlib.Path(self.tmp.name)
        self.spirv = self.install / "shader_cache" / "spirv"
        self.spirv.mkdir(parents=True)
        self.harness = self.install / "spirv_harness.exe"
        self.harness.write_bytes(b"x")
        self.folder = self.install / "work" / "missing"

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, names, manifest=True):
        self.folder.mkdir(parents=True)
        for n in names:
            (self.folder / ("code_%s.bin" % n)).write_bytes(b"c")
            (self.folder / ("ctrl_%s.bin" % n)).write_bytes(b"k")
        if manifest:
            (self.folder / "manifest.tsv").write_text("id\n", encoding="utf-8")

    def go(self, r):
        return self.setup.translate_played_blocks(r, ROOT, self.install, sys.executable, self.harness, self.spirv)

    def test_nothing_recorded_runs_nothing(self):
        r = FakeRun(self.spirv)
        self.assertEqual(self.go(r), 0)
        self.assertEqual(r.cmds, [])

    def test_recorded_blocks_are_translated_and_the_folder_is_emptied(self):
        self.record(["aa", "bb", "cc"])
        r = FakeRun(self.spirv)
        self.assertEqual(self.go(r), 3)
        self.assertEqual(len(r.cmds), 1)
        self.assertIn(str(self.folder), r.cmds[0])
        self.assertEqual(len(list(self.spirv.glob("*.spv"))), 3)
        self.assertFalse(self.folder.exists())

    def test_blocks_that_do_not_translate_are_dropped_not_retried_forever(self):
        self.record(["aa"])
        r = FakeRun(self.spirv, rc=5, make=False)
        self.assertEqual(self.go(r), 1)
        self.assertFalse(self.folder.exists())
        self.assertTrue(any("did not translate" in line for line in r.lines))

    def test_without_the_translator_the_blocks_stay(self):
        self.record(["aa"])
        self.harness.unlink()
        r = FakeRun(self.spirv)
        self.assertEqual(self.go(r), 1)
        self.assertEqual(r.cmds, [])
        self.assertTrue(self.folder.exists())

    def test_a_folder_without_a_manifest_stays(self):
        self.record(["aa"], manifest=False)
        r = FakeRun(self.spirv)
        self.assertEqual(self.go(r), 1)
        self.assertEqual(r.cmds, [])
        self.assertTrue((self.folder / "code_aa.bin").exists())


if __name__ == "__main__":
    unittest.main()
