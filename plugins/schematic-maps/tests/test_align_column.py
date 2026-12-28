"""The `align_column` preference: a named switch of one band drawn in the same column of the page as a named switch of
another. Small made-up tracks only, and the example's sheet."""
import copy
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers
from schematic import align, along, draw, layout, le, report, sheet
from schematic.core import SchematicError
from test_row_offset import branches, made_up, two_pieces, where

UPPER = "11A-e0 300,11B-12B 1500,11C-13A 200,13B-12C 1200,13C-e1 100,12A-e2 300"      # a runaround: 13, with a spur, on the siding
LINE = UPPER.replace("12A-e2 300", "12A-14A 1500,14B-e2 1500,14C-e3 900")             # the runaround with a switch beyond it
SPURS = "1A-e0 300,1B-2A 300,1C-e1 50,2B-3B 900,2C-e2 50,3C-e3 50,3A-4A 900,4B-e4 1500,4C-e5 1500"      # room to spare
RUNGS = "1A-e0 300,2B-e1 300,1C-2C 30,1B-3B 900,2A-4A 900,3C-4C 30,3A-e2 300,4B-e3 300"     # two tracks, two crossovers
SIDING = "1A-e0 300,1B-2C 900,1C-2B 800,2A-e1 300"         # each track slopes at one switch, at opposite ends


def drawn(graphs, prefs=None, page=None):
    """The sheet of `graphs`, {input name: graph}, with each input's preferences and the page's."""
    with tempfile.TemporaryDirectory() as d:
        for name, p in (prefs or {}).items():
            (Path(d) / f"{name}.preferences.json").write_text(json.dumps(p))
        if page:
            (Path(d) / "sheet.preferences.json").write_text(json.dumps(page))
        return sheet.build([(copy.deepcopy(g), name) for name, g in graphs.items()], d)


def pair():
    return {"upper": made_up(UPPER), "lower": branches()}


def lined(value, page=None, graphs=None, **lower):
    return drawn(graphs or pair(), {"lower": dict(lower, align_column=value)}, page)


def spots(s):
    """{switch: x on the page, in drawing units}, from where page_svg last put each band of the sheet `s`."""
    calls, real = {}, draw.draw_band

    def spy(band, title, opts, top, left):
        calls[title] = band, opts, left
        return real(band, title, opts, top, left)

    with mock.patch.object(draw, "draw_band", spy):
        s.redraw()
    out = {}
    for title, (band, opts, left) in calls.items():
        key, x = draw.band_key(title), band["x"]
        cell = opts.get("band_cell", {}).get(key, opts["cell"])
        for n, d in band["nodes"].items():
            if d["kind"] == "switch":
                c = max(x.values()) - x[n] if key in opts.get("rotate_bands", ()) else x[n] - min(x.values())
                out[d["label"]] = left + c * cell
    return out


def band_of(s, word):
    return next(b for t, b, _ in s.bands if t.startswith(word))


