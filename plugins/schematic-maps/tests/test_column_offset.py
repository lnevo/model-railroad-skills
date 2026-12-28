"""The `column_offset` preference: a named switch, and what hangs off it, slid along its run, with the rows and the order
of everything left alone. Small made-up tracks only, and the example's sheet."""
import copy
import json
import random
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers
from schematic import along, layout, report, sheet, sides
from schematic.core import SchematicError
from test_mirror import MAIN
from test_row_offset import CELL, branches, built, graph, made_up, solve, text_at, two_pieces, where
from test_switch_side import crossover, siding

RUNAROUND = "1A-e0 300,1B-2B 1500,1C-3A 200,3B-2C 1200,3C-e1 100,2A-e2 300"     # switch 3, with a spur, on the siding


def runaround():
    g = made_up(RUNAROUND)
    g["nodes"]["2"]["hand"] = -1
    return g


def moved(base, out):
    """{switch or end: columns moved}, of those that moved."""
    a, b = where(base), where(out)
    return {n: b[n][0] - a[n][0] for n in a if a[n][0] != b[n][0]}


def logged(g, **prefs):
    """(band, the log lines about column_offset)."""
    log = []
    band = layout.layout(g, dict(sheet.DEFAULTS, **prefs), log)
    return band, [w for w in log if w.startswith("column_offset")]


