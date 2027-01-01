"""The home masts (schematic.mast_rule), on the example railroad and on small hand-made bands."""
import unittest

import helpers  # noqa: F401  the plugin on the module path
import signal_plan
from schematic import mast_rule
from schematic.core import SchematicError
from schematic.mast_rule import Rules

made = signal_plan.made
SIDING = [("M", "1A", "Open", 200.0), ("S1", "1B", "5A", 90.0), ("S2", "5B", "3C", 90.0), ("X", "5C", "5BC", 20.0),
          ("N", "3A", "Far", 200.0)]           # from switch 1 through a crossover's half at 5 to switch 3


def masts(drawn, rules):
    return {m["name"]: (m["node"] + m["leg"], m["kind"]) for m in mast_rule.home_masts(drawn, rules)}


class Example(unittest.TestCase):
    def test_every_home_mast(self):
        got = mast_rule.home_masts(signal_plan.drawn(), signal_plan.RULES)
        self.assertEqual({m["name"]: (m["track"], m["kind"]) for m in got}, {
            "2R": ("Track 1-H2", "two-searchlight"),
            "3LA": ("Track 2-6 1", "one-searchlight"), "3LB": ("Track 2-6 2", "one-searchlight"),
            "4RA": ("Track 3-6 1", "two-searchlight"), "4RB": ("Track 3-6 2", "two-searchlight"),
            "5L": ("Track 4-5", "two-searchlight"),
            "6R": ("Track 4-5", "two-searchlight"),
            "6LA": ("Track 5 Loop 1", "one-low"), "6LB": ("Track 5 Loop 2", "one-low"),
            "7RA": ("Track 2-6 1", "two-searchlight"), "7RB": ("Track 2-6 2", "two-searchlight"),
            "7LA": ("Track 3-6 1", "two-searchlight"), "7LB": ("Track 3-6 2", "two-searchlight"),
            "12LA": ("Track 11 Spur", "one-low"), "12LB": ("Track 11-12", "one-low"),
            "22R": ("Track 4-21", "two-searchlight"), "22L": ("Track 21-22", "one-searchlight"),
            "23R": ("Track 21-22", "two-searchlight"), "23L": ("Track 22-H1", "one-searchlight")})
        corner = {m["name"]: m["protects"] for m in got if m["protects"]}
        self.assertEqual(corner, {"7RA": "OS 6a", "7LA": "OS 6b", "7LB": "OS 6c", "7RB": "OS 6d"})
        self.assertTrue(all((m["dir"] == "west") == (m["letter"] == "L") for m in got))

    def test_a_split_track_is_faced_by_its_half_at_each_end(self):
        got = mast_rule.home_masts(signal_plan.drawn(), signal_plan.RULES._replace(split=frozenset({"Track 21-22"})))
        self.assertEqual({m["name"]: m["track"] for m in got if "21-22" in m["track"]},
                         {"22L": "Track 21-22 1", "23R": "Track 21-22 2"})

    def test_a_double_crossover_needs_its_corner_blocks(self):
        with self.assertRaisesRegex(SchematicError, "double crossover 6: no corner block given for leg A"):
            mast_rule.home_masts(signal_plan.drawn(), signal_plan.RULES._replace(corners={}))