class InLine(unittest.TestCase):
    def check(self, s, *pairs):
        at = spots(s)
        for a, b in pairs:
            self.assertAlmostEqual(at[a], at[b], delta=0.1, msg=(a, b))
        self.assertEqual({t: f for t, f in s.faults().items() if f}, {})

    def test_every_switch_goes_in_line_with_every_switch_of_the_other_band(self):
        base = drawn(pair())
        for a in ("10", "20", "30", "31"):
            for b in ("11", "12", "13"):
                s = lined({a: b})
                self.check(s, (a, b))
                self.assertEqual(band_of(s, "Lower")["R"], band_of(base, "Lower")["R"])
                self.assertEqual(band_of(s, "Upper")["x"], band_of(base, "Upper")["x"])      # the other band stays as it was
                self.assertLessEqual(abs(band_of(s, "Lower").get("nudge", 0)), 28)
                self.assertTrue(any(line.startswith(f"align_column: switch {a} is drawn ") for line in s.log), s.log)

    def test_the_drawn_number_of_the_switch_moves_with_it(self):
        spec = "1A-e0 300,1B-e1 300,1C-e2 300"
        s = drawn({"upper": made_up(spec.replace("1A", "7A").replace("1B", "7B").replace("1C", "7C")),
                   "lower": made_up("1A-e0 900,1B-e1 300,1C-e2 300")}, {"lower": {"align_column": {"1": "7"}}})
        x = [float(re.search(rf'<text x="([\d.]+)"[^>]*>{n}</text>', s.svg())[1]) for n in "17"]
        self.assertAlmostEqual(*x, delta=0.11)

    def test_page_settings_are_counted(self):
        for page in ({"equal_width": True}, {"equal_width": True, "band_width": {"Lower": 0.8}}, {"rotate_bands": ["Lower"]},
                     {"rotate_bands": ["Upper"]}, {"rotate_bands": ["Upper", "Lower"]}, {"band_align": {"Lower": "left"}},
                     {"band_align": {"Lower": "right"}}, {"band_shift": {"Lower": 33}}, {"band_cell": {"Upper": 40}},
                     {"rotate_bands": ["Lower"], "equal_width": True, "band_align": {"Lower": "right"}}):
            for value in ({"20": "12"}, {"30": "13"}):
                with self.subTest(page=page, value=value):
                    self.check(lined(value, page), *value.items())

    def test_with_the_sibling_keys(self):
        for prefs in ({"row_offset": {"20": 1}}, {"switch_side": {"31": "above"}}, {"mirror": {"10": "C"}},
                      {"column_offset": {"30": 2}}, {"column_offset": {"30": {"columns": 1, "keep_width": True}}},
                      {"mirror": {"30": "B"}, "switch_side": {"31": "below"}, "row_offset": {"20": 1}, "column_offset": {"30": 1}}):
            base = band_of(drawn(pair(), {"lower": prefs}), "Lower")
            for page in ({}, {"rotate_bands": ["Lower"]}):
                with self.subTest(prefs=prefs, page=page):
                    to = "12" if page else "13"
                    s = lined({"20": to}, page, **prefs)
                    at, out = spots(s), band_of(s, "Lower")
                    self.assertAlmostEqual(at["20"], at[to], delta=0.1)
                    self.assertEqual(out["R"], base["R"])
                    self.assertEqual(s.faults()["Lower level"], layout.check(base))
                    if "column_offset" in prefs:        # still exactly as far along as the number says
                        free = band_of(drawn(pair(), {"lower": {k: v for k, v in prefs.items() if k != "column_offset"}}), "Lower")
                        by = prefs["column_offset"]["30"]
                        self.assertEqual(where(out)["30"][0] - where(free)["30"][0], by if by in (1, 2) else 1)

    def test_a_sidings_two_tracks_do_not_meet(self):
        for hands in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            g = made_up(SIDING)
            g["nodes"]["1"]["hand"], g["nodes"]["2"]["hand"] = hands
            for value in ({"1": "12"}, {"2": "11"}, {"1": "13"}, {"2": "13"}):
                s = lined(value, graphs={"upper": made_up(UPPER), "lower": g})
                self.check(s, *value.items())
                at = where(band_of(s, "Lower"))
                self.assertGreater(at["2"][0] - at["1"][0], 1, (hands, value))

    def test_two_switches_of_a_band_line_up_with_two_of_the_other(self):
        self.check(lined({"20": "11", "30": "13"}), ("20", "11"), ("30", "13"))

    def test_a_chain_and_a_band_that_both_moves_and_is_followed(self):
        third = made_up("41A-e0 900,41B-e1 300,41C-e2 100")
        s = drawn(dict(pair(), third=third), page={"align_column": {"41": "20", "20": "12"}})
        self.check(s, ("41", "20"), ("20", "12"))

    def test_keys_that_name_switches_both_ways_between_two_bands(self):
        s = drawn(pair(), {"lower": {"align_column": {"10": "11"}}, "upper": {"align_column": {"12": "31"}}})
        self.check(s, ("10", "11"), ("12", "31"))

    def test_a_crossovers_other_half_slides_along_and_the_log_names_this_key(self):
        s = lined({"1": "13"}, graphs={"upper": made_up(UPPER), "lower": made_up(RUNGS)})
        self.check(s, ("1", "13"))
        self.assertTrue(any("align_column: switch 2 moves along with switch 1" in line for line in s.log), s.log)


