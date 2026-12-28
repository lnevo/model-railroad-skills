import struct
import unittest

from recipes.scenery import CURVED, ROUND, SHARP, corner_modes, shape, with_corners


def sample(code, modes=(0, 0, 0), order=(0, 1, 2)):
    """Synthetic triangle or open line with three definitions and three references."""
    data = bytearray(struct.pack("<HIIQdQ", code, 10, 7, 0, 1.25, 3))
    for handle, x, y in [(11, 1, 1), (12, 4, 1), (13, 4, 6)]:
        data.extend(struct.pack("<HIdd", 53, handle, x, y))
    data.extend(struct.pack("<QI", 3, 0))
    for i, point in enumerate(order):
        data.extend(struct.pack("<HIII", 53, 11 + point, 14 + i, modes[point]))
    style = bytearray(58 if code == 49 else 23)
    if code == 49:
        style[4:7] = bytes((128, 90, 60))
    else:
        style[-7:-4] = style[5:8] = bytes((120, 50, 10))
    struct.pack_into("<d", style, 8, .05)
    data.extend(style)
    return data


POINTS = [(1, 2), (3, 2), (3, 4), (1, 4)]
TYPES = [(49, 104, .075), (103, 69, None)]
TABLE = 34 + 22 * 3
REFS = TABLE + 12


class Shapes(unittest.TestCase):
    def test_records(self):
        for code, fixed, width in TYPES:
            template = sample(code)
            record, end = shape(template, POINTS, 100, 88, 4, "ffaa00", width)
            self.assertEqual(len(record), fixed+36*4)
            self.assertEqual(end, 109)
            self.assertEqual(struct.unpack_from("<HIdd", record, 34), (53, 101, 2.54, 5.08))
            self.assertEqual(struct.unpack_from("<HIII", record, 46+22*4), (53, 101, 105, 0))
            self.assertEqual(corner_modes(record), (0, 0, 0, 0))
            for bad in (template[:-1], template + b"x"):
                with self.assertRaises(ValueError):
                    shape(bad, POINTS, 100, 88, 4, "ffaa00", width)

    def test_mixed_corners_on_new_geometry(self):
        for code, _, width in TYPES:
            template = sample(code, (0, 2, 0))
            modes = (SHARP, ROUND, CURVED, SHARP)
            record, end = shape(template, POINTS, 100, 88, 4, "ffaa00", width,
                                corners=iter(modes))
            self.assertEqual(end, 109)
            self.assertEqual(corner_modes(record), (0, 1, 2, 0))
            for i, mode in enumerate(modes):
                self.assertEqual(struct.unpack_from("<HIII", record, 46 + 22*4 + 14*i),
                                 (53, 101 + i, 105 + i, mode))

    def test_no_silent_flattening(self):
        for code, _, width in TYPES:
            for mode in (1, 2):
                with self.assertRaisesRegex(ValueError, f"reference corner at offset {REFS+24}"):
                    shape(sample(code, (0, mode, 0)), POINTS, 100, 88, 4, "ffaa00", width)

    def test_reordered_references_and_exact_byte_changes(self):
        for code, _, _ in TYPES:
            record = sample(code, (0, 1, 2), order=(2, 0, 1))
            original = bytes(record)
            self.assertEqual(corner_modes(record), (0, 1, 2))
            revised = with_corners(record, (1, 1, 0))
            self.assertEqual(record, original)
            self.assertEqual(corner_modes(revised), (1, 1, 0))
            expected = bytearray(original)
            expected[REFS + 10] = 0
            expected[REFS + 24] = 1
            self.assertEqual(revised, expected)
            self.assertEqual(with_corners(revised, corner_modes(original)), original)

    def test_invalid_mode_lists(self):
        for modes in [(0, 1), (0, 0, 0, 0), (0, -1, 0), (0, 3, 0),
                      (0, True, 0), (0, 1.0, 0), "012", 1, {0, 1, 2}, {0: 2, 1: 1, 2: 0}]:
            with self.subTest(modes=modes):
                with self.assertRaisesRegex(ValueError, "corner mode"):
                    with_corners(sample(103), modes)
                with self.assertRaisesRegex(ValueError, "corner mode"):
                    shape(sample(49), POINTS[:3], 100, 88, 4, "ffaa00", .1, corners=modes)

    def check_refusal(self, offset, fmt, value, field):
        for code, _, width in TYPES:
            bad = sample(code)
            struct.pack_into(fmt, bad, offset, value)
            message = f"{field}.*offset {offset}\\b"
            with self.assertRaisesRegex(ValueError, message):
                shape(bad, POINTS, 100, 88, 4, "ffaa00", width, corners=[0]*4)
            with self.assertRaisesRegex(ValueError, message):
                corner_modes(bad)
            with self.assertRaisesRegex(ValueError, message):
                with_corners(bad, [0]*3)

    def test_header_field(self):
        self.check_refusal(10, "<Q", 1 << 48, "header field")

    def test_point_tag(self):
        self.check_refusal(34 + 2*22, "<H", 54, "point tag")

    def test_table_count(self):
        self.check_refusal(TABLE, "<Q", 2, "table count")

    def test_table_reserved_field(self):
        self.check_refusal(TABLE + 8, "<I", 1, "table field")

    def test_reference_tag(self):
        self.check_refusal(REFS + 14, "<H", 54, "reference tag")

    def test_unknown_reference_corner(self):
        self.check_refusal(REFS + 2*14 + 10, "<I", 257, "reference corner")

    def test_duplicate_point(self):
        self.check_refusal(34 + 22 + 2, "<I", 11, "point handle")

    def test_bad_point_reference(self):
        for point in (11, 99):
            self.check_refusal(REFS + 14 + 2, "<I", point, "point reference")

    def test_wrong_record_type(self):
        with self.assertRaisesRegex(ValueError, "type at offset 0"):
            shape(sample(49), POINTS, 100, 88, 4, "ffaa00")
