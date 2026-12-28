"""The `mirror` preference: everything beyond a named switch leg drawn west for east, with the rows of the rest of the
band left alone. Small made-up tracks only."""
import copy
import unittest
from unittest import mock

import helpers  # noqa: F401  (puts the plugin on the path)
from schematic import cats, core, layout, le, mirror, offsets, report, sheet, sides
from schematic.core import SchematicError
from test_row_offset import branches, built, graph, made_up, solve, text_at, where
from test_switch_side import LADDER, crossover, drawn_side, handed, node, other, siding

# a main 1 - 2 - 3 - 4 with a stub off each switch
MAIN = "1A-e0 300,1B-2A 300,1C-e1 100,2B-3A 300,2C-e2 100,3B-4A 300,3C-e3 100,4B-e4 300,4C-e5 100"


def facing(band):
    """{switch label: 1 or -1}: which way each switch faces."""
    return {d["label"]: d["sig"] for d in band["nodes"].values() if d["kind"] in core.JUNCTION}


def turnbacks(band):
    return {n for n, d in band["nodes"].items() if d["kind"].startswith("turn")}


def rows_of(band, names):
    """The rows of these switches and ends, counted from the first one's."""
    at = where(band)
    return [at[n][1] - at[names[0]][1] for n in names]


class Mirrored(unittest.TestCase):
    def check_drawn(self, base, out, turned):
        """Only the switches `turned` face the other way; every switch keeps its level leg and the side of its sloped one;
        every track runs left to right, at 45 degrees where it slopes; no faults."""
        a, b = facing(base), facing(out)
        self.assertEqual({n for n in a if a[n] != b[n]}, set(turned))
        for n, d in out["nodes"].items():
            if d["kind"] != "switch":
                continue
            was, now = (sides.sloped_leg(t["R"], t["nodes"], t["strands"], n) for t in (base, out))
            self.assertEqual((now[0], now[2]), (was[0], was[2]), d["label"])
            self.assertEqual(core.legs(out["nodes"], n).index(now[1]), 0 if now[2] < 0 else 1, d["label"])
        for k, pts in layout.paths(out).items():
            if k in out["strands"]:
                for (x1, r1), (x2, r2) in zip(pts, pts[1:]):
                    self.assertGreaterEqual(x2, x1, k)
                    self.assertIn(abs(r2 - r1), (0, x2 - x1), k)
        self.assertEqual(layout.check(out), [])

    def test_the_part_is_the_mirror_image_and_the_rest_stays(self):
        base, out = solve(branches()), solve(branches(), mirror={"10": "C"})
        self.check_drawn(base, out, ["20"])
        self.assertEqual(turnbacks(out) - turnbacks(base), {"turn:t2"})
        part, rest = ["20", "e1", "e2"], ["10", "w", "30", "31", "e3", "e4", "e5"]
        self.assertEqual(rows_of(out, part), rows_of(base, part))
        self.assertEqual(rows_of(out, rest), rows_of(base, rest))
        a, b = where(base), where(out)
        self.assertEqual([b[n][0] - b["10"][0] for n in rest], [a[n][0] - a["10"][0] for n in rest])
        self.assertEqual([b[n][0] - b["20"][0] for n in part], [a["20"][0] - a[n][0] for n in part])

    def test_each_leg_can_be_named(self):
        base = solve(made_up(MAIN))
        self.check_drawn(base, solve(made_up(MAIN), mirror={"2": "B"}), ["3", "4"])
        self.check_drawn(base, solve(made_up(MAIN), mirror={"3": "A"}), ["1", "2"])
        base = solve(made_up(LADDER))
        self.check_drawn(base, solve(made_up(LADDER), mirror={"1": "C"}), ["2"])

    def test_a_part_ends_at_a_second_switch(self):
        base = solve(made_up(MAIN))
        out = solve(made_up(MAIN), mirror={"1": {"leg": "B", "to": "4"}})
        self.check_drawn(base, out, ["2", "3"])
        self.assertEqual(turnbacks(out), {"turn:t1", "turn:t5"})
        beyond = ["4", "e4", "e5"]              # only the part joins it on: it moves as one
        self.assertEqual(rows_of(out, beyond), rows_of(base, beyond))

    def test_a_part_that_joins_back_ends_at_the_switch_it_joins(self):
        g = graph([("w", "E", "1", "A", 300, True), ("1", "B", "2", "B", 900, True), ("1", "C", "3", "A", 200, False),
                   ("3", "B", "2", "C", 500, False), ("3", "C", "x", "E", 100, False), ("2", "A", "e", "E", 300, True)],
                  ["1", "2", "3"], ["w", "e", "x"])
        g["nodes"]["2"]["hand"] = -1
        base, out = solve(copy.deepcopy(g)), solve(g, mirror={"1": {"leg": "C", "to": "2"}})
        self.assertEqual([facing(out)[n] * facing(base)[n] for n in "123"], [1, 1, -1])
        self.assertEqual(turnbacks(out), {"turn:t2", "turn:t3"})
        self.assertEqual(rows_of(out, ["1", "2", "w", "e"]), rows_of(base, ["1", "2", "w", "e"]))

    def test_a_turnback_becomes_a_straight_track(self):
        g = made_up(LADDER)                     # the spur drawn folded back, by naming its track in turnbacks
        g["edges"][2]["names"] = ["Lead"]
        prefs = {"turnbacks": ["Lead"]}
        base = solve(copy.deepcopy(g), **prefs)
        self.assertEqual(turnbacks(base), {"turn:t2"})
        with self.assertRaisesRegex(mirror.MirrorError, "switch 1: the track between switch 1 and 2 is named in turnbacks"):
            solve(copy.deepcopy(g), mirror={"1": "C"}, **prefs)
        with mock.patch.object(layout, "wanted_turnbacks", side_effect=[{"t2"}, set()]):   # as if the search chose it
            out = solve(g, mirror={"1": "C"})
        self.check_drawn(base, out, ["2"])
        self.assertEqual(turnbacks(out), set())

    def test_a_turnback_inside_the_part_turns_round(self):
        g = made_up("1A-e0 300,1B-e1 300,1C-2A 300,2B-2C 400")
        base, out = solve(copy.deepcopy(g)), solve(g, mirror={"1": "C"})
        self.assertEqual([base["nodes"]["turn:t3"]["kind"], out["nodes"]["turn:t3"]["kind"]].count("turnR"), 1)
        self.assertEqual(facing(out)["2"], -facing(base)["2"])
        self.assertEqual(layout.check(out), [])

    def test_a_part_inside_another_faces_as_it_did(self):
        base = solve(made_up(MAIN))
        out = solve(made_up(MAIN), mirror={"1": "B", "3": "B"})
        self.check_drawn(base, out, ["2", "3"])
        self.assertEqual(turnbacks(out), {"turn:t1", "turn:t5"})

    def test_a_double_crossover_turns_with_its_part(self):
        sw = helpers.build().bands
        title, base, opts = next(b for b in sw if "6" in facing(b[1]))
        g = [s for t, s in sheet.level_bands(sheet.prepare(helpers.graph(), copy.deepcopy(opts), []), opts, "x") if t == title][0]
        out = layout.layout(g, dict(opts, mirror={"1": "B"}), [])
        self.assertEqual(facing(out)["6"], -facing(base)["6"])
        dx = node(out, "6")
        rows = lambda b: [b["R"]["srow"][k] - b["R"]["srow"][core.dx_tracks(b["nodes"], dx)[0][0]]
                          for pair in core.dx_tracks(b["nodes"], dx) for k in pair]
        self.assertEqual(rows(out), rows(base))
        self.assertEqual(layout.check(out), [])

    def test_absent_and_empty_draw_the_same(self):
        self.assertEqual(built(branches(), {}).svg(), built(branches(), {"mirror": {}}).svg())

    def test_a_star_and_a_plan_part_number_are_understood(self):
        g = branches({"10": "10*"})
        plain = where(solve(copy.deepcopy(g), mirror={"10*": "C"}))
        self.assertEqual(where(solve(copy.deepcopy(g), mirror={"10": "C"})), plain)
        g["nodes"]["10"]["alias"] = "TO7"
        self.assertEqual(where(solve(g, mirror={"TO7": "C"})), plain)