class OnlyWhatMust(unittest.TestCase):
    """Everything but the named switch, what goes with it and what is in its way stays in its column."""

    def moved(self, value, page=None, **lower):
        """({switch or end: columns it moved}, how much wider the band got, the sheet), counted from the band's left edge."""
        graphs = {"upper": made_up(LINE), "lower": made_up(SPURS)}
        s = lined(value, page, graphs, **lower)
        a, b = (band_of(x, "Lower")["x"] for x in (drawn(graphs, {"lower": lower}, page), s))
        at = spots(s)
        for one, two in value.items():
            self.assertAlmostEqual(at[one], at[two], delta=0.1)
        self.assertEqual(s.faults()["Lower level"], [])
        low, low2 = min(a.values()), min(b.values())
        by = {n: b[n] - low2 - a[n] + low for n in a}
        return {n: c for n, c in by.items() if c}, max(b.values()) - low2 - max(a.values()) + low, s

    def test_the_rest_holds_its_column_and_spare_columns_are_used(self):
        for page in (None, {"equal_width": True}):
            for value, want in (({"1": "13"}, {"1": 2, "2": 2, "e1": 2, "e2": 1}),
                                ({"2": "12"}, {"2": 4, "e2": 4, "3": 1}),
                                ({"3": "14"}, {"3": 4, "e3": 4, "4": 1}),
                                ({"2": "11"}, {"2": -3, "e2": -3, "1": -2, "e1": -3})):
                with self.subTest(page=page, value=value):
                    by, wider, s = self.moved(value, page)
                    self.assertEqual((by, wider), (want, 0))
                    self.assertNotIn("nudge", band_of(s, "Lower"))

    def test_nothing_is_pushed_to_keep_a_spurs_length(self):
        up = ("11B-e1 300,11C-e2 600,12B-11A 1500,12C-e3 200,13B-12A 1500,13C-e4 1500,14A-13A 50,14B-15B 900,14C-16A 50,"
              "16B-15C 1500,16C-e5 900,17A-15A 200,17C-e6 300,17B-e7 600")
        low = ("1A-e1 1500,1C-e2 600,2A-1B 50,2C-e3 200,3A-2B 900,3B-4B 900,3C-4C 50,5B-4A 50,5C-e4 900,5A-e5 300")
        graphs = {"upper": made_up(up), "lower": made_up(low)}
        a, s = drawn(graphs), lined({"3": "15"}, graphs=graphs)
        a, b = where(band_of(a, "Lower")), where(band_of(s, "Lower"))
        self.assertEqual({n: b[n][0] - a[n][0] for n in "12345"}, {"1": 0, "2": -3, "3": -5, "4": 0, "5": 0})
        self.assertEqual(s.faults()["Lower level"], [])

    def test_the_band_gets_wider_only_by_what_is_missing(self):
        by, wider, s = self.moved({"4": "11"})
        self.assertEqual(wider, 3)
        self.assertEqual(abs(band_of(s, "Lower")["nudge"]), 14)

    def test_switches_of_one_column_stay_in_one_where_there_is_room(self):
        nodes = {n: {"kind": "end" if n == "e" else "switch"} for n in "abcde"}
        x, new = {"a": 0, "b": 4, "c": 4, "e": 7, "d": 9}, {"a": 3, "b": 6, "c": 5, "e": 7, "d": 9}
        near = lambda gap: [("a", "b", 3, ()), ("a", "c", 2, ()), ("c", "e", 2, ()), ("c", "d", gap, ())]
        self.assertEqual(along.stacked(nodes, x, new, {"a": 3}, near(3)), dict(new, c=6, e=8))  # an end is pushed for it
        self.assertEqual(along.stacked(nodes, x, new, {"a": 3}, near(4)), new)                  # a switch is not
        self.assertEqual(along.stacked(nodes, x, new, {"a": 3, "e": 7}, near(3)), new)

    def test_one_that_column_offset_pushed_into_its_place_or_out_of_it(self):
        n = 0
        for other, by in (("3", 2), ("3", -5), ("2", 4), ("4", -4), ("1", 5)):
            for one in "1234":
                for two in ("11", "12", "13", "14"):
                    if one == other:
                        continue
                    try:
                        self.moved({one: two}, column_offset={other: by})
                    except align.AlignError as e:
                        self.assertIn("too near each other", str(e))
                        continue
                    n += 1
        self.assertGreater(n, 20)

    def test_two_that_only_a_wider_band_can_part(self):
        graphs = {"upper": made_up(UPPER), "lower": made_up(SPURS)}
        with self.assertRaisesRegex(align.AlignError, "too near each other"):
            lined({"1": "11", "4": "13"}, None, graphs)
        s = lined({"1": "11", "4": "13"}, {"equal_width": True}, graphs)        # narrower columns: more of them in between
        at = spots(s)
        self.assertAlmostEqual(at["1"], at["11"], delta=0.1)
        self.assertLess(abs(at["4"] - at["13"]), 14.1)