class Slid(unittest.TestCase):
    def check_drawn(self, base, out):
        """The same rows; every track runs left to right, at 45 degrees where it slopes; no faults."""
        self.assertEqual((out["R"], out["nodes"]), (base["R"], base["nodes"]))
        for k, pts in layout.paths(out).items():
            if k in out["strands"]:
                for (x1, r1), (x2, r2) in zip(pts, pts[1:]):
                    self.assertGreaterEqual(x2, x1, k)
                    self.assertIn(abs(r2 - r1), (0, x2 - x1), k)
        self.assertEqual(layout.check(out), [])

    def test_a_switch_on_a_runaround_goes_next_to_the_one_at_its_other_end(self):
        base, (out, log) = solve(runaround()), logged(runaround(), column_offset={"3": "right"})
        self.check_drawn(base, out)
        at = where(out)
        self.assertEqual(at["2"][0] - at["3"][0], 1)            # the slope between them, and nothing more
        by = at["3"][0] - where(base)["3"][0]
        self.assertEqual(moved(base, out), {"3": by, "e1": by})     # the switch and its spur: the band is as wide as it was
        self.assertEqual(log, [f"column_offset: switch 3 is drawn {by} columns further right, where the track between "
                               "switch 3 and switch 2 cannot be drawn shorter"])

    def test_the_left_end_is_next_to_the_other_switch(self):
        g = runaround()
        far = solve(g, column_offset={"3": 4})
        base, out = solve(g), solve(g, column_offset={"3": "left"})
        self.assertLessEqual(where(out)["3"][0], where(base)["3"][0])
        self.assertGreater(where(far)["3"][0], where(out)["3"][0])
        self.check_drawn(base, out)

    def test_a_number_uses_the_spare_columns_first_and_then_pushes(self):
        base = solve(runaround())
        room = where(solve(runaround(), column_offset={"3": "right"}))["3"][0] - where(base)["3"][0]
        self.assertEqual(moved(base, solve(runaround(), column_offset={"3": room})), {"3": room, "e1": room})
        for more in (1, 5):
            out = solve(runaround(), column_offset={"3": room + more})
            self.assertEqual(moved(base, out), {"3": room + more, "e1": room + more, "2": more, "e2": more})
            self.check_drawn(base, out)

    def test_a_number_to_the_left_pushes_what_is_there(self):
        base = solve(runaround())
        out = solve(runaround(), column_offset={"3": -3})
        by = moved(base, out)
        self.assertEqual((by["3"], by["e1"]), (-3, -3))
        self.assertTrue(all(v < 0 for v in by.values()), by)
        self.assertNotIn("2", by)
        self.check_drawn(base, out)

    def test_every_switch_of_a_main_moves_by_exactly_the_number_and_makes_no_fault(self):
        base = solve(made_up(MAIN))
        for n in "1234":
            for by in (1, -1, 3, -3):
                out = solve(made_up(MAIN), column_offset={n: by})
                self.assertEqual(moved(base, out)[n], by)
                self.check_drawn(base, out)
            for way in ("left", "right"):
                self.check_drawn(base, solve(made_up(MAIN), column_offset={n: way}))

    def test_random_bands_take_every_value_with_no_new_fault(self):
        r, tried = random.Random(3), 0
        for _ in range(25):
            n = r.randint(3, 6)
            free, items = {str(k): list("ABC") for k in range(1, n + 1)}, []
            for k in range(2, n + 1):       # a tree of switches
                o = r.choice([m for m in free if int(m) < k and free[m]])
                items.append((o + free[o].pop(r.randrange(len(free[o]))), str(k) + free[str(k)].pop(r.randrange(3))))
            items += [(k + p, f"e{k}{p}") for k in free for p in free[k]]
            g = made_up(",".join(f"{a}-{b} {r.choice((30, 100, 400))}" for a, b in items))
            base = solve(copy.deepcopy(g))
            if layout.check(base):
                continue
            for label, by in ((str(r.randint(1, n)), v) for v in (2, -3, "left", "right")):
                try:
                    out = solve(copy.deepcopy(g), column_offset={label: by})
                except along.ColumnOffsetError as e:
                    self.assertRegex(str(e), rf"switch {label}: .*(no run)")
                    continue
                tried += 1
                self.assertEqual((layout.check(out), out["R"]), ([], base["R"]), (items, label, by))
                if by in (2, -3):
                    self.assertEqual(moved(base, out)[label], by)
        self.assertGreater(tried, 40)

    def test_a_crossovers_other_half_slides_along_and_the_log_says_so(self):
        base, (out, log) = solve(crossover()), logged(crossover(), column_offset={"1": 2})
        self.assertTrue(base["R"]["diag"])
        by = moved(base, out)
        self.assertEqual((by["1"], by["2"]), (2, 2))
        self.check_drawn(base, out)

    def test_two_crossovers_in_a_ring_slide_as_diagonals(self):
        g = "1A-e0 300,2B-e1 300,1C-2C 30,1B-3B 900,2A-4A 900,3C-4C 30,3A-e2 300,4B-e3 300"      # joined at both ends
        base = solve(made_up(g))
        diag = {sid for sid in base["R"]["diag"]}
        self.assertEqual(len(diag), 2)
        out, log = logged(made_up(g), column_offset={"1": 3})
        by = moved(base, out)
        self.assertEqual((by["1"], by["2"]), (3, 3))
        self.assertEqual(log, ["column_offset: switch 2 moves along with switch 1: the track between them keeps its length"])
        self.check_drawn(base, out)

    def test_the_halves_of_a_three_way_stay_together(self):
        g = made_up("1A-e0 300,1B-2A 5,1C-e1 100,2B-3A 900,2C-e2 100,3B-e3 100,3C-e4 100")
        names = {"1": "TO_3W5-1", "2": "TO_3W5-2"}
        g["nodes"] = {names.get(n, n): d for n, d in g["nodes"].items()}
        g["edges"] = [dict(e, u=names.get(e["u"], e["u"]), v=names.get(e["v"], e["v"])) for e in g["edges"]]
        base = solve(copy.deepcopy(g))
        for n in "123":                         # named, or pushed along by the switch beyond
            for by in (3, -3):
                shift = moved(base, solve(copy.deepcopy(g), column_offset={n: by}))
                self.assertEqual(shift.get("1", 0), shift.get("2", 0), (n, by))
                self.assertEqual(shift[n], by)

    def test_absent_empty_and_the_same_twice_draw_the_same(self):
        self.assertEqual(built(runaround(), {}).svg(), built(runaround(), {"column_offset": {}}).svg())
        a, b = (built(runaround(), {"column_offset": {"3": 2}}).svg() for _ in range(2))
        self.assertEqual(a, b)

    def test_without_the_key_nothing_of_it_runs(self):
        with mock.patch.object(layout, "slide_along", side_effect=AssertionError("run")):
            solve(runaround())

    def test_a_star_and_a_plan_part_number_are_understood(self):
        want = where(solve(branches(), column_offset={"20": 2}))["20"]
        g = branches({"20": "20*"})
        g["nodes"]["20"]["alias"] = "77"
        for name in ("20", "20*", "77"):
            self.assertEqual(where(solve(copy.deepcopy(g), column_offset={name: 2}))["20*"], want)

    def test_the_two_tracks_of_a_siding_are_kept_apart(self):
        spec = "1A-e0 300,1B-2C 900,1C-2B 800,2A-e1 300"        # each track slopes at one switch, at opposite ends
        for hands in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            g = made_up(spec)
            g["nodes"]["1"]["hand"], g["nodes"]["2"]["hand"] = hands
            base = solve(copy.deepcopy(g))
            self.assertEqual(layout.check(base), [])
            for value in ({"1": "right"}, {"2": "left"}, {"1": 3}, {"1": 9}, {"2": -9}):
                out = solve(copy.deepcopy(g), column_offset=value)
                self.check_drawn(base, out)
                self.assertGreater(abs(where(out)["2"][0] - where(out)["1"][0]), 1, (hands, value))
        _, log = logged(made_up(spec), column_offset={"1": "right"})
        self.assertRegex(log[0], "where the two tracks between switch 1 and switch 2 would meet$")

    def test_min_cells_on_the_run_is_kept(self):
        prefs = dict(min_cells=[["3", "2", 5]])
        out = where(solve(runaround(), column_offset={"3": "right"}, **prefs))
        self.assertEqual(out["2"][0] - out["3"][0], 6)          # five cells and the slope


