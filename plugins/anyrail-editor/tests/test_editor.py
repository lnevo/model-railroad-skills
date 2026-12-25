import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import struct

import editor


def sample():
    return (editor.HEADER + struct.pack("<Q", 2) + bytes(14) + editor.FIRST
            + struct.pack("<IQ", 6, 4) + b"Yard" + bytes(7)
            + bytes.fromhex("2b 00 01 04 00 00 00") + struct.pack("<I", 7)
            + bytes(12) + struct.pack("<HIQ", 41, 8, 5) + b"Spurs"
            + struct.pack("<BBHIQI", 1, 0, 43, 9, 0, 1) + b"CWorkArea")


class Layers(unittest.TestCase):
    def test_both_record_shapes(self):
        data = sample()
        self.assertEqual([r[0] for r in editor.layers(data)], ["Yard", "Spurs"])
        for old in ("Yard", "Spurs"):
            changed = editor.rename(data, old, "Industry 1")
            self.assertEqual(editor.rename(changed, "Industry 1", old), data)

    def test_reject(self):
        for data in [b"", sample()[:-5], sample().replace(b"Spurs", b"Spur")]:
            with self.assertRaises(editor.PlanError):
                editor.layers(data)
        for old, new in [("Yard", "spurs"), ("Missing", "A"), ("Yard", " "), ("Yard", "A"*256)]:
            with self.assertRaises(editor.PlanError):
                editor.rename(sample(), old, new)

    def test_case_only_rename(self):
        changed = editor.rename(sample(), "Yard", "YARD")
        self.assertEqual([r[0] for r in editor.layers(changed)], ["YARD", "Spurs"])
        with self.assertRaises(editor.PlanError):
            editor.rename(sample(), "Yard", "Yard")

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.any"
            path.write_bytes(sample())
            result = subprocess.run([sys.executable, editor.__file__, "rename", path,
                                     "Yard", "Main", path], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(path.read_bytes(), sample())


class Visibility(unittest.TestCase):
    def test_exact_diff_and_roundtrip(self):
        source = sample()
        offsets = {h for _, _, h in editor.layers(source)}
        revised = editor.view(source, ["Yard"])
        self.assertEqual(editor.visibility(revised), {"Yard": True, "Spurs": False})
        self.assertEqual({i for i, (a, b) in enumerate(zip(source, revised)) if a != b}, offsets)
        self.assertEqual(editor.view(revised, ["Spurs"]), source)

    def test_preset_from_a_windows_shell(self):
        for codec in ("utf-8", "utf-8-sig", "utf-16"):
            self.assertEqual(editor.saved_names(json.dumps(["Yard"]).encode(codec)), ["Yard"])
        with tempfile.TemporaryDirectory() as tmp:
            plan, saved, out = (Path(tmp) / n for n in ("test.any", "saved.json", "out.any"))
            plan.write_bytes(sample())
            saved.write_bytes(json.dumps(["Spurs"]).encode("utf-16"))
            done = subprocess.run([sys.executable, editor.__file__, "view", plan, saved, out], capture_output=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(editor.visibility(out.read_bytes()), {"Yard": False, "Spurs": True})
            saved.write_bytes(b"\xff\xfe\x00")
            bad = subprocess.run([sys.executable, editor.__file__, "view", plan, saved, Path(tmp) / "no.any"], capture_output=True)
            self.assertEqual(bad.returncode, 2)
            self.assertNotIn(b"Traceback", bad.stderr)

    def test_bad_input(self):
        for names in ([], ["Yard", "Yard"], ["yard"], ["Other"], "Yard", [1]):
            with self.assertRaises(editor.PlanError):
                editor.view(sample(), names)
        data = bytearray(sample())
        data[editor.layers(data)[0][2]] = 2
        with self.assertRaises(editor.PlanError):
            editor.view(data, ["Spurs"])
        with self.assertRaises(editor.PlanError):
            editor.visibility(sample().replace(
                struct.pack("<Q", 5) + b"Spurs", struct.pack("<Q", 4) + b"yard"))
