"""The `switch_side` preference: a named switch drawn with its diverging side above or below its through track, with the
rows of the rest of the band left alone. Small made-up tracks only."""
import copy
import unittest
from unittest import mock

import helpers  # noqa: F401  (puts the plugin on the path)
from schematic import core, layout, report, sheet, sides
from schematic.core import SchematicError
from test_row_offset import CELL, branches, built, graph, made_up, solve, text_at, two_pieces, where

LADDER = "1A-e0 300,1B-e1 900,1C-2A 200,2B-e2 100,2C-e3 300"        # a spur off a main, with a switch on the spur


def handed(spec, hands):
    """made_up(spec), with the hands of switches 1, 2 and so on given."""
    g = made_up(spec)
    for n, hand in enumerate(hands, 1):
        g["nodes"][str(n)]["hand"] = hand
    return g


def siding():
    """A main 1 - 2 with a passing siding between the two switches' diverging legs."""
    g = graph([("w", "E", "1", "A", 300, True), ("1", "B", "2", "B", 900, True), ("1", "C", "2", "C", 800, False),
               ("2", "A", "e", "E", 300, True)], ["1", "2"], ["w", "e"])
    g["nodes"]["2"]["hand"] = -1        # it faces switch 1, so its siding is on its left where switch 1's is on its right
    return g


def crossover():
    """Two tracks that only a short crossover joins, by a leg C at each end."""
    return made_up("1C-2C 30,1A-e0 100,1B-e1 30,2A-e2 30,2B-e3 200")


def node(band, label):
    return next(n for n, d in band["nodes"].items() if d.get("label") == label)


def drawn_side(band, label):
    """-1 or 1: whether the switch's sloped leg goes above or below its through track, read from the rows."""
    return sides.sloped_leg(band["R"], band["nodes"], band["strands"], node(band, label))[2]


def other(band, label):
    """The side the switch is not drawn on."""
    return "above" if drawn_side(band, label) > 0 else "below"


def by_label(band):
    """{switch label or end id: hand} of the switches."""
    return {d["label"]: d["hand"] for d in band["nodes"].values() if d["kind"] == "switch"}