class Several(unittest.TestCase):
    def test_a_switch_that_hangs_off_another_moves_by_both(self):
        g = made_up("1A-e0 300,1B-e1 900,1C-2A 200,2B-e2 100,2C-e3 300")
        base = solve(copy.deepcopy(g))
        by = moved(base, solve(copy.deepcopy(g), column_offset={"1": 2, "2": 3}))
        self.assertEqual((by["1"], by["2"], by["e3"]), (2, 5, 5))

    def test_two_sent_to_one_end_go_side_by_side(self):
        g = made_up("1A-e0 300,1B-2A 900,1C-e1 50,2B-3A 900,2C-e2 50,3B-4A 900,3C-e3 50,4B-e4 300,4C-e5 50")
        one, two = (where(solve(copy.deepcopy(g), column_offset=v)) for v in ({"3": "right"}, {"2": "right", "3": "right"}))
        self.assertEqual(two["3"], one["3"])
        alone = where(solve(copy.deepcopy(g), column_offset={"2": "right"}))
        self.assertGreaterEqual(two["2"][0], alone["2"][0])

    def test_two_numbers_that_cannot_both_be_had_name_both(self):
        with self.assertRaisesRegex(along.ColumnOffsetError, "column_offset for switch 2 and switch 3: switch 2.* and "
                                                             "switch 3.* would be \\d+ columns? too near each other"):
            solve(made_up(MAIN), column_offset={"2": 20, "3": -20})


    def test_two_halves_that_each_move_the_other_stop(self):
        for value in ({"1": 2, "2": -2}, {"1": 2, "2": 2}, {"1": "right", "2": "right"}):
            with self.assertRaisesRegex(along.ColumnOffsetError, "column_offset for switch 1 and switch 2: each moves the "
                                                                 "other with it, so name only one of them"):
                solve(crossover(), column_offset=value)


YARD = "18A-e0 300,18B-20A 300,18C-e9 100,20B-19A 400,20C-e2 200,19B-e3 {},19C-e4 {}"      # 19 last, a stub on each leg