class WithTheOthers(unittest.TestCase):
    """`mirror` first, then `switch_side`, then `row_offset`, each on the drawing the one before it left."""

    def test_switch_side_turns_a_switch_of_the_mirrored_part(self):
        for n in ("10", "20"):
            one = solve(branches(), mirror={"10": "C"})
            want = other(one, n)
            out = solve(branches(), mirror={"10": "C"}, switch_side={n: want})
            self.assertEqual(drawn_side(out, n), sides.SIDES[want])
            self.assertEqual(facing(out), facing(one))
            self.assertEqual(turnbacks(out), turnbacks(one))

    def test_row_offset_moves_on_from_the_mirrored_rows(self):
        slope = "1A-e0 300,1B-e1 900,1C-2A 200,2B-e2 100,2C-3A 200,3B-e3 100,3C-e4 100"
        one = solve(made_up(slope), mirror={"1": "C"})
        out = solve(made_up(slope), mirror={"1": "C"}, row_offset={"3": 2})
        gap = lambda b: abs(where(b)["3"][1] - where(b)["2"][1])
        self.assertEqual(gap(out), gap(one) + 2)
        self.assertEqual(facing(out), facing(one))

    def test_row_offset_cannot_move_a_switch_reached_by_the_turnback(self):
        solve(branches(), row_offset={"20": 1})             # without the mirror a slope runs into it
        with self.assertRaisesRegex(offsets.RowOffsetError, "switch 20: no sloped track runs into it"):
            solve(branches(), mirror={"10": "C"}, row_offset={"20": 1})

    def test_all_three_are_reported_on_as_drawn(self):
        want = other(solve(made_up(MAIN), mirror={"1": "B"}), "3")
        prefs = {"mirror": {"1": "B"}, "switch_side": {"3": want}}
        s = built(made_up(MAIN), prefs)
        self.assertEqual([f["faults"] for f in report.run(s).values()], [layout.check(s.bands[0][1])])

    def test_a_clash_the_mirror_left_is_kept_and_not_doubled(self):
        real, seen = layout.crowded, []

        def crowded(band, order, known=None):
            out = real(band, order, known) + ([("meet at one point", "t0", ((0, 0), (0, 0)), "t1", ((0, 0), (0, 0)))]
                                       if "turn:t2" in band["nodes"] else [])
            seen.append(out)
            return out

        with mock.patch.object(layout, "crowded", crowded):
            for more in ({}, {"switch_side": {"31": other(solve(branches()), "31")}}):
                out = solve(branches(), mirror={"10": "C"}, **more)
                self.assertEqual([layout.pair_of(f) for f in out["crowded"]], [("meet at one point", "t0", "t1")])