class Halves(unittest.TestCase):
    """The halves of a crossover share one number; what each is joined to tells them apart."""

    def graphs(self):
        g = made_up(RUNGS)
        g["nodes"]["2"]["label"] = "1"
        for e in g["edges"]:
            if {e["u"], e["v"]} == {"1", "e0"}:
                e["names"] = ["East Lead"]
        return {"upper": made_up(UPPER), "lower": g}

    def test_by_the_switch_or_the_track_it_is_joined_to(self):
        for label, n in (("1@3", "1"), ("1@East Lead", "1"), ("1@east lead", "1"), ("1@4", "2")):
            s = lined({label: "13"}, graphs=self.graphs())
            self.assertEqual([a[:2] for a in band_of(s, "Lower")["aligned"]], [(n, label)])
            self.assertEqual(s.faults()["Lower level"], [])
            s = drawn(self.graphs(), {"upper": {"align_column": {"13": label}}})
            self.assertEqual(band_of(s, "Upper")["aligned"][0][3:], (n, label))
            self.assertEqual(s.faults()["Upper level"], [])

    def test_the_number_alone_stops_and_the_message_says_how(self):
        with self.assertRaisesRegex(align.AlignError, "2 switches of Lower level have the number 1 .* as 1@3 or 1@4"):
            lined({"1": "13"}, graphs=self.graphs())

    def both_ways(self, graphs, label, n, **lower):
        """`label` names node `n` of the lower input as a key and as a value."""
        s = drawn(graphs, {"lower": dict(lower, align_column={label: "13"})})
        self.assertEqual([a[:2] for _, b, _ in s.bands for a in b.get("aligned", ())], [(n, label)])
        s = drawn(graphs, {"lower": lower, "upper": {"align_column": {"13": label}}})
        self.assertEqual([a[3:] for _, b, _ in s.bands for a in b.get("aligned", ())], [(n, label)])
        self.assertFalse(any("not drawn" in line for line in s.log), s.log)

    def test_a_name_that_the_band_no_longer_has(self):
        for names, label in ((["Track 7"], "1@Track 7"), (["Track 7"], "1@7"), (["S-9", "S-9 East"], "1@S-9 East"),
                             (["Lead", "Mid", "Far"], "1@Mid"), (["A / B"], "1@A"), (["A / B"], "1@A / B")):
            graphs = self.graphs()
            next(e for e in graphs["lower"]["edges"] if {e["u"], e["v"]} == {"1", "e0"})["names"] = names
            with self.subTest(names=names, label=label):
                self.both_ways(graphs, label, "1")

    def test_the_middle_name_of_a_turnback(self):
        g = made_up("1A-e0 300,2B-e1 300,1C-2C 30,1B-3B 900,2A-4A 900,3C-4C 30,3A-5A 900,4B-e3 300,5B-6A 900,5C-6B 900,6C-e9 300")
        next(e for e in g["edges"] if {e["u"], e["v"]} == {"5", "6"})["names"] = ["Lead", "Mid", "Far"]
        self.both_ways({"upper": made_up(UPPER), "lower": g}, "5@Mid", "5")

    def test_a_neighbour_on_another_level(self):
        graphs = self.graphs()
        for n, d in graphs["lower"]["nodes"].items():
            if d["kind"] != "end":
                d["z"] = 10 if n == "3" else 0
        levels = {"bands": [{"name": "Low", "below": 5}, {"name": "High", "below": 99}]}
        for label, n in (("1@3", "1"), ("1@4", "2")):
            self.both_ways(graphs, label, n, levels=levels)
        with self.assertRaisesRegex(align.AlignError, "2 switches of Low have the number 1 .* as 1@3 or 1@4"):
            lined({"1": "13"}, graphs=graphs, levels=levels)

    def test_a_name_on_both_halves_does_not_become_one_of_them(self):
        g = self.graphs()
        for e in g["lower"]["edges"]:
            if {e["u"], e["v"]} in ({"1", "e0"}, {"2", "e1"}):
                e["names"] = ["S-9", "S-9 East"] if "e0" in (e["u"], e["v"]) else ["S-9 East"]
        with self.assertRaisesRegex(align.AlignError, "2 switches of Lower level have the number 1@S-9 East .* as 1@3 or 1@4"):
            lined({"1@S-9 East": "13"}, graphs=g)

    def test_what_names_none_or_reads_two_ways(self):
        for label in ("1@99", "1@West Lead", "9@3"):
            with self.assertRaisesRegex(align.AlignError, f"names switch {label}, which this input does not have"):
                lined({label: "13"}, graphs=self.graphs())
        g = self.graphs()
        for e in g["lower"]["edges"]:
            if {e["u"], e["v"]} == {"2", "e1"}:
                e["names"] = ["3"]
        with self.assertRaisesRegex(align.AlignError, "1@3 reads two ways"):
            lined({"1@3": "13"}, graphs=g)