def kept(by):
    return {"columns": by, "keep_width": True}


def yard(*cm):
    return made_up(YARD.format(*cm))


def span(band):
    return min(band["x"].values()), max(band["x"].values())


class KeepWidth(unittest.TestCase):
    """An object value with "keep_width": the columns come from the tracks on the switch's other side."""
    check_drawn = Slid.check_drawn

    def test_the_stubs_beyond_give_up_the_column_the_run_gains(self):
        base = solve(yard(250, 250))
        plain, out = (solve(yard(250, 250), column_offset={"19": v}) for v in (1, kept(1)))
        self.assertEqual(span(plain)[1], span(base)[1] + 1)
        self.assertEqual(moved(base, out), {"19": 1})           # so each stub beyond it is a column shorter
        self.check_drawn(base, out)

    def test_the_page_keeps_its_scale(self):
        scale = lambda v: re.search(r"scale\(([\d.]+)\)", built(g, {"column_offset": v}).svg())[1]
        g = made_up(YARD.replace("400", "9000").format(250, 250))
        g["edges"][3]["names"] = ["A track whose name is long enough to make this band wider than the page is at full size, " * 2]
        self.assertLess(float(scale({})), 1)
        self.assertEqual(scale({"19": kept(1)}), scale({}))
        self.assertLess(float(scale({"19": 1})), float(scale({})))

    def test_the_other_way_the_stub_at_the_edge_grows(self):
        base, out = solve(yard(250, 250)), solve(yard(250, 250), column_offset={"19": kept(-1)})
        self.assertEqual((moved(base, out)["19"], span(out)), (-1, span(base)))
        self.assertNotIn("e4", moved(base, out))
        self.check_drawn(base, out)

    def test_spare_columns_go_first_and_only_the_track_at_the_edge_is_drawn_short(self):
        base, out = solve(yard(100, 100)), solve(yard(100, 100), column_offset={"19": kept(1)})
        self.assertEqual(moved(base, out), {"19": 1, "e3": 1})      # e3 ends a column short of the edge, e4 at it
        self.check_drawn(base, out)

    def test_more_than_the_tracks_can_give_stops_and_says_the_most(self):
        with self.assertRaisesRegex(along.ColumnOffsetError, "column_offset for switch 19: it cannot go 9 columns further right "
                                    "in the width the band keeps, at most 2: the tracks between it and the edge") as e:
            solve(yard(250, 250), column_offset={"19": kept(9)})
        self.assertNotIn("\0", str(e.exception))
        self.check_drawn(solve(yard(250, 250)), solve(yard(250, 250), column_offset={"19": kept(2)}))

    def test_it_can_stop_where_the_plain_number_fits_and_says_so(self):
        g = "1A-2A 20,1C-3C 400,1B-e1B 100,2B-e2B 400,2C-e2C 400,3A-e3A 100,3B-e3B 100"
        width = lambda band: span(band)[1] - span(band)[0]
        self.assertEqual(width(solve(made_up(g), column_offset={"3": 2})), width(solve(made_up(g))))
        with self.assertRaisesRegex(along.ColumnOffsetError, "at most 1: .*the plain number, without keep_width, may still fit"):
            solve(made_up(g), column_offset={"3": kept(2)})

    def test_a_name_and_a_connector_keep_their_columns(self):
        g = yard(250, 250)
        g["edges"][-1]["names"] = ["Coal Dock Lead"]
        base = solve(copy.deepcopy(g))
        with self.assertRaisesRegex(along.ColumnOffsetError, "at most 1: "):
            solve(copy.deepcopy(g), column_offset={"19": kept(5)})
        s = built(g, {"column_offset": {"19": kept(1)}})
        self.assertEqual(span(s.bands[0][1]), span(base))
        self.assertIn("COAL DOCK LEAD", s.svg())
        self.assertFalse([w for w in s.log if "no free position" in w])
        g = yard(100, 100)
        for n in ("e3", "e4"):
            g["nodes"][n].update(sub="link", label="K", to="X")
        with self.assertRaisesRegex(along.ColumnOffsetError, "cannot go 1 column further right in the width the band keeps: "):
            solve(g, column_offset={"19": kept(1)})

    def test_a_sidings_two_tracks_do_not_meet(self):
        spec = "1A-e0 300,1B-2C 900,1C-2B 800,2A-e1 300"
        for hands in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            g = made_up(spec)
            g["nodes"]["1"]["hand"], g["nodes"]["2"]["hand"] = hands
            base, n = solve(copy.deepcopy(g)), 0
            for label, by in ((k, i * way) for k in "12" for way in (1, -1) for i in range(1, 9)):
                try:
                    out = solve(copy.deepcopy(g), column_offset={label: kept(by)})
                except along.ColumnOffsetError:
                    continue
                n += 1
                self.check_drawn(base, out)
                self.assertEqual((moved(base, out)[label], span(out)), (by, span(base)))
                self.assertGreater(where(out)["2"][0] - where(out)["1"][0], 1)
            self.assertGreater(n, 3)

    def test_random_bands_keep_their_width_and_get_no_new_fault(self):
        r, tried = random.Random(5), 0
        for _ in range(25):
            n = r.randint(3, 6)
            free, items = {str(k): list("ABC") for k in range(1, n + 1)}, []
            for k in range(2, n + 1):
                o = r.choice([m for m in free if int(m) < k and free[m]])
                items.append((o + free[o].pop(r.randrange(len(free[o]))), str(k) + free[str(k)].pop(r.randrange(3))))
            left = [k for k in free if free[k]]
            if len(left) > 1:                   # and one more track between two of them: a siding or a turnback
                a, b = r.sample(left, 2)
                items.append((a + free[a].pop(), b + free[b].pop()))
            items += [(k + p, f"e{k}{p}") for k in free for p in free[k]]
            g = made_up(",".join(f"{a}-{b} {r.choice((30, 100, 400))}" for a, b in items))
            base = solve(copy.deepcopy(g))
            if layout.check(base):
                continue
            for label, by in ((str(r.randint(1, n)), v) for v in (1, -1, 2, -3)):
                try:
                    out = solve(copy.deepcopy(g), column_offset={label: kept(by)})
                except along.ColumnOffsetError as e:
                    self.assertIn(f"column_offset for switch {label}: ", str(e))
                    continue
                tried += 1
                self.assertEqual((layout.check(out), out["R"], span(out)), ([], base["R"], span(base)), (items, label, by))
                self.assertEqual(moved(base, out)[label], by)
        self.assertGreater(tried, 30)

    def test_false_is_the_plain_number(self):
        a, b = (solve(yard(250, 250), column_offset={"19": v}) for v in (1, {"columns": 1, "keep_width": False}))
        self.assertEqual(a["x"], b["x"])

    def test_beside_a_plain_number_the_width_is_the_one_that_leaves(self):
        base, plain = solve(yard(250, 250)), solve(yard(250, 250), column_offset={"20": 4})
        out = solve(yard(250, 250), column_offset={"20": 4, "19": kept(3)})
        by = moved(base, out)
        self.assertEqual((by["20"], by["19"], span(out)), (4, 3, span(plain)))
        self.assertGreater(span(plain)[1], span(base)[1])
        self.check_drawn(base, out)

    def test_beside_a_switch_sent_to_an_end_no_edge_moves(self):
        base = solve(yard(500, 300))            # 19's level stub at the edge, the sloped one a column short of it
        for way in ("left", "right"):
            out, log = logged(yard(500, 300), column_offset={"18": kept(1), "19": way})
            self.assertEqual((span(out), moved(base, out)["18"]), (span(base), 1))
            self.check_drawn(base, out)
        self.assertRegex(log[-1], "switch 19 is .* right.*: the band|further right, where the band would not keep its width")

    def test_with_the_sibling_keys(self):
        n = 0
        for prefs in ({"row_offset": {"20": 1}}, {"switch_side": {"31": "above"}}, {"mirror": {"10": "C"}},
                      {"mirror": {"30": "B"}, "switch_side": {"31": "below"}, "row_offset": {"20": 1}}):
            base = solve(branches(), **prefs)
            for by in (1, -1):
                out = solve(branches(), column_offset={"20": kept(by)}, **prefs)
                self.assertEqual((moved(base, out)["20"], span(out), out["R"]), (by, span(base), base["R"]), prefs)
                self.assertEqual(layout.check(out), layout.check(base), prefs)

    def test_numbers_that_do_not_fit_together_name_the_switches(self):
        g = "1A-e0 300,1B-e1 900,1C-2A 200,2B-e2 100,2C-e3 300"
        with self.assertRaisesRegex(along.ColumnOffsetError, "switch 1: .* keeps with the other numbers as they are, nor any less: "):
            solve(made_up(g), column_offset={"1": kept(9), "2": kept(9)})
        with self.assertRaisesRegex(along.ColumnOffsetError, "column_offset for switch 1 and switch 2: the band cannot keep its "
                                                             "width when switch 2 moves by all of these"):
            solve(made_up(g), column_offset={"1": kept(2), "2": kept(9)})


