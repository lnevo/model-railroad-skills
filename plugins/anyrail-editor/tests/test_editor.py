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

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.any"
            path.write_bytes(sample())
            result = subprocess.run([sys.executable, editor.__file__, "rename", path,
                                     "Yard", "Main", path], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(path.read_bytes(), sample())
