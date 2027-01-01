"""The home masts (schematic.mast_rule), on the example railroad and on small hand-made bands."""
import unittest

import helpers  # noqa: F401  the plugin on the module path
import signal_plan
from schematic import mast_rule
from schematic.block_overrides import MastExceptions, MastRow, Overrides, mast_exceptions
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
            "5LA": ("Track 4-21", "two-searchlight"), "5LB": ("Track 4-5", "two-searchlight"),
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
    def test_a_track_that_holds_a_train_splits_an_interlocking_in_two(self):
        rules, high = Rules({"1": "CP", "3": "CP"}, 150.0), "one-searchlight"
        one, two = {"1": ("CP", "1"), "3": ("CP", "1")}, {"1": ("CP", "1"), "3": ("CP", "3")}
        for cm, no_train, inner, parts in (
                (200.0, (), {"1B": high, "3A": "two-searchlight"}, two), (150.0, (), {}, one),
                (200.0, [frozenset("13")], {}, one)):
            with self.subTest(cm=cm, no_train=no_train):
                drawn = made([("W", "X", "1A", 200.0), ("I", "1B", "3A", cm), ("E", "3B", "Y", 200.0),
                              ("F", "3C", "Z", 200.0)], ends={"X": "open", "Y": "open", "Z": "open"})
                given = rules._replace(no_train=frozenset(no_train))
                self.assertEqual(mast_rule.interlockings(drawn.found, given), parts)
                got = dict(masts(drawn, given).values())
                self.assertEqual({leg: kind for leg, kind in got.items() if leg in ("1B", "3A")}, inner)
                self.assertEqual(got.keys() - {"1B", "3A"}, {"1A", "3B", "3C"})

    def test_a_long_way_round_splits_nothing_and_is_off_the_main(self):
        drawn = made([("Short", "1B", "3B", 30.0), ("Round", "1C", "3C", 400.0), ("W", "X", "1A", 200.0)])
        rules = Rules({"1": "CP", "3": "CP"}, 150.0)
        self.assertEqual(set(mast_rule.interlockings(drawn.found, rules).values()), {("CP", "1")})
        self.assertEqual({leg: k for leg, k in masts(drawn, rules).values() if leg != "1A"},
                         {"1C": "one-low", "3C": "one-low"})
        given = rules._replace(given=MastExceptions(running=frozenset({"Round"})))
        self.assertEqual({leg: k for leg, k in masts(drawn, given).values() if leg != "1A"},
                         {"1C": "one-searchlight", "3C": "one-searchlight"})

    def test_a_switch_outside_an_interlocking_joins_no_two_inside(self):
        drawn = made([("W", "1A", "9A", 130.0), ("E", "9B", "3A", 130.0), ("S", "9C", "Q", 20.0),
                      ("Siding", "1C", "3C", 270.0)], main="WE")
        got = dict(masts(drawn, Rules({"1": "CP", "3": "CP"}, 150.0)).values())
        self.assertEqual((got["1C"], got["3C"]), ("one-searchlight", "one-searchlight"))

    def test_a_mast_whose_routes_reach_no_signal_is_placed_unless_the_owner_leaves_it_out(self):
        tracks = [("W", "X", "1A", 200.0), ("S", "1B", "P", 20.0), ("T", "1C", "Q", 20.0)]
        rules = Rules({"1": "CP"}, 150.0)
        self.assertEqual(masts(made(tracks), rules), {"2R": ("1A", "two-low")})
        given = rules._replace(given=MastExceptions(no_home=frozenset({("W", "1")})))
        self.assertEqual(masts(made(tracks), given), {})

    def test_a_mast_has_the_second_head_of_one_left_out_on_its_routes(self):
        drawn = made([("W", "X", "1B", 200.0), ("M", "1A", "3B", 200.0), ("N", "3A", "5A", 200.0),
                      ("E", "5B", "Y", 200.0), ("F", "5C", "Z", 200.0)])
        rules = Rules({"1": "West", "3": "Middle", "5": "East"}, 150.0)
        for no_home, want in (((), "one-low"), ([("M", "3")], "one-low"), ([("M", "3"), ("N", "5")], "two-low")):
            with self.subTest(no_home=no_home):
                given = rules._replace(given=MastExceptions(no_home=frozenset(no_home)))
                self.assertEqual(dict(masts(drawn, given).values())["1B"], want)

    def test_a_short_track_to_a_bumper_has_no_mast_and_one_that_runs_off_the_drawing_has(self):
        tracks = [("W", "X", "1A", 200.0), ("S", "1B", "P", 20.0), ("T", "1C", "Q", 20.0)]
        self.assertEqual(masts(made(tracks, ends={"Q": "open"}), Rules({"1": "CP"}, 150.0)),
                         {"2R": ("1A", "two-low"), "2L": ("1C", "one-low")})

    def test_a_spur_outside_an_interlocking_has_an_exit_dwarf_only_by_override(self):
        drawn = made([("M", "X", "7A", 200.0), ("N", "7B", "Y", 200.0), ("Spur", "7C", "Z", 60.0)], main="MN")
        self.assertEqual(masts(drawn, Rules({}, 150.0)), {})
        given = Rules({}, 150.0, given=MastExceptions(exit_dwarfs=frozenset({"Spur"})))
        self.assertEqual(masts(drawn, given), {"8L": ("7C", "one-low")})

    def test_an_exit_dwarf_at_a_double_crossover_protects_its_corner_block(self):
        drawn = made([("M", "X", "7A", 200.0), ("N", "7B", "Y", 200.0), ("P", "7D", "Q", 200.0),
                      ("Spur", "7C", "Z", 60.0)])
        drawn.bands[0][1]["nodes"]["7"]["kind"] = "dx"
        rules = Rules({"7": "CP"}, 150.0, {"7": {leg: f"OS 7{leg.lower()}" for leg in "ABCD"}},
                      given=MastExceptions(exit_dwarfs=frozenset({"Spur"})))
        got, = (m for m in mast_rule.home_masts(drawn, rules) if m["leg"] == "C")
        self.assertEqual((got["protects"], got["kind"]), ("OS 7c", "two-low"))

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