class WithTheOthers(unittest.TestCase):
    def test_it_is_counted_on_the_drawing_the_others_left(self):
        for prefs in ({"row_offset": {"20": 1}}, {"switch_side": {"31": "above"}}, {"switch_side": {"31": "below"}},
                      {"mirror": {"10": "C"}, "switch_side": {"31": "above"}}, {"mirror": {"30": "B"}, "switch_side": {"31": "below"}, "row_offset": {"20": 1}}):
            base = solve(branches(), **prefs)
            for by in (2, -2):
                out = solve(branches(), column_offset={"20": by}, **prefs)
                self.assertEqual(moved(base, out)["20"], by, prefs)
                self.assertEqual((out["R"], layout.check(out)), (base["R"], layout.check(base)), prefs)

    def test_the_order_of_the_keys_in_the_file_does_not_matter(self):
        a = {"column_offset": {"20": 2}, "row_offset": {"20": 1}}
        self.assertEqual(built(branches(), a).svg(), built(branches(), dict(reversed(a.items()))).svg())


class SeenByTheRest(unittest.TestCase):
    def test_a_number_and_a_station_bar_follow(self):
        prefs = {"stations": {"Yard": ["3"]}}
        before, after = (built(runaround(), p).svg() for p in (prefs, dict(prefs, column_offset={"3": "right"})))
        by = moved(solve(runaround()), solve(runaround(), column_offset={"3": "right"}))["3"]
        self.assertAlmostEqual(text_at(after, "3")[0] - text_at(before, "3")[0], by * CELL, delta=CELL / 2)
        self.assertGreater(text_at(after, "YARD")[0], text_at(before, "YARD")[0])

    def test_a_fault_that_is_there_already_is_still_reported(self):
        from test_row_offset import ring
        prefs = {"row_offset": {"3": 1}}
        s = built(ring(), dict(prefs, column_offset={"4": 2}))
        self.assertTrue(report.run(s)[s.bands[0][0]]["faults"])
        self.assertIn("<svg", s.svg())

    def test_a_switch_that_cannot_go_further_is_said(self):
        out, log = logged(made_up(MAIN), column_offset={"1": "left"})
        self.assertEqual(len(log), 1)
        self.assertRegex(log[0], "switch 1 is (as far left as it goes without the preference: |drawn .* further left, where )")

    def test_the_west_end_is_pushed_along_and_stays_the_leftmost(self):
        g = graph([("w", "E", "1", "A", 300, True), ("1", "B", "2", "B", 900, True), ("2", "A", "e", "E", 300, True),
                   ("1", "C", "x", "E", 50, False), ("2", "C", "y", "E", 50, False)], ["1", "2"], ["w", "e", "x", "y"])
        g["edges"][0]["names"] = ["West"]
        base, (out, log) = solve(copy.deepcopy(g), left_end="West"), logged(g, left_end="West", column_offset={"2": -20})
        by = moved(base, out)
        self.assertEqual((by["2"], log), (-20, []))
        self.assertLess(by["w"], 0)
        self.assertNotIn("e", by)
        self.assertEqual(min(where(out), key=lambda n: where(out)[n][0]), "w")

    def test_the_log_says_when_an_end_count_grows(self):
        with mock.patch.object(layout, "end_violations", side_effect=lambda nodes, pos, g, opts: pos["1"]):
            band = solve(made_up(MAIN))
            band["x"] = dict(band["x"], **{"1": 0})
            log = []
            slid = along.resolve(band["nodes"], {"column_offset": {"1": 1}})
            layout.slide_along(band, made_up(MAIN), dict(sheet.DEFAULTS), log, slid, sorted(band["strands"]), {}, set())
        self.assertTrue(any("column_offset: the moved part goes past an end" in w for w in log), log)

    def test_a_number_in_two_bands_is_said_in_the_log(self):
        log = built(two_pieces(), {"column_offset": {"20": 1}}).log
        self.assertIn("fx: column_offset 20 moves a switch of that number in each of Fx level and Fx level, piece 2", log)

    def test_a_smaller_piece_that_cannot_be_drawn_names_the_preference_it_takes_with_it(self):
        real = layout.layout

        def fail_the_second(g, opts, w):
            if "b10" in g["nodes"]:
                raise SchematicError("no drawing found")
            return real(g, opts, w)

        g = two_pieces()
        g["nodes"]["20"]["label"] = "19"
        with mock.patch.object(layout, "layout", fail_the_second):
            log = built(g, {"column_offset": {"20": 1}}).log
        self.assertIn("Fx level, piece 2: not drawn, no drawing found; its column_offset for switch 20 is not applied", log)

    def test_a_room_round_that_cannot_take_the_numbers_keeps_the_drawing_before_it(self):
        real, rounds = sheet.build_input, []

        def once(*a, **kw):
            rounds.append(1)
            if len(rounds) > 1:
                raise along.ColumnOffsetError("column_offset for switch 3 and switch 2: too near")
            out = real(*a, **kw)
            return out

        def unplaced(bands, o):
            for _, band, _ in bands:
                band["unplaced"], band["short"] = ["x"], [next(iter(band["strands"]))]
            return "<svg></svg>"

        with mock.patch.object(sheet, "build_input", once), mock.patch.object(sheet.draw, "page_svg", unplaced):
            s = built(runaround(), {"column_offset": {"3": 1}})
        self.assertEqual(len(rounds), 2)
        self.assertIn("R12 round 1 not kept, the earlier drawing stands: column_offset for switch 3 and switch 2: too near", s.log)
        self.assertIn("R12: 1 labels still have no free position", s.log)

    def test_every_switch_of_the_example_draws_with_no_fault(self):
        labels = [d["label"] for _, b, _ in helpers.build().bands for d in b["nodes"].values() if d["kind"] == "switch"]
        src = helpers.data_with_signals()
        with tempfile.TemporaryDirectory() as d:
            for p in src.iterdir():
                shutil.copy(p, d)
            f = Path(d) / "example.preferences.json"
            prefs = json.loads(f.read_text())
            for label in labels:
                for by in (2, "right"):
                    f.write_text(json.dumps(dict(prefs, column_offset={label: by})))
                    s = sheet.build([(helpers.graph(), "example")], d)
                    self.assertEqual({t: v for t, v in s.faults().items() if v}, {}, (label, by))


