#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""link_dlc says which add-on is missing, whether it is optional, and where its files must be (issue #43)."""
import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_setup():
    spec = importlib.util.spec_from_file_location("xc3_setup", ROOT / "tools" / "setup" / "xc3_setup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LinkDlcMessageTest(unittest.TestCase):
    def test_missing_packs_are_optional_and_name_the_folder(self):
        setup = load_setup()
        lines = []

        class Log:
            dry = True

            def log(self, text):
                lines.append(text)

        with tempfile.TemporaryDirectory() as tmp:
            setup.link_dlc(pathlib.Path(tmp), Log())
        by_index = {int(line.split("add-on ")[1].split(":")[0]): line for line in lines if "none found" in line}
        self.assertEqual(sorted(by_index), [1, 2, 3, 4, 9])
        for index in (1, 2, 3, 4):
            self.assertIn("optional DLC pack skipped", by_index[index])
            self.assertIn(setup.addon_tid(index).lower() + "/romfs", by_index[index])
        self.assertNotIn("optional", by_index[9])
        self.assertIn("game's data", by_index[9])


if __name__ == "__main__":
    unittest.main()
