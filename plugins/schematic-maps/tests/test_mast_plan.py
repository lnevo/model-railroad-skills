"""Every mast of a sheet (schematic.mast_plan), on the example railroad and on small hand-made runs."""
import contextlib
import io
import unittest

import helpers  # noqa: F401  the plugin on the module path
import signal_plan
from schematic import block_layer, mast_plan, mast_rule
from schematic.block_layer import Layer
from schematic.core import SchematicError
from schematic.mast_plan import BlockRun, Line, Naming, Pending

MILE_CM = 63360 * 2.54 / 87.1


def end_of(block):
    if not block.startswith("Track "):
        raise ValueError(f"{block} is no track")
    return "End of " + block.removeprefix("Track ")


NAMING = Naming({1: Line("U"), 2: Line()}, 87.1, end_of)


class Example(unittest.TestCase):
    def setUp(self):
        drawn = signal_plan.drawn()             # switch 5, where the loop starts and ends, is at MP 2
        bands = [(title, {**band, "mp": {"loop": ("S5", 2.0, 0.0, "S5")} if "S5" in band["nodes"] else {}}, o)
                 for title, band, o in drawn.bands]
        self.drawn = drawn._replace(bands=bands)
        self.home = mast_rule.home_masts(self.drawn, signal_plan.RULES)
        self.layer = block_layer.layer(bands, drawn.found, drawn.levels, corners=signal_plan.CORNERS,
                                       posts=mast_rule.home_posts(self.home))

    def plan(self, **given):
        return mast_plan.plan(self.drawn, signal_plan.RULES, self.layer, NAMING, **given)

    def test_a_pair_at_the_loops_turnback(self):
        west, east = self.plan()["intermediates"]
        self.assertEqual((west["name"], west["dir"], west["facing"], west["protects"], west["cp"]),
                         ("21", "west", "Track 5 Loop 2", "Track 5 Loop 1", "Loop"))
        self.assertEqual((east["name"], east["dir"], east["facing"], east["protects"]),
                         ("22", "east", "Track 5 Loop 1", "Track 5 Loop 2"))
        self.assertEqual((west["milepost"], west["dist"], west["total"]), (2.142, 261.8, 523.6))

    def test_a_virtual_mast_at_each_buffer_stop_a_route_reaches_first(self):
        got = self.plan()["virtual"]
        self.assertEqual([(m["name"], m["dir"], m["needed_by"]) for m in got], [
            ("End of 8 Spur", "west", ["5LA", "5LB"]), ("End of 11 Spur", "east", ["2R"]),
            ("End of 12 Spur", "east", ["2R"]), ("End of 13 Spur 1", "east", ["2R"]),
            ("End of 13 Spur 2", "east", ["2R"]), ("End of 21 Spur", "east", ["22R"]),
            ("End of 22 Spur", "east", ["23R"])])

    def test_a_home_mast_on_the_main_with_no_signal_before_it_is_reported(self):
        def report(drawn):
            with contextlib.redirect_stderr(io.StringIO()) as said:
                mast_plan.plan(drawn, signal_plan.RULES, self.layer, NAMING)
            return said.getvalue()
        self.assertEqual(report(self.drawn), "")
        self.assertEqual(report(self.drawn._replace(joined={k: v for k, v in self.drawn.joined.items()
                                                            if k[1].startswith("LINK")})),
                         "".join(f"mast_plan: no signal governs the approach to home signal {m} (49 CFR 236.310)\n"
                                 for m in ("23L on Track 22-H1", "2R on Track 1-H2")))

    def test_home_masts_given_are_the_ones_used(self):
        self.assertEqual(self.plan(home=self.home), self.plan())

    def test_what_is_missing_or_named_twice_stops(self):
        with self.assertRaisesRegex(SchematicError, "mast names given twice: 2R"):
            self.plan(home=[*self.home, self.home[-1] | {"name": "2R"}])
        del self.layer.cm["Track 11 Spur"]
        with self.assertRaisesRegex(SchematicError, r"no length for block\(s\) \['Track 11 Spur'\]"):
            self.plan()
        del self.layer.bands[0]
        with self.assertRaisesRegex(SchematicError, r"no block layer for band\(s\) \['Upper level'\]"):
            self.plan()