class Stops(unittest.TestCase):
    def stops(self, g, value, message, **prefs):
        with self.assertRaisesRegex(along.ColumnOffsetError, message):
            built(g, dict(prefs, column_offset=value))

    def test_a_misshapen_value_stops_before_any_layout(self):
        with mock.patch.object(layout, "layout", side_effect=AssertionError("laid out")):
            for bad in ([["20", 1]], "20", 1, True):
                self.stops(branches(), bad, "column_offset must be an object of switch label to columns")
            for bad in (1.5, "1", "end", "Right", "", True, None, [1]):
                self.stops(branches(), {"20": bad}, "column_offset for switch 20: the value must be a whole number")
            for bad in (0, 51, -51):
                self.stops(branches(), {"20": bad}, f"switch 20: columns must be 1 to 50, or -1 to -50 to the left, not {bad}")
            for bad in ({}, {"columns": 1}, {"keep_width": True}, {"columns": 1, "keep_width": True, "rows": 1}):
                self.stops(branches(), {"20": bad}, 'switch 20: an object value holds "columns" and "keep_width", both')
            for bad in (1, "yes", None):
                self.stops(branches(), {"20": {"columns": 1, "keep_width": bad}}, '"keep_width" must be true or false')
            self.stops(branches(), {"20": kept("right")}, "columns must be a whole number, not 'right'")
            for bad in (0, 51, 1.5, True):
                self.stops(branches(), {"20": kept(bad)}, "switch 20: ")
            self.stops(branches(), {" ": 1}, "switch label must be a non-empty string")
            self.stops(branches(), {"99": 1}, "fx: column_offset names switch 99, which this input does not have")
            self.stops(branches({"20": "20*"}), {"20": 1, "20*": 2}, "which are the same switch")

    def test_a_number_two_switches_share(self):
        self.stops(branches({"31": "30"}), {"30": 1}, "switch 30: 2 switches of this band have that number")

    def test_a_switch_with_no_run(self):
        g = made_up("1A-e0 300,1B-e1 300,1C-2A 30,2B-e2 100,2C-e3 100")
        with mock.patch.object(along, "sloped_leg", return_value=None):
            self.stops(g, {"1": 1}, "switch 1: it is not drawn with one leg level and one sloped, so it has no run")

    def test_points_on_a_diagonal(self):
        nodes = {k: dict(kind="switch" if k in "mn" else "end", label=k, ins={}, outs={}) for k in "mnpq"}
        nodes["m"].update(outs={"C": "s"})
        nodes["n"].update(ins={"A": "s"}, outs={"B": "b", "C": "c"})
        strands = {"s": dict(src=("m", "C"), dst=("n", "A")), "b": dict(src=("n", "B"), dst=("p", "E")),
                   "c": dict(src=("n", "C"), dst=("q", "E"))}
        R = dict(srow=dict(b=1, c=0), nrow=dict(m=2, n=1, p=1, q=0), diag={"s"})
        with self.assertRaisesRegex(along.ColumnOffsetError, "switch n: the track at its points is one diagonal from "
                                                             "switch m, which cannot be drawn longer"):
            along.moving(R, nodes, strands, "n", "n")


class Rules(unittest.TestCase):
    def test_pushed_moves_only_what_is_in_the_way(self):
        x = dict(a=0, b=2, c=5, d=6)
        held = [("a", "b", 1, ()), ("b", "c", 1, ()), ("c", "d", 1, ())]
        self.assertEqual(along.pushed(x, {"b": 3}, held), (dict(a=0, b=3, c=5, d=6), None))
        self.assertEqual(along.pushed(x, {"b": 5}, held), (dict(a=0, b=5, c=6, d=7), None))
        self.assertEqual(along.pushed(x, {"c": 1}, held), (dict(a=-1, b=0, c=1, d=6), None))
        self.assertEqual(along.pushed(x, {"b": 5, "d": 6}, held), (None, ("b", "d", 1)))

    def test_the_drawing_keeps_all_its_own_rules(self):
        for g in (runaround(), branches(), siding(), crossover(), made_up(MAIN)):
            band = solve(g)
            args = (band["R"], band["nodes"], band["strands"], band["x"], band["need"], {})
            for u, v, w, why in along.rules(*args):
                self.assertGreaterEqual(band["x"][v] - band["x"][u], w, why)


if __name__ == "__main__":
    unittest.main()