class OtherBand(unittest.TestCase):
    def test_one_number_on_several_bands(self):
        graphs = {"upper": made_up(UPPER), "lower": branches(), "third": branches()}
        with self.assertRaisesRegex(align.AlignError, 'switch 13: Lower level and Third level each have a switch 20; say which, '
                                                      'as {"13": {"switch": "20", "band": "Lower level"}}'):
            drawn(graphs, {"upper": {"align_column": {"13": "20"}}})
        for band in ("Third", "Third level"):
            s = drawn(graphs, {"upper": {"align_column": {"13": {"switch": "20", "band": band}}}})
            x = [b["x"] for t, b, _ in s.bands]
            self.assertEqual(x[1], x[2])            # neither of the others moved
            self.assertEqual(band_of(s, "Upper")["aligned"][0][2], "Third level")

    def test_two_bands_of_one_title(self):
        graphs = {"upper": made_up(UPPER), "lower": branches(), "third": branches()}
        same = {"level_title": "Yard"}
        with self.assertRaisesRegex(align.AlignError, 'switch 13: 2 bands have a switch 20, and more than one of them is titled '
                                                      'Yard, so "band" cannot say which; give each input a title'):
            drawn(graphs, {"upper": {"align_column": {"13": "20"}}, "lower": same, "third": same})

    def test_a_key_that_is_the_same_number_as_its_value(self):
        graphs = {"upper": branches(), "lower": made_up("20A-e0 900,20B-e1 300,20C-e2 300")}
        for prefs, page in (({"lower": {"align_column": {"20": "20"}}}, None),
                            ({}, {"align_column": {"20": {"switch": "20", "band": "Upper"}}})):
            s = drawn(graphs, prefs, page)
            self.assertEqual([len(b.get("aligned", ())) for _, b, _ in s.bands], [0, 1])
            self.assertEqual(s.faults(), {"Upper level": [], "Lower level": []})

    def test_a_switch_on_a_piece_that_was_not_drawn(self):
        real = layout.layout

        def fail_the_second(g, opts, w):
            if "b10" in g["nodes"]:
                raise SchematicError("no drawing found")
            return real(g, opts, w)

        g = two_pieces()
        for n, d in g["nodes"].items():
            if n.startswith("b") and d["kind"] == "switch":
                d["label"] = n
        with mock.patch.object(layout, "layout", fail_the_second):
            log = drawn({"fx": g, "upper": made_up(UPPER)}, page={"align_column": {"13": "b10", "b20": "12"}}).log
            lost = next(line for line in log if ": not drawn, " in line).split(": not drawn, ")[0]
            for band in (lost, lost.split()[0]):
                again = drawn({"fx": g, "upper": made_up(UPPER)}, page={"align_column": {"13": {"switch": "b10", "band": band}}}).log
                self.assertIn("align_column: switch 13 is not lined up with switch b10, which is on a piece that was not drawn", again)
        self.assertIn("align_column: switch 13 is not lined up with switch b10, which is on a piece that was not drawn", log)
        self.assertTrue(any("its align_column for switch b20 is not applied" in line for line in log), log)