class Intermediates(unittest.TestCase):
    """A track from switch 1 (at MP 6.5) to switch 3, in two blocks."""
    CM = {"OS 1": 20.0, "West": 300.0, "East": 250.0, "OS 3": 30.0}

    def pairs(self, cp_of, *, main=True, mp=(6.5, 6.6), cm=None, line=Line()):
        drawn = signal_plan.made([("T", "1B", "3A", 600.0)], main=["T"] if main else [])
        drawn.bands[0][1]["mp"] = {"T": ("1", mp[0], mp[1] - mp[0], "3")} if mp else {}
        layer = Layer(bands={0: dict(os={"1": "OS 1", "3": "OS 3"}, blocks={"T": list(self.CM)})}, cm=cm or self.CM)
        runs = {0: mast_plan.run_blocks(drawn.bands[0][1], layer.bands[0])}
        return mast_plan.intermediates(drawn, mast_rule.Rules(cp_of, 150.0), layer, Naming({1: line}, 87.1, end_of),
                                       runs)

    def test_a_pair_where_both_blocks_hold_a_train(self):
        west, east = self.pairs({"1": "CP 1"})
        self.assertEqual(west, dict(
            name="67", level=1, band=0, dir="west", protects="West", facing="East",
            milepost=round(6.5 + 320 / MILE_CM, 3), start=("1", "B"), end=("3", "A"), to=("1", "B"), toward="1",
            other="3", dist=320.0, total=600.0, cp="CP 1"))
        self.assertEqual((east["name"], east["facing"], east["protects"], east["toward"], east["dist"], east["cp"]),
                         ("66", "West", "East", "3", 280.0, "CP 1"))
        self.assertEqual(self.pairs({"1": "CP 1"}, cm=self.CM | {"East": 150.0}), [])

    def test_west_is_toward_the_lower_milepost(self):
        west, _east = self.pairs({"1": "CP 1"}, mp=(7.0, 6.5))
        self.assertEqual((west["toward"], west["facing"], west["protects"]), ("3", "West", "East"))

    def test_the_count_reaches_both_ends_of_its_last_track(self):
        drawn = signal_plan.made([("T", "1B", "3A", 600.0)])
        band = drawn.bands[0][1]
        for u in ("1", "3"):                            # the plan may write the track either way round
            self.assertEqual(mast_plan.node_mileposts(band | {"mp": {"T": ("1", 6.5, 0.5, u)}}), {"1": 6.5, "3": 7.0})

    def test_only_on_running_track_with_an_end_in_an_interlocking(self):
        self.assertEqual(self.pairs({}), [])
        self.assertEqual(self.pairs({"1": "CP 1"}, main=False), [])
        self.assertEqual(len(self.pairs({"1": "CP 1", "3": "CP 1"}, main=False)), 2)    # back to the one it left
        self.assertEqual(len(self.pairs({"1": "CP 1", "3": "CP 3"}, main=False)), 2)    # a passing siding

    def test_off_the_milepost_count_stops(self):
        with self.assertRaisesRegex(SchematicError, r"West\|East cannot be numbered: switch 1 is not on the milepost"):
            self.pairs({"1": "CP 1"}, mp=None)


class Numbers(unittest.TestCase):
    def test_odd_west_even_east_from_the_tenth_cut_not_rounded(self):
        for mp, want in ((6.7, (67, 68)), (6.6, (67, 66)), (6.799, (67, 68)), (0.7 + 0.1, (9, 8)), (12.34, (123, 124))):
            with self.subTest(mp=mp):
                self.assertEqual(tuple(mast_plan.signal_number(mp, west, Line()) for west in (True, False)), want)

    def test_a_number_past_the_lines_last_stops(self):
        self.assertEqual(mast_plan.signal_number(9.8, False, Line(last=98)), 98)
        with self.assertRaisesRegex(SchematicError, "MP 9.80 gives intermediate number 99; .* stop at 98"):
            mast_plan.signal_number(9.8, True, Line(last=98))

    def names(self, *mileposts, line=Line()):
        pending = [Pending(line, mast_plan.signal_number(mp, True, line), mp, dict(dir="west")) for mp in mileposts]
        with contextlib.redirect_stderr(io.StringIO()) as said:
            got = mast_plan.assign_numbers(pending)
        return [m["name"] for m in got], said.getvalue()

    def test_the_lower_milepost_keeps_a_number_two_share(self):
        self.assertEqual(self.names(6.7, 6.6), (["69", "67"], "mast_plan: MP 6.700 would be intermediate 67, which MP "
                                                              "6.600 holds; named 69\n"))
        self.assertEqual(self.names(6.6, 6.7, 6.9)[0], ["67", "71", "69"])      # never another's own number
        self.assertEqual(self.names(6.6, 6.9, line=Line("B")), (["B67", "B69"], ""))

    def test_a_shift_past_the_lines_last_stops(self):
        with self.assertRaisesRegex(SchematicError, "intermediate 97 is held by MP 9.600 and the next free number 99"):
            self.names(9.6, 9.7, line=Line(last=98))


class Virtual(unittest.TestCase):
    """Home mast 2R enters switch 1, whose legs B and C end at buffer stops."""
    RUNS = [BlockRun(("1", "B"), ["Track P"], ("P", "E")), BlockRun(("1", "C"), ["Track Q"], ("Q", "E"))]

    def stops(self, message, runs):
        drawn = signal_plan.made([("M", "1A", "X", 200.0), ("P", "1B", "P", 60.0), ("Q", "1C", "Q", 60.0)])
        cm = dict.fromkeys((b for r in runs for b in r.blocks), 60.0)
        with self.assertRaisesRegex(SchematicError, message):
            mast_plan.virtual_masts(drawn, [dict(name="2R", band=0, node="1", leg="A")], {0: runs}, cm, NAMING)

    def test_a_buffer_stop_that_cannot_have_a_mast_stops(self):
        here, there = self.RUNS
        self.stops("the routes of 2R end at buffer stop Q on 'Main level', which no track from a switch", [here])
        self.stops("buffer stop Q on 'Main level': Spur is no track", [here, there._replace(blocks=["Spur"])])
        self.stops("two buffer stops would give one virtual mast name: End of P", [here, there._replace(blocks=["Track P"])])


if __name__ == "__main__":
    unittest.main()