class Turned(unittest.TestCase):
    def test_each_side_can_be_asked_for_and_the_rest_keeps_its_rows(self):
        base = solve(branches())
        out = solve(branches(), switch_side={"31": other(base, "31")})
        self.assertEqual(drawn_side(out, "31"), -drawn_side(base, "31"))
        self.assertEqual(layout.check(out), [])
        a, b = where(base), where(out)
        gap = {n: b[n][1] - b["10"][1] - (a[n][1] - a["10"][1]) for n in a}     # rows from the main, before and after
        self.assertEqual({n for n, d in gap.items() if d}, {"e5"})
        self.assertEqual(min(out["R"]["srow"].values()), 0)

    def test_there_and_back_is_the_first_side(self):
        base = solve(branches())
        now = {-1: "above", 1: "below"}[drawn_side(base, "31")]
        out = solve(branches(), switch_side={"31": now})
        self.assertEqual((out["x"], out["R"], out["nodes"]), (base["x"], base["R"], base["nodes"]))

    def test_a_switch_beyond_keeps_its_side_and_the_part_clears_the_through_track(self):
        base = solve(made_up(LADDER))
        want = other(base, "1")
        out = solve(made_up(LADDER), switch_side={"1": want})
        self.assertEqual(drawn_side(out, "1"), -drawn_side(base, "1"))
        self.assertEqual(drawn_side(out, "2"), drawn_side(base, "2"))
        self.assertEqual(layout.check(out), [])
        rows = where(out)
        for n in ("2", "e2", "e3"):
            self.assertEqual(rows[n][1] < rows["1"][1], want == "above", n)

    def test_two_switches_one_beyond_the_other_both_turn(self):
        base = solve(made_up(LADDER))
        out = solve(made_up(LADDER), switch_side={n: other(base, n) for n in "12"})
        self.assertEqual([drawn_side(out, n) for n in "12"], [-drawn_side(base, n) for n in "12"])
        self.assertEqual(layout.check(out), [])
        a, b = where(base), where(out)
        self.assertEqual({n: b[n][1] - b["1"][1] for n in b}, {n: a["1"][1] - a[n][1] for n in a})      # the mirror image

    def test_a_siding_is_drawn_on_the_other_side_by_naming_both_its_switches(self):
        base = solve(siding())
        want = other(base, "1")
        out = solve(siding(), switch_side={"1": want, "2": want})
        self.assertEqual([drawn_side(out, n) for n in "12"], [-drawn_side(base, n) for n in "12"])
        self.assertEqual(layout.check(out), [])
        self.assertEqual(where(out)["1"][1], where(out)["2"][1])

    def test_a_crossovers_other_half_turns_with_it_and_the_log_says_so(self):
        base = solve(crossover())
        self.assertTrue(base["R"]["diag"])
        log = []
        out = layout.layout(crossover(), dict(sheet.DEFAULTS, switch_side={"1": other(base, "1")}), log)
        self.assertEqual([drawn_side(out, n) for n in "12"], [-drawn_side(base, n) for n in "12"])
        self.assertEqual(layout.check(out), [])
        self.assertTrue(any("switch 2 turns over too" in w for w in log), log)

    def test_the_hand_agrees_with_the_drawing(self):
        for g, names in ((branches(), ("31",)), (made_up(LADDER), ("1",)), (siding(), ("1", "2")),
                         (crossover(), ("1",))):
            base = solve(copy.deepcopy(g))
            out = solve(g, switch_side={n: other(base, n) for n in names})
            for n, d in out["nodes"].items():
                if d["kind"] == "switch":
                    _, sid, way = sides.sloped_leg(out["R"], out["nodes"], out["strands"], n)
                    self.assertEqual(core.legs(out["nodes"], n).index(sid), 0 if way < 0 else 1, d["label"])
            for n in names:
                self.assertEqual(by_label(out)[n], -by_label(base)[n])

    def test_row_offset_is_applied_to_the_turned_part(self):
        want = other(solve(branches()), "10")
        one = where(solve(branches(), switch_side={"10": want}))
        two = where(solve(branches(), switch_side={"10": want}, row_offset={"20": 1}))
        self.assertEqual(abs(two["20"][1] - two["10"][1]), abs(one["20"][1] - one["10"][1]) + 1)

    def test_absent_and_empty_draw_the_same(self):
        self.assertEqual(built(branches(), {}).svg(), built(branches(), {"switch_side": {}}).svg())

    def test_a_star_and_a_plan_part_number_are_understood(self):
        g = branches({"31": "31*"})
        want = other(solve(copy.deepcopy(g)), "31*")
        plain = where(solve(copy.deepcopy(g), switch_side={"31*": want}))
        self.assertEqual(where(solve(copy.deepcopy(g), switch_side={"31": want})), plain)
        g["nodes"]["31"]["alias"] = "TO7"
        self.assertEqual(where(solve(g, switch_side={"TO7": want})), plain)