class ThePage(unittest.TestCase):
    def test_without_the_key_nothing_of_it_runs_and_the_page_is_the_same(self):
        with mock.patch.object(align, "Slide", side_effect=AssertionError("run")), \
                mock.patch.object(align, "on_page", side_effect=AssertionError("run")):
            plain = drawn(pair())
            empty = drawn(pair(), {"lower": {"align_column": {}}})
        self.assertEqual((plain.svg(), plain.log), (empty.svg(), empty.log))
        self.assertFalse(any(k in b for _, b, _ in plain.bands for k in ("nudge", "sliding", "aligned", "unaligned")))

    def test_the_same_twice_and_nothing_left_on_the_band(self):
        a, b = lined({"20": "12"}), lined({"20": "12"})
        self.assertEqual((a.svg(), a.log), (b.svg(), b.log))
        self.assertFalse(any("sliding" in band for _, band, _ in a.bands))

    def test_a_folded_band_is_reported_not_refused(self):
        spec = "1A-e0 300," + ",".join(f"{k}B-{k + 1}A 900,{k}C-e{k} 50" for k in range(1, 9)) + ",9B-e10 300,9C-e11 50"
        graphs = {"upper": made_up(re.sub(r"(\d)([ABC])", r"2\1\2", spec)), "lower": made_up(spec)}
        s = lined({"4": "27"}, {"fold": True, "fold_min_scale": 0.95}, graphs)
        self.assertTrue(any(line.startswith("page folding") for line in s.log), s.log)
        found = report.run(s)["Lower level"]["faults"]
        self.assertEqual(len(found), 1)
        self.assertRegex(found[0], r"^not in line: switch 4 is drawn [\d.]+ columns \w+ of switch 27 \(Upper level\), as a folded")
        self.assertIn(f"align_column: Lower level: {found[0]}", s.log)
        s = lined({"4": "27"}, None, graphs)            # the same sheet, not folded
        at = spots(s)
        self.assertAlmostEqual(at["4"], at["27"], delta=0.1)
        self.assertEqual(s.faults()["Lower level"], [])

    def test_a_second_switch_between_columns_of_two_widths_goes_to_the_nearest_and_is_reported(self):
        page, n = {"band_cell": {"Upper": 37}}, 0
        for value in ({"20": "11", "30": "13"}, {"10": "11", "31": "12"}):
            s = lined(value, page)
            at = spots(s)
            off = [abs(at[a] - at[b]) for a, b in sorted(value.items())]
            self.assertLess(off[0], 0.1)
            self.assertLessEqual(off[1], 14.1)
            self.assertEqual(len(s.faults()["Lower level"]), int(off[1] > 0.1))
            n += off[1] > 0.1
        self.assertTrue(n)

    def test_the_log_counts_the_columns_as_they_are_drawn(self):
        for page in ({"equal_width": True}, {"band_cell": {"Lower": 40}}):
            s = lined({"20": "12"}, dict(page, band_shift={"Lower": 9}))
            title, band, opts = next(b for b in s.bands if b[0].startswith("Lower"))
            cell = draw.page_places(s.bands, dict(sheet.DEFAULTS, **page))[[t for t, *_ in s.bands].index(title)][1]
            self.assertIn(f"align_column: {title} is drawn {abs(band['nudge']) / cell:.2g} of a column further "
                          f"{'right' if band['nudge'] > 0 else 'left'} on the page for it", s.log)

    def test_station_bars_follow(self):
        prefs = {"stations": {"Yard": ["20"]}}
        bar = lambda s: float(re.search(r'<text x="([\d.]+)"[^>]*>YARD</text>', s.svg())[1])
        self.assertGreater(bar(lined({"20": "12"}, **prefs)), bar(drawn(pair(), {"lower": prefs})))

    def test_a_room_round_that_cannot_take_it_keeps_the_drawing_before_it(self):
        real, rounds = align.apply, []

        def once(*a):
            rounds.append(1)
            if len(rounds) > 1:
                raise align.AlignError("align_column for switch 20: too near")
            return real(*a)

        def unplaced(bands, o):
            for _, band, _ in bands:
                band["unplaced"], band["short"] = ["x"], [next(iter(band["strands"]))]
            return "<svg></svg>"

        with mock.patch.object(align, "apply", once), mock.patch.object(sheet.draw, "page_svg", unplaced), \
                mock.patch.object(align, "on_page", return_value=[]):
            s = lined({"20": "12"})
        self.assertEqual(len(rounds), 2)
        self.assertIn("R12 round 1 not kept, the earlier drawing stands: align_column for switch 20: too near", s.log)

    def test_a_room_round_lines_up_again(self):
        g = pair()
        real, first = draw.page_svg, []

        def short_once(bands, o):
            out = real(bands, o)
            for title, band, _ in bands:
                if title.startswith("Upper") and not first:
                    first.append(1)
                    band["unplaced"], band["short"] = ["x"], [next(k for k in sorted(band["strands"]) if draw.can_grow(band, k))]
            return out

        with mock.patch.object(sheet.draw, "page_svg", short_once):
            s = lined({"20": "12"}, graphs=g)
        self.assertTrue(any(line.startswith("R12 round 1: upper runs lengthened") for line in s.log), s.log)
        self.assertEqual(sum(line.startswith("align_column: switch 20 is drawn") for line in s.log), 1)
        at = spots(s)
        self.assertAlmostEqual(at["20"], at["12"], delta=0.1)

    def test_a_panel_of_the_sheet_draws(self):
        self.assertTrue(le.panel(lined({"30": "13"}).bands))

    def test_the_example(self):
        labels = {t: sorted(d["label"] for d in b["nodes"].values() if d["kind"] == "switch") for t, b, _ in helpers.build().bands}
        (low, a), (high, b) = sorted(labels.items())
        src, tried = helpers.data_with_signals(), 0
        with tempfile.TemporaryDirectory() as d:
            for p in src.iterdir():
                if p.is_file():
                    shutil.copy(p, d)
            f = Path(d) / "example.preferences.json"
            prefs = json.loads(f.read_text())
            for one, two in ((a[0], b[-1]), (b[0], a[-1]), (a[-1], b[0])):
                if a.count(one) + b.count(one) > 1 or a.count(two) + b.count(two) > 1:
                    continue
                f.write_text(json.dumps(dict(prefs, align_column={one: two})))
                s = sheet.build([(helpers.graph(), "example")], d)
                self.assertEqual({t: v for t, v in s.faults().items() if v}, {}, (one, two))
                tried += 1
        self.assertGreater(tried, 0)