class HowFarItLooks(unittest.TestCase):
    """The search for rows and columns: when it stops, and what it says when it could not try everything."""

    def drawn(self, g, prefs, **patches):
        """(where everything is, how many placements it took, the log)."""
        log, real, calls = [], layout.placements, []
        with mock.patch.multiple(layout, placements=lambda *a, **k: calls.append(1) or real(*a, **k), **patches):
            out = layout.layout(g, dict(sheet.DEFAULTS, **prefs), log)
        return where(out), len(calls), log

    def test_a_declared_west_end_in_the_part_does_not_make_it_try_everything(self):
        g = made_up(MAIN)
        g["edges"][0]["names"] = ["West"]
        prefs = {"mirror": {"4": "A"}, "left_end": "West"}
        out, few, log = self.drawn(copy.deepcopy(g), prefs)
        same, many, _ = self.drawn(g, prefs, ends_put_out=lambda *a: 0)
        self.assertEqual(out, same)                         # the drawing the whole search ends with
        self.assertLess(few * 2, many)
        self.assertIn("goes past an end that a preference places", " ".join(log))
        self.assertNotIn("arrangements of rows", " ".join(log))

    def test_the_limit_is_said_only_when_it_left_a_fault(self):
        g = handed("1A-e0 300,1B-2A 300,2B-3B 300,2C-e1 100,1C-3C 900,3A-e2 300", (1, 1, -1))
        prefs = {"mirror": {"1": {"leg": "B", "to": "3"}}}
        self.assertNotIn("arrangements of rows", " ".join(self.drawn(copy.deepcopy(g), prefs)[2]))      # all were tried
        with mock.patch.object(mirror, "MOST_TRIED", 2):
            log = " ".join(self.drawn(g, prefs)[2])
            self.assertRegex(log, "mirror: the part beyond switch 1 was tried on the nearest 2 of [0-9]+ arrangements of rows")
            clean = self.drawn(branches(), {"mirror": {"10": "C"}})[2]
        self.assertNotIn("arrangements of rows", " ".join(clean))


