"""The OS block a link joins, and the pieces of a track given to OS blocks (schematic.block_pieces)."""
import unittest

import helpers  # noqa: F401  the plugin on the module path
from schematic import block_pieces as bp


def track(a, b, cm):
    """A track from switch `a` (node na, leg A) to switch `b` (node nb, leg B), one strand."""
    return dict(name=f"Track {a}-{b}", ends=(("sw", a), ("sw", b)), legs=[("n" + a, "A"), ("n" + b, "B")], cm=cm,
                strands=["s1"])


class Links(unittest.TestCase):
    def test_a_link_is_short_and_between_two_switches(self):
        self.assertTrue(bp.is_link(track("1", "3", 49.9), 50.0))
        self.assertFalse(bp.is_link(track("1", "3", 50.0), 50.0))
        self.assertFalse(bp.is_link(track("1", "1", 10.0), 50.0))       # a loop back to its switch

    def test_a_link_is_in_the_lower_numbered_switchs_block(self):
        self.assertEqual(bp.link_block(track("10", "9", 20.0), {"10": "OS 10", "9": "OS 9"}, {},
                                       bp.Problems(1, "", []))[0], "OS 9")

    def test_a_home_mast_facing_the_link_sends_it_to_the_other_end(self):
        bad, ends, t = [], {"1": "OS 1", "3": "OS 3"}, track("1", "3", 20.0)
        block, why = bp.link_block(t, ends, {"1": "2L"}, bp.Problems(2, "o.csv", bad))
        self.assertEqual(block, "OS 3")
        self.assertIn("Mast 2L stands at Switch 1", why)
        self.assertEqual(bp.link_block(t, ends, {"1": "2L", "3": "4R"}, bp.Problems(2, "o.csv", bad)), (None, None))
        self.assertIn("a home mast facing it at both ends (Mast 2L at Switch 1, Mast 4R at Switch 3)", bad[0])

    def test_a_double_crossover_end_takes_its_corner_block(self):
        t, bad = track("5", "7", 30.0), []
        nodes, os_ = {"n5": {"kind": "dx"}, "n7": {"kind": "switch"}}, {"n5": "OS 5", "n7": "OS 7"}
        self.assertEqual(bp.end_blocks(t, nodes, os_, {"5": {"A": "OS 5a"}}, bp.Problems(2, "", bad)),
                         {"5": "OS 5a", "7": "OS 7"})
        self.assertEqual(bp.end_blocks(t, nodes, os_, {}, bp.Problems(2, "", bad)), {"5": None, "7": "OS 7"})
        self.assertIn("double crossover 5 at leg A, which has no corner block", bad[0])


class Pieces(unittest.TestCase):
    def pieces(self, gifts, cm=40.0):
        bad = []
        return bp.given_pieces(track("1", "3", cm), {end: bp.Gift(*g) for end, g in gifts.items()}, "Track 1-3",
                               {"1": "OS 1", "3": "OS 3"}, bp.Problems(1, "o.csv", bad)), bad

    def test_the_whole_track_is_one_piece(self):
        self.assertEqual(self.pieces({"": ("OS 3", 4)}), ([("Track 1-3", "OS 3", 4, 40.0)], []))

    def test_pieces_at_both_ends_share_the_track(self):
        self.assertEqual(self.pieces({"1": ("OS 1", 4), "3": ("OS 3", 5)}, cm=41.0)[0],
                         [("Track 1-3 at 1", "OS 1", 4, 20.5), ("Track 1-3 at 3", "OS 3", 5, 20.5)])

    def test_a_piece_at_one_end_leaves_the_rest_its_own_block(self):
        self.assertEqual(self.pieces({"3": ("OS 3", 4, 15.0)})[0],
                         [("Track 1-3", "Track 1-3", 0, 25.0), ("Track 1-3 at 3", "OS 3", 4, 15.0)])

    def test_each_bad_row_names_its_line(self):
        for gifts, why in (
                ({"": ("OS 3", 4, 5.0)}, "only a piece at one end takes its length"),
                ({"": ("OS 9", 4)}, "the OS block of neither"),
                ({"1": ("OS 3", 4, 5.0)}, "not that switch's OS block OS 1"),
                ({"1": ("OS 1", 4, 5.0), "3": ("OS 3", 5)}, "share the track evenly"),
                ({"1": ("OS 1", 4)}, "give its cm"),
                ({"1": ("OS 1", 4, 40.0)}, "under the track's 40")):
            with self.subTest(why=why):
                got, bad = self.pieces(gifts)
                self.assertIsNone(got)
                self.assertRegex(bad[0], rf"^o\.csv line 4: .*{why}")


if __name__ == "__main__":
    unittest.main()