class Placing(unittest.TestCase):
    def test_a_track_inside_an_interlocking_that_holds_a_train_has_a_mast_at_each_end(self):
        ends = {"X": "open", "Y": "open"}
        for cm, no_train, want in ((200.0, (), {"1A", "1B", "3A", "3B"}), (150.0, (), {"1A", "3B"}),
                                   (200.0, [frozenset("13")], {"1A", "3B"})):
            with self.subTest(cm=cm, no_train=no_train):
                drawn = made([("W", "X", "1A", 200.0), ("I", "1B", "3A", cm), ("E", "3B", "Y", 200.0)], ends=ends)
                rules = Rules({"1": "CP", "3": "CP"}, 150.0, no_train=frozenset(no_train))
                self.assertEqual({leg for leg, _kind in masts(drawn, rules).values()}, want)

    def test_a_mast_kept_only_by_one_that_is_left_out_goes_too(self):
        tracks = [("W", "X", "1A", 200.0), ("I", "1B", "3A", 200.0), ("S", "1C", "P", 20.0), ("T", "3B", "Q", 20.0),
                  ("U", "3C", "R", 20.0)]
        rules = Rules({"1": "CP 1", "3": "CP 3"}, 150.0)
        self.assertEqual(masts(made(tracks), rules), {})
        self.assertEqual(masts(made(tracks, ends={"X": "helix"}), rules), {"2L": ("1B", "one-searchlight")})

    def test_a_route_back_to_its_own_mast_reaches_no_other_signal(self):
        tracks = [("P", "1A", "7B", 200.0), ("Q", "1B", "7A", 200.0), ("S", "1C", "X", 20.0), ("T", "7C", "Y", 20.0)]
        self.assertEqual(masts(made(tracks), Rules({"1": "CP 1"}, 150.0)), {})

    def test_a_spur_off_the_main_outside_an_interlocking_has_an_exit_dwarf(self):
        tracks = [("M", "X", "7A", 200.0), ("N", "7B", "Y", 200.0), ("Spur", "7C", "Z", 60.0)]
        ends = {"X": "helix", "Y": "helix"}
        self.assertEqual(masts(made(tracks, main="MN", ends=ends), Rules({}, 150.0)), {"8L": ("7C", "one-low")})
        self.assertEqual(masts(made(tracks, ends=ends), Rules({}, 150.0)), {})

    def test_what_cannot_be_named_stops(self):
        ends = {k: "open" for k in "XYZ"}
        star = [("P", "1A", "X", 200.0), ("Q", "1B", "Y", 200.0), ("R", "1C", "Z", 200.0)]
        with self.assertRaisesRegex(SchematicError, "switch 1: 3 masts for direction L"):
            mast_rule.letter_masts([dict(number=2, letter="L")] * 3, {})
        drawn = made(star, ends=ends)
        drawn.bands[0][1]["nodes"]["1"]["label"] = "West"
        with self.assertRaisesRegex(SchematicError, "switch West: a home mast is numbered one above its switch"):
            mast_rule.home_masts(drawn, Rules({"West": "CP"}, 150.0))
        loop = made([("L", "1A", "1B", 400.0), ("R", "1C", "X", 200.0)], ends=ends)
        with self.assertRaisesRegex(SchematicError, "leaves from leg A; a loop's halves leave from legs B and C"):
            mast_rule.home_masts(loop, Rules({"1": "CP"}, 150.0))
        with self.assertRaisesRegex(SchematicError, "Main level: no switch directions"):
            mast_rule.home_masts(drawn._replace(rails={}), Rules({}, 150.0))


class RunningTracks(unittest.TestCase):
    def running(self, cp_of, main=(), half="5B"):
        drawn = made(SIDING, main=main)
        drawn.bands[0][1]["nodes"]["5B"]["label"] = half
        return mast_rule.running_tracks(drawn.bands, drawn.found, cp_of)

    def test_a_siding_through_a_crossovers_half_joins_two_interlockings(self):
        self.assertEqual(self.running({"1": "West", "3": "East"}), {"S1", "S2"})

    def test_no_running_track(self):
        for why, given in (("one interlocking at both ends", dict(cp_of={"1": "West", "3": "West"})),
                           ("an end in none", dict(cp_of={"1": "West"})),
                           ("a main track ends the chain", dict(cp_of={"1": "West", "3": "East"}, main=["S2"])),
                           ("a plain switch", dict(cp_of={"1": "West", "3": "East"}, half="9"))):
            with self.subTest(why):
                self.assertEqual(self.running(**given), set())


if __name__ == "__main__":
    unittest.main()