class SeenByTheRest(unittest.TestCase):
    def test_numbers_and_names_follow(self):
        g = branches()
        g["edges"][4]["names"] = ["Far Spur"]
        before, after = built(copy.deepcopy(g), {}), built(g, {"mirror": {"10": "C"}})
        gap = lambda s: text_at(s.svg(), "FAR SPUR")[0] - text_at(s.svg(), "20")[0]
        self.assertGreater(gap(before), 0)
        self.assertLess(gap(after), 0)
        self.assertEqual([f["faults"] for f in report.run(after).values()], [[]])
        self.assertEqual([len(b.get("unplaced", ())) for _, b, _ in after.bands], [0])

    def test_both_panels_draw_a_mirrored_sheet(self):
        s = built(made_up(MAIN), {"mirror": {"2": "B"}})
        le.panel(s.bands)
        cats.panel(s.bands)

    def test_a_part_that_causes_a_fault_is_reported_not_refused(self):
        # both switches the part runs between stand on one row, each with that track level: the two folds meet on it
        g = handed("1A-e0 300,1B-2A 300,2B-3B 300,2C-e1 100,1C-3C 900,3A-e2 300", (1, 1, -1))
        base = solve(copy.deepcopy(g))
        self.assertEqual(layout.check(base), [])
        s = built(g, {"mirror": {"1": {"leg": "B", "to": "3"}}})
        self.assertEqual(facing(s.bands[0][1])["2"], -facing(base)["2"])
        self.assertTrue(report.run(s)[s.bands[0][0]]["faults"])
        self.assertIn("drawing faults", " ".join(s.log))
        self.assertIn("<svg", s.svg())

    def test_an_end_on_the_other_side_is_said(self):
        g, log = made_up(MAIN), []
        g["nodes"]["e4"]["side"] = "east"
        base = solve(copy.deepcopy(g))
        self.assertEqual(layout.end_violations(base["nodes"], base["x"], g, {}), 0)
        out = layout.layout(g, dict(sheet.DEFAULTS, mirror={"1": "B"}), log)
        self.assertEqual(facing(out)["4"], -facing(base)["4"])
        self.assertTrue(any("mirror: what lies beyond switch 1 goes past an end" in w for w in log), log)

    def test_a_number_in_two_bands_is_said_in_the_log(self):
        log = built(self.pieces(), {"mirror": {"1": "C"}}).log
        self.assertIn("fx: mirror 1 names a switch of that number in each of Fx level and Fx level, piece 2", log)

    def pieces(self):
        """LADDER twice, the second piece's ids apart but its numbers the same."""
        g, h = made_up(LADDER), made_up(LADDER)
        g["nodes"].update({"b" + n: d for n, d in h["nodes"].items()})
        g["edges"] += [dict(e, id="b" + e["id"], u="b" + e["u"], v="b" + e["v"]) for e in h["edges"]]
        return g

    def test_a_smaller_piece_that_cannot_be_drawn_names_the_preference_it_takes_with_it(self):
        real = layout.layout

        def fail_the_second(g, opts, w):
            if "b1" in g["nodes"]:
                raise SchematicError("no drawing found")
            return real(g, opts, w)

        g = self.pieces()
        g["nodes"]["1"]["label"] = "9"
        with mock.patch.object(layout, "layout", fail_the_second):
            log = built(g, {"mirror": {"1": "C"}}).log
        self.assertIn("Fx level, piece 2: not drawn, no drawing found; its mirror for switch 1 is not applied", log)