class SeenByTheRest(unittest.TestCase):
    """Labels follow the override: numbers, station bars, station names and the fault report are made after it."""

    def test_numbers_station_bars_and_names_follow(self):
        # switch 2 hangs off switch 1's diverging leg, so turning switch 1 carries it to the other side of the main
        want = other(solve(made_up(LADDER)), "1")
        before, after = (built(made_up(LADDER), p) for p in ({}, {"switch_side": {"1": want}}))
        gap = lambda s: text_at(s.svg(), "2")[1] - text_at(s.svg(), "1")[1]
        sign = -1 if want == "above" else 1
        self.assertLess(sign * gap(before), 0)
        self.assertGreater(sign * gap(after), 0)
        self.assertEqual([f["faults"] for f in report.run(after).values()], [[]])
        self.assertEqual([len(b.get("unplaced", ())) for _, b, _ in after.bands], [0])
        # turning switch 31 changes how many rows the band has, and the bar and its name stand under the lowest one
        prefs = {"stations": {"Yard": ["30", "31"]}}
        side = other(solve(branches()), "31")
        before, after = (built(branches(), p) for p in (prefs, dict(prefs, switch_side={"31": side})))
        lowest = [max(s.bands[0][1]["R"]["srow"].values()) for s in (before, after)]
        self.assertNotEqual(*lowest)
        name = [text_at(s.svg(), "YARD") for s in (before, after)]
        self.assertAlmostEqual(name[1][1] - name[0][1], CELL * (lowest[1] - lowest[0]))

    def test_a_side_that_causes_a_fault_is_reported_not_refused(self):
        # switch 1's stub goes to the side of a loop's return, which it cannot get past on any row
        g = handed("1A-2B 400,2A-1B 30,1C-e0 100,2C-e1 100", (-1, 1))
        base = solve(copy.deepcopy(g))
        self.assertEqual(layout.check(base), [])
        s = built(g, {"switch_side": {"1": other(base, "1")}})
        faults = report.run(s)[s.bands[0][0]]["faults"]
        self.assertTrue(faults)
        self.assertIn("drawing faults", " ".join(s.log))
        self.assertIn("<svg", s.svg())

    def test_a_side_the_switch_is_drawn_on_already_changes_nothing_and_is_said(self):
        base = built(branches(), {})
        now = {-1: "above", 1: "below"}[drawn_side(base.bands[0][1], "31")]
        s = built(branches(), {"switch_side": {"31": now}})
        self.assertEqual(s.svg(), base.svg())
        self.assertIn(f"switch 31's diverging side is drawn {now} its through track without the preference", " ".join(s.log))

    def test_a_number_in_two_bands_is_said_in_the_log(self):
        log = built(two_pieces(), {"switch_side": {"20": "above"}}).log
        self.assertIn("fx: switch_side 20 turns a switch of that number in each of Fx level and Fx level, piece 2", log)

    def test_a_smaller_piece_that_cannot_be_drawn_names_the_preference_it_takes_with_it(self):
        real = layout.layout

        def fail_the_second(g, opts, w):
            if "b10" in g["nodes"]:
                raise SchematicError("no drawing found")
            return real(g, opts, w)

        g = two_pieces()
        g["nodes"]["20"]["label"] = "19"
        with mock.patch.object(layout, "layout", fail_the_second):
            log = built(g, {"switch_side": {"20": "above"}}).log
        self.assertIn("Fx level, piece 2: not drawn, no drawing found; its switch_side for switch 20 is not applied", log)


