#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""extract_embedded.parse_record on a synthetic HCPS container: every block keeps its own code and stage.

A scan that walks the code area contiguously drifts across the padding between blocks and labels fragment code as vertex
(the 4,100 wrong-stage shaders of the zstd records); the SLCT tables give the exact offsets. No game data is involved.
"""
import hashlib
import importlib.util
import pathlib
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_ee():
    spec = importlib.util.spec_from_file_location("extract_embedded", ROOT / "tools" / "shader" / "cache" / "extract_embedded.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def control(code_size, stage):
    ctrl = bytearray(0xd8)
    ctrl[0:4] = b"\x34\x12\x76\x98"
    struct.pack_into("<I", ctrl, 4, 201)
    struct.pack_into("<I", ctrl, 0x44, code_size)
    struct.pack_into("<H", ctrl, 0x56, stage)
    return bytes(ctrl)


def hcps(blocks):
    """blocks: [(code, stage)]. One SLCT; each code area starts on the previous start + size rounded up to 0x100."""
    ctrl_sec, code_sec, slct_sec = 0x200, 0x400, 0x100
    ctrls = b"".join(control(len(code), stage) for code, stage in blocks)
    codes = b""
    for code, _ in blocks:
        codes += code + b"\xee" * (((len(code) + 0xff) & ~0xff) - len(code))
    data = bytearray(code_sec + len(codes))
    struct.pack_into("<12I", data, 0, 0x53504348, 1, 0x30, 1, 0, 0, slct_sec, 0x40, code_sec, len(codes), ctrl_sec, len(ctrls))
    struct.pack_into("<II", data, 0x30, 0, 0)
    data[slct_sec:slct_sec + 4] = b"SLCT"
    struct.pack_into("<IIII", data, slct_sec + 0x28, 0, len(ctrls), 0, len(codes))
    data[ctrl_sec:ctrl_sec + len(ctrls)] = ctrls
    data[code_sec:code_sec + len(codes)] = codes
    return bytes(data)


class HcpsTest(unittest.TestCase):
    def test_each_block_keeps_its_code_and_stage(self):
        ee = load_ee()
        vertex = bytes([1]) * 0x90      # 0x90 rounds up to 0x100: padding follows
        fragment = bytes([2]) * 0x40
        groups, _nr, _nb, entries, programs = ee.parse_record(hcps([(vertex, 0), (fragment, 1)]))
        self.assertEqual(groups, 1)
        self.assertEqual([e[0] for e in entries], [vertex, fragment])
        self.assertEqual([e[2] for e in entries], [hashlib.sha1(c).hexdigest()[:16] for c in (vertex, fragment)])
        self.assertEqual([e[3].split("\t")[1] for e in entries], ["vertex", "fragment"])
        self.assertEqual(programs, [(int(entries[0][2], 16), int(entries[1][2], 16), 0)])

    def test_zstd_payload_round_trip(self):
        try:
            import zstandard
        except ImportError:
            self.skipTest("zstandard is not installed")
        ee = load_ee()
        raw = bytes(range(256)) * 40
        self.assertEqual(ee.decompress_payload(zstandard.ZstdCompressor().compress(raw), len(raw)), raw)


if __name__ == "__main__":
    unittest.main()