class Stops(unittest.TestCase):
    def stops(self, g, value, message, **prefs):
        with self.assertRaisesRegex(mirror.MirrorError, message):
            built(g, dict(prefs, mirror=value))

    def test_a_misshapen_value_stops_before_any_layout(self):
        with mock.patch.object(layout, "layout", side_effect=AssertionError("laid out")):
            for bad in ([["10", "C"]], "10", 1, True):
                self.stops(branches(), bad, "mirror must be an object of switch label to leg")
            for bad in ("D", "c", "", "BC", 1, True, None, ["C"]):
                self.stops(branches(), {"10": bad}, "mirror for switch 10: the leg must be")
            for bad in ({"leg": "C"}, {"to": "30"}, {}, {"leg": "C", "to": "30", "x": 1}):
                self.stops(branches(), {"10": bad}, "mirror for switch 10: an object value holds")
            for bad in ("", " ", 30, None):
                self.stops(branches(), {"10": {"leg": "C", "to": bad}}, 'switch 10: "to" must be a switch label')
            self.stops(branches(), {" ": "C"}, "switch label must be a non-empty string")
            self.stops(branches(), {"99": "C"}, "fx: mirror names switch 99, which this input does not have")
            self.stops(branches(), {"10": {"leg": "C", "to": "99"}}, "switch 10 names switch 99 in \"to\"")
            self.stops(branches({"20": "20*"}), {"20": "A", "20*": "A"}, "which are the same switch")

    def test_a_number_two_switches_share(self):
        self.stops(branches({"31": "30"}), {"30": "A"}, "switch 30: 2 switches of this band have the number 30")
        self.stops(branches({"31": "30"}), {"10": {"leg": "B", "to": "30"}}, 'switch 10: its "to", 2 switches of this band')

    def test_a_leg_with_no_switch_beyond_it(self):
        self.stops(branches(), {"10": "A"}, "switch 10: its leg A ends on this band .* with no switch beyond it")

    def test_an_end_that_does_not_end_the_part(self):
        self.stops(branches(), {"10": {"leg": "C", "to": "10"}}, 'switch 10: "to" names the same switch')
        self.stops(branches(), {"10": {"leg": "C", "to": "30"}}, 'switch 10: switch 30, its "to", is not joined to its leg C')
        self.stops(branches(), {"10": {"leg": "C", "to": "20"}}, "switch 10: no switch lies between its leg C and switch 20")
        g = self.two_bands()
        self.stops(g, {"1": {"leg": "C", "to": "8"}}, 'switch 1: switch 8, its "to", is not on the same band')

    def two_bands(self):
        g = SeenByTheRest.pieces(self)
        g["nodes"]["b1"]["label"], g["nodes"]["b2"]["label"] = "7", "8"
        return g

    def test_a_part_that_joins_back_names_a_switch_to_end_at(self):
        g = "1A-e0 300,1B-2B 900,1C-3A 200,3B-2C 500,3C-e1 100,2A-e2 300"
        self.stops(made_up(g), {"1": "C"}, 'switch 1: what lies beyond its leg C joins back to it; ending the part at a '
                                           'switch on the way may let it be mirrored, as {"1": {"leg": "C", "to": "2"}}')
        self.stops(siding(), {"1": "C"}, "switch 1: what lies beyond its leg C joins back to it, so there is no part")
        self.stops(made_up("1A-e0 300,1B-1C 400"), {"1": "B"}, "switch 1: what lies beyond its leg B joins back to it")

    def test_both_ends_of_one_track(self):
        self.stops(made_up(MAIN), {"2": "B", "3": "A"}, "both ends of one track, switch 2 and switch 3")

    def test_a_track_that_cannot_turn_back(self):
        g = crossover()
        for n, lab in (("1", "7A"), ("2", "7B")):
            g["nodes"][n]["label"] = lab
        self.stops(g, {"7A": "C"}, "switch 7A: the track between switch 7A and 7B is a crossover's diagonal")
        self.stops(made_up(LADDER), {"1": "C"}, "switch 1: the track between switch 1 and 2 is named in shorten",
                   shorten=[["1", "2"]])
        g = made_up(LADDER)
        names = {"1": "TO_3W5-1", "2": "TO_3W5-2"}
        g["nodes"] = {names.get(n, n): d for n, d in g["nodes"].items()}
        g["edges"] = [dict(e, u=names.get(e["u"], e["u"]), v=names.get(e["v"], e["v"])) for e in g["edges"]]
        self.stops(g, {"1": "C"}, "switch 1: the track between switch 1 and 2 is inside one three-way switch")

    def test_columns_that_cannot_be_placed(self):
        real = layout.place

        def place(nodes, *args, **kw):
            if "turn:t2" in nodes:
                raise layout.Unsettled("columns: constraints do not settle")
            return real(nodes, *args, **kw)

        with mock.patch.object(layout, "place", place):
            self.stops(branches(), {"10": "C"}, "mirror for switch 10: the mirrored part cannot be placed: columns")


if __name__ == "__main__":
    unittest.main()