class Stops(unittest.TestCase):
    def stops(self, value, message, page=None, **lower):
        with self.assertRaisesRegex(align.AlignError, message):
            lined(value, page, **lower)

    def test_before_any_layout(self):
        with mock.patch.object(layout, "layout", side_effect=AssertionError("laid out")):
            for bad in ([["20", "12"]], "20", 1, True):
                self.stops(bad, "align_column must be an object of switch label")
            for bad in (12, "", " ", None, True, ["12"]):
                self.stops({"20": bad}, "align_column for switch 20: the switch to line it up with must be a switch label")
            for bad in ({}, {"switch": "12"}, {"band": "Upper"}, {"switch": "12", "band": "Upper", "rows": 1}):
                self.stops({"20": bad}, 'switch 20: an object value holds "switch" and "band", both')
            self.stops({"20": {"switch": "12", "band": 1}}, 'switch 20: "band" must be')
            self.stops({" ": "12"}, "switch label must be a non-empty string")
            self.stops({"99": "12"}, "lower: align_column names switch 99, which this input does not have")
            self.stops({"12": "20"}, "lower: align_column names switch 12, which this input does not have")
            self.stops({"20": "99"}, "align_column for switch 20 names switch 99, which no input of the sheet has")
            self.stops({"20": "12"}, "align_column and column_offset both say where switch 20 goes", column_offset={"20": 1})

    def test_two_keys_for_one_switch(self):
        with self.assertRaisesRegex(align.AlignError, "switch 20\\* and switch 20, which are the same switch: keep one"):
            lined({"20": "12", "20*": "13"}, graphs={"upper": made_up(UPPER), "lower": branches({"20": "20*"})})

    def test_what_only_the_bands_can_say(self):
        self.stops({"20": "30"}, "switch 20: switch 30 is on the same band, Lower level; name a switch of another band")
        self.stops({"20": {"switch": "12", "band": "Middle"}}, "switch 20: there is no band Middle to find switch 12 on "
                                                               r"\(bands: Upper level, Lower level\)")
        self.stops({"20": {"switch": "12", "band": "Lower"}}, "switch 20: Lower has no switch 12")
        for value, prefs in (({"30": "13"}, {"30": "31"}), ({"20": "30"}, {"13": "12", "12": "30"})):
            with self.assertRaisesRegex(align.AlignError, "switch"):
                lined(value, graphs={"upper": made_up(UPPER), "lower": branches(prefs)})

    def test_a_shared_number(self):
        for value, graphs in (({"30": "13"}, {"upper": made_up(UPPER), "lower": branches({"31": "30"})}),
                              ({"13": "30"}, {"lower": made_up(UPPER), "other": branches({"31": "30"})})):
            with self.assertRaisesRegex(align.AlignError, "2 switches of .* level have the number 30"):
                lined(value, graphs=graphs)

    def test_a_ring(self):
        with self.assertRaisesRegex(align.AlignError, "align_column for switch 13 and switch 20: each is lined up with the other"):
            drawn(pair(), page={"align_column": {"20": "13", "13": "20"}})

    def test_what_cannot_slide_names_both_switches(self):
        real = along.sloped_leg
        with mock.patch.object(along, "sloped_leg", lambda R, nodes, strands, n: None if n == "20" else real(R, nodes, strands, n)):
            self.stops({"20": "12"}, r"align_column for switch 20 \(to line up with switch 12\): .*no run")
        self.stops({"10": "12", "30": "11"}, r"switch 10 \(to line up with switch 12\) and switch 30 \(to line up with "
                                             r"switch 11\): .* too near each other")

    def test_the_message_mentions_column_offset_only_when_it_is_used(self):
        with self.assertRaises(align.AlignError) as e:
            lined({"10": "12", "30": "11"})
        self.assertNotIn("column_offset", str(e.exception))
        graphs = {"upper": made_up(LINE), "lower": made_up(SPURS)}
        with self.assertRaisesRegex(align.AlignError, r"^align_column for switch 2 \(to line up with switch 14\): with column_offset "
                                                      r"for switch 3, .* too near each other"):
            lined({"2": "14"}, graphs=graphs, column_offset={"3": 2})

    def test_one_that_stays_as_far_off_however_far_it_slides(self):
        page = {"band_align": {"Upper": "right", "Lower": "right"}}
        with self.assertRaisesRegex(align.AlignError, r"align_column for switch 20: it cannot be brought in line with switch 12 "
                                                      r"of Upper level: however far it slides it stays 1 "
                                                      r"column off.* try band_shift {\"Lower\": 28}"):
            lined({"20": "12"}, page)
        s = lined({"20": "12"}, dict(page, band_shift={"Lower": 28}))      # what the message suggests
        at = spots(s)
        self.assertAlmostEqual(at["20"], at["12"], delta=0.1)


if __name__ == "__main__":
    unittest.main()