class Exceptions(unittest.TestCase):
    """The owner's mast rows, by the tracks of a plain switch 1 between tracks W and S and a spur T."""

    def given(self, **rows):
        drawn = made([("W", "3A", "1A", 200.0), ("S", "1B", "5A", 200.0), ("T", "1C", "Q", 60.0)])
        return mast_exceptions(drawn.found, drawn.levels, Overrides("list.csv", **rows))

    def test_rows_name_tracks_by_their_end_switches(self):
        got = self.given(running=[MastRow(2, 1, ("1", "5")), MastRow(3, 2, ("1", "9"))],      # line 3: another level
                         no_home=[MastRow(4, 1, ("1", "3"), end="1")], exit_dwarfs=[MastRow(5, 1, ("1", ""))])
        self.assertEqual(got, MastExceptions(frozenset("S"), frozenset({("W", "1")}), frozenset("T")))

    def test_a_row_that_does_not_fit_stops(self):
        helix = made([("Up", "X", "1A", 200.0)], ends={"X": "helix"})
        with self.assertRaisesRegex(SchematicError, "end H is neither end switch of Up"):
            mast_exceptions(helix.found, helix.levels,
                            Overrides("list.csv", no_home=[MastRow(2, 1, ("1", "H"), end="H")]))
        for message, rows in (
                ("no track runs Switch 1 to Switch 9", dict(running=[MastRow(2, 1, ("1", "9"))])),
                ("end blank is neither end switch of W", dict(no_home=[MastRow(2, 1, ("1", "3"))])),
                ("W is no spur", dict(exit_dwarfs=[MastRow(2, 1, ("1", "3"))]))):
            with self.subTest(message), self.assertRaisesRegex(SchematicError, "list.csv: line 2 .*: " + message):
                self.given(**rows)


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