class FurtherOut(unittest.TestCase):
    """A turned part goes further out where the nearest rows leave more faults."""

    SPEC = ("1B-2B 100,1A-e0 300,1C-e1 50,2A-e2 400,2C-e3 400", (-1, -1))     # on the nearest rows the stubs overlap

    def nearest(self, g, wanted):
        with mock.patch.object(sides, "MAX_FURTHER", 0):
            return solve(copy.deepcopy(g), switch_side=wanted)

    def test_a_further_row_clears_the_faults_and_the_log_says_so(self):
        g, log = handed(*self.SPEC), []
        base = solve(copy.deepcopy(g))
        wanted = {"1": other(base, "1")}
        near = self.nearest(g, wanted)
        self.assertTrue(layout.check(near))
        out = layout.layout(g, dict(sheet.DEFAULTS, switch_side=wanted), log)
        self.assertEqual(layout.check(out), [])
        self.assertEqual(drawn_side(out, "1"), -drawn_side(base, "1"))
        more = abs(where(out)["e1"][1] - where(out)["1"][1]) - abs(where(near)["e1"][1] - where(near)["1"][1])
        self.assertGreater(more, 0)
        self.assertTrue(any(f"what hangs off switch 1 is drawn {more} row" in w for w in log), log)
        with mock.patch.object(sides, "MAX_FURTHER", more - 1):         # and it is the nearest row that does
            self.assertTrue(layout.check(solve(handed(*self.SPEC), switch_side=wanted)))

    def test_a_turn_without_faults_stays_on_the_nearest_rows(self):
        wanted = {"1": other(solve(made_up(LADDER)), "1")}
        near, out = self.nearest(made_up(LADDER), wanted), solve(made_up(LADDER), switch_side=wanted)
        self.assertEqual((out["x"], out["R"]), (near["x"], near["R"]))

    def test_a_clash_the_faults_do_not_count_counts_against_a_further_row(self):
        g = handed(*self.SPEC)
        wanted = {"1": other(solve(copy.deepcopy(g)), "1")}
        near = self.nearest(g, wanted)
        self.assertTrue(layout.check(near))
        real = layout.crowded

        def crowded(band, order, known=None):       # every fault-free drawing but the one without the key is given four
            turned = drawn_side(band, "1") == sides.SIDES[wanted["1"]]
            return [("meet at one point", "t0", ((k, 0), (k, 0)), f"made up {k}", ((k, 0), (k, 0))) for k in range(4)] \
                if turned and not layout.faults(band) else real(band, order, known)

        with mock.patch.object(layout, "crowded", crowded):
            out = solve(g, switch_side=wanted)
        self.assertEqual((out["x"], out["R"]), (near["x"], near["R"]))


class WithRowOffset(unittest.TestCase):
    """Both preferences in one drawing: what either moved is the moved part, and the rest is held."""

    SPEC = ("1B-2A 300,2C-3B 100,3C-4A 400,1A-e0 200,1C-e1 200,2B-e2 200,3A-e3 300,4B-e4 30,4C-e5 300", (1, 1, -1, -1))
    PREFS = {"switch_side": {"3": "above"}, "row_offset": {"4": 1}}

    def drawn(self, held=True):
        """(band, the ids moved): the drawing with both keys; `held` False leaves out the start that holds the rest."""
        seen, real = [], layout.hold_still

        def hold_still(x, away):
            seen.append(set(away))
            return real(x, away) if held else set()

        with mock.patch.object(layout, "hold_still", hold_still):
            return solve(handed(*self.SPEC), **self.PREFS), seen[0]

    def test_the_held_start_wins_and_the_turn_stands(self):
        self.assertEqual(layout.check(solve(handed(*self.SPEC))), [])
        outside = lambda band, away: layout.faults_outside(layout.faults(band) + band.get("crowded", []), band["strands"], away)
        band, away = self.drawn()
        self.assertEqual(outside(band, away), set())
        self.assertTrue(outside(*self.drawn(held=False)))           # without it two tracks neither key moved clash
        self.assertEqual(drawn_side(band, "3"), -1)
        one = solve(handed(*self.SPEC), row_offset={"4": 1})
        self.assertEqual(drawn_side(one, "3"), 1)                   # row_offset alone does not turn it

    def test_the_moved_part_holds_what_either_preference_moved(self):
        g = made_up("1A-e0 300,1B-2A 900,1C-e1 200,2B-e2 300,2C-3A 200,3B-e3 100,3C-e4 300")
        seen, real = [], layout.hold_still
        with mock.patch.object(layout, "hold_still", side_effect=lambda x, away: seen.append(away) or real(x, away)):
            solve(copy.deepcopy(g), switch_side={"1": other(solve(copy.deepcopy(g)), "1")}, row_offset={"3": 1})
        self.assertEqual({k for k in seen[0] if k in g["nodes"]}, {"e1", "3", "e3", "e4"})

    def test_a_turned_siding_with_no_switch_on_it_is_a_moved_track(self):
        base = solve(siding())
        want = other(base, "1")
        _, _, moved = sides.apply(base["R"], base["nodes"], base["strands"], {"1": ("1", want), "2": ("2", want)}, [])
        self.assertEqual(moved, {"t2"})
        clash = [("cross", "t1", ((0, 0), (1, 0)), "t2", ((0, 0), (1, 1)))]
        self.assertEqual(layout.faults_outside(clash, base["strands"], moved), set())
        self.assertEqual(len(layout.faults_outside(clash, base["strands"], set())), 1)


