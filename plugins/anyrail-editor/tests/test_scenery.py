import struct
import unittest
from recipes.scenery import shape


class Shapes(unittest.TestCase):
    def test_records(self):
        for code, fixed, width in [(49, 104, .075), (103, 69, None)]:
            template = bytearray(fixed + 36*3)
            struct.pack_into("<H", template, 0, code)
            for k in (26, 34+22*3):
                struct.pack_into("<Q", template, k, 3)
            points = [(1, 2), (3, 2), (3, 4), (1, 4)]
            record, end = shape(template, points, 100, 88, 4, "ffaa00", width)
            self.assertEqual(len(record), fixed+36*4)
            self.assertEqual(end, 109)
            self.assertEqual(struct.unpack_from("<HIdd", record, 34), (53, 101, 2.54, 5.08))
            self.assertEqual(struct.unpack_from("<HIII", record, 46+22*4), (53, 101, 105, 0))
            for bad in (template[:-1], template + b"x"):
                with self.assertRaises(ValueError):
                    shape(bad, points, 100, 88, 4, "ffaa00", width)
