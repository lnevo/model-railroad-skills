import struct
import unittest

from recipes import grades


class Grades(unittest.TestCase):
    def test_reject_unknown(self):
        with self.assertRaises(ValueError):
            grades.render(b"unknown")

    def test_shared_joint(self):
        source = bytes(32)
        result = grades.patch(source, (0, 8, 16, 24), (8, 16), 10, 80)
        self.assertEqual(struct.unpack("<4d", result), (10, 12, 12, 10))

    def test_free_end(self):
        result = grades.patch(bytes(24), (0, 16), (16,), 0, 100)
        self.assertEqual(struct.unpack("<3d", result), (0, 0, 2.5))