class Stops(unittest.TestCase):
    def stops(self, g, value, message):
        with self.assertRaisesRegex(sides.SwitchSideError, message):
            built(g, {"switch_side": value})

    def test_a_misshapen_value_stops_before_any_layout(self):
        with mock.patch.object(layout, "layout", side_effect=AssertionError("laid out")):
            for bad in ([["20", "above"]], "20", 1, True):
                self.stops(branches(), bad, "switch_side must be an object of switch label to side")
            for bad in ("up", "Above", "", 1, True, None, ["above"], {"side": "above"}):
                self.stops(branches(), {"20": bad}, 'switch_side for switch 20: the side must be "above" or "below"')
            self.stops(branches(), {" ": "above"}, "switch label must be a non-empty string")
            self.stops(branches(), {"99": "above"}, "fx: switch_side names switch 99, which this input does not have")
            self.stops(branches(), {"e1": "above"}, "names switch e1, which this input does not have")
            self.stops(branches({"20": "20*"}), {"20": "above", "20*": "above"}, "which are the same switch")

    def test_a_number_two_switches_share(self):
        self.stops(branches({"31": "30"}), {"30": "above"}, "switch 30: 2 switches of this band have that number")

    def test_one_end_of_a_siding_names_the_other(self):
        want = other(solve(siding()), "1")
        self.stops(siding(), {"1": want}, 'switch 1: what hangs off its diverging leg joins back to its through track at '
                                          f'switch 2, .* naming it as well may let the part move, as {{"1": "{want}", "2": "{want}"}}')

    def test_the_two_ends_of_a_siding_asked_for_different_sides(self):
        self.stops(siding(), {"1": "above", "2": "below"}, "switch .: it cannot be drawn .* together with the other switches")

    def test_both_halves_of_one_diagonal(self):
        base = solve(crossover())
        self.stops(crossover(), {n: other(base, n) for n in "12"}, "are one diagonal, which turns both: name only the one")

    def test_a_part_that_joins_back_by_no_diverging_leg(self):
        g = "1B-2C 300,1C-2B 50,1A-e0 200,2A-e1 30"
        self.stops(made_up(g), {"1": other(solve(made_up(g)), "1")}, "joins back to its through track, so the part cannot move as one")

    def test_two_named_switches_on_one_part_that_loops_back(self):
        for hands in ((-1, -1, -1), (-1, -1, 1)):
            self.stops(handed("1A-2C 50,1B-3A 200,1C-3C 50,2A-e0 30,2B-e1 100,3B-e2 100", hands),
                       {"2": "below", "3": "above"}, "switch 3: what hangs off its diverging leg joins back to its through track")

    def test_a_switch_with_no_sloped_leg_or_no_level_one(self):
        self.stops(made_up("1B-2C 30,1C-2B 30,1A-e0 300,2A-e1 400"), {"1": "above"},
                   "switch 1: it is not drawn with one leg level and one sloped")

    def test_columns_that_cannot_be_placed_after_the_turn(self):
        real_apply, real_place = sides.apply, layout.place

        def marked(R, *args):
            R, *rest = real_apply(R, *args)
            return dict(R, turned=True), *rest

        def place(nodes, strands, R, *args, **kw):
            if R.get("turned"):
                raise layout.Unsettled("columns: constraints do not settle")
            return real_place(nodes, strands, R, *args, **kw)

        want = other(solve(branches()), "31")
        with mock.patch.object(sides, "apply", marked), mock.patch.object(layout, "place", place):
            self.stops(branches(), {"31": want}, "switch_side for switch 31: with the part moved the columns cannot be placed")


if __name__ == "__main__":
    unittest.main()
