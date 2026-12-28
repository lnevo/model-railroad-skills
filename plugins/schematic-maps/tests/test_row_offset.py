"""The `row_offset` preference: a switch reached by a slope, and what hangs off it, drawn further out, with nothing else
in the band moved. Small made-up tracks only."""
import json
import re
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the plugin on the path)
from schematic import layout, offsets, report, sheet
from schematic.core import SchematicError

CELL = 28           # pixels a column or a row is drawn at, in the SVG of the plain fixtures below


def graph(tracks, switches, ends, labels=None):
    """A plan graph from tracks (u, port, v, port, cm, main), switch ids and end ids. A switch's label is its id."""
    nodes = {n: dict(kind="switch", label=(labels or {}).get(n, n), xy=[i * 10, 0], hand=1, dirs={})
             for i, n in enumerate(switches)}
    nodes.update({n: dict(kind="end", sub="bumper", label="", xy=[0, 5]) for n in ends})
    edges = [dict(id=f"t{i}", u=u, up=up, v=v, vp=vp, names=[], cm=float(cm), link=False, main=main, hidden=False)
             for i, (u, up, v, vp, cm, main) in enumerate(tracks)]
    return dict(nodes=nodes, edges=edges)


def branches(labels=None):
    """A main 10 - 30 - 31 with a slope up from 10 to switch 20 (its own level track and a sloped leg beyond) and
    another up from 30 to a level track: the case row_offset is for."""
    return graph([("w", "E", "10", "A", 300, True), ("10", "B", "30", "A", 900, True),
                  ("10", "C", "20", "A", 200, False), ("20", "B", "e1", "E", 100, False),
                  ("20", "C", "e2", "E", 300, False), ("30", "B", "31", "A", 30, True),
                  ("30", "C", "e3", "E", 300, False), ("31", "B", "e4", "E", 300, True),
                  ("31", "C", "e5", "E", 300, False)],
                 ["10", "20", "30", "31"], ["w", "e1", "e2", "e3", "e4", "e5"], labels)


def ring():
    """Four switches in a ring off a main, two ends off the last switch: a value on switch 3 puts its tracks over the ring's."""
    return graph([("w", "E", "1", "A", 300, True), ("1", "B", "2", "A", 800, True), ("2", "C", "3", "A", 40, False),
                  ("2", "B", "4", "A", 800, True), ("1", "C", "4", "C", 300, False), ("3", "B", "x0", "E", 50, False),
                  ("3", "C", "x1", "E", 50, False), ("4", "B", "x2", "E", 300, False)],
                 ["1", "2", "3", "4"], ["w", "x0", "x1", "x2"])


def loop():
    """Switch 20 is reached by a slope from 10, and its other leg runs back to the main at 30."""
    return graph([("w", "E", "10", "A", 300, True), ("10", "B", "30", "A", 300, True), ("10", "C", "20", "A", 200, False),
                  ("20", "B", "30", "C", 300, False), ("20", "C", "x1", "E", 300, False),
                  ("30", "B", "x2", "E", 300, True)], ["10", "20", "30"], ["w", "x1", "x2"])


def made_up(spec):
    """A graph from "1B-2C 30,..." (switch 1's leg B to switch 2's leg C, 30 cm); e0, e1 and so on are track ends."""
    tracks, switches, ends = [], set(), set()
    for item in spec.split(","):
        pair, cm = item.split()
        track = []
        for x in pair.split("-"):
            end = x.startswith("e")
            (ends if end else switches).add(x if end else x[:-1])
            track += [x, "E"] if end else [x[:-1], x[-1]]
        tracks.append((*track, float(cm), False))
    return graph(tracks, sorted(switches), sorted(ends))


def rows_and_facing(band):
    """({switch or end: row}, {strand: (from port, to port)}): what `row_offset` leaves alone outside the moved part."""
    return ({name: row for name, (_, row) in where(band).items()},
            {sid: (s["src"], s["dst"]) for sid, s in band["strands"].items()})


def solve(g, **prefs):
    """The band of `g` laid out with these layer 3 preferences (the way the sheet does: options, then layout)."""
    return layout.layout(g, dict(sheet.DEFAULTS, **prefs), [])


def where(band):
    """{switch or end: (column, row)}, switches by label."""
    R = band["R"]
    return {(d.get("label") or n): (band["x"][n], R["nrow"][n]) for n, d in band["nodes"].items() if n in R["nrow"]}


def built(g, prefs):
    """The sheet of `g` drawn from a <name>.preferences.json holding `prefs`."""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "fx.preferences.json").write_text(json.dumps(prefs))
        return sheet.build([(g, "fx")], d, preferences=True)


def text_at(svg, text):
    """(x, y) of the one <text> element that says `text`."""
    found = re.findall(rf'<text x="([\d.]+)" y="([\d.]+)"[^>]*>{re.escape(text)}</text>', svg)
    assert len(found) == 1, (text, found)
    return float(found[0][0]), float(found[0][1])


class MovedPart(unittest.TestCase):
    def test_the_switch_and_what_hangs_off_it_move_out_and_nothing_else(self):
        base, out = where(solve(branches())), where(solve(branches(), row_offset={"20": 1}))
        for name in ("20", "e1", "e2"):         # the switch, its level track's end and its sloped leg's end
            self.assertEqual((out[name][0] - base[name][0], out[name][1] - base[name][1]), (1, 1), name)
        for name in sorted(set(base) - {"20", "e1", "e2"}):     # every other switch and end: the same column, the same row
            self.assertEqual(out[name], base[name], name)

    def test_the_slope_is_drawn_as_many_rows_longer_at_45_degrees(self):
        for k in (1, 2, 3):
            band = solve(branches(), row_offset={"20": k})
            R, x = band["R"], band["x"]
            n10 = next(n for n, d in band["nodes"].items() if d["label"] == "10")
            n20 = next(n for n, d in band["nodes"].items() if d["label"] == "20")
            slope = next(s for s, d in band["strands"].items() if {d["src"][0], d["dst"][0]} == {n10, n20})
            rows = R["srow"][slope] - R["nrow"][n10]
            self.assertEqual(rows, 1 + k)
            self.assertEqual(band["need"][slope][0], rows)      # as many columns as rows
            self.assertEqual(layout.check(band), [])

    def test_two_switches_each_move_their_own_part(self):
        g = graph([("w", "E", "10", "A", 300, True), ("10", "B", "30", "A", 900, True), ("10", "C", "20", "A", 200, False),
                   ("20", "B", "e1", "E", 100, False), ("20", "C", "40", "A", 100, False), ("40", "B", "e2", "E", 100, False),
                   ("40", "C", "e3", "E", 100, False), ("30", "B", "e4", "E", 300, True), ("30", "C", "e5", "E", 300, False)],
                  ["10", "20", "30", "40"], ["w", "e1", "e2", "e3", "e4", "e5"])
        base = where(solve(g))
        both = where(solve(g, row_offset={"20": 1, "40": 2}))
        for name, (dc, dr) in {"20": (1, 1), "e1": (1, 1), "40": (3, 3), "e2": (3, 3), "e3": (3, 3)}.items():
            self.assertEqual((both[name][0] - base[name][0], both[name][1] - base[name][1]), (dc, dr), name)
        for name in ("10", "30", "e4", "e5", "w"):
            self.assertEqual(both[name], base[name], name)

    def test_absent_empty_and_the_same_twice_draw_the_same(self):
        none, empty = solve(branches()), solve(branches(), row_offset={})
        self.assertEqual((where(none), none["R"]["srow"]), (where(empty), empty["R"]["srow"]))
        a, b = solve(branches(), row_offset={"20": 1}), solve(branches(), row_offset={"20": 1})
        self.assertEqual((where(a), a["R"]["srow"], a["x"]), (where(b), b["R"]["srow"], b["x"]))
        self.assertEqual(built(branches(), {"row_offset": {"20": 1}}).svg(), built(branches(), {"row_offset": {"20": 1}}).svg())

    def test_the_part_follows_a_moved_switch_given_by_its_plan_number_or_without_its_star(self):
        starred = branches({"20": "20*"})
        self.assertEqual(where(solve(starred, row_offset={"20": 1}))["20*"], where(solve(branches(), row_offset={"20": 1}))["20"])


class SeenByTheRest(unittest.TestCase):
    def test_the_fault_report_and_the_drawing_see_the_moved_part(self):
        s = built(branches(), {"row_offset": {"20": 1}})
        (title, band, _), = s.bands
        self.assertEqual(report.run(s)[title]["faults"], [])
        self.assertEqual(where(band)["20"][1] - where(built(branches(), {}).bands[0][1])["20"][1], 1)

    def test_a_label_and_a_station_bar_follow_the_moved_switch(self):
        stations = {"Yard": ["10", "20"]}
        before, after = (built(branches(), p).svg() for p in ({"stations": stations},
                                                                {"stations": stations, "row_offset": {"20": 1}}))
        (x0, y0), (x1, y1) = text_at(before, "20"), text_at(after, "20")
        self.assertEqual(y1 - y0, CELL)                             # the label is a row lower
        self.assertLessEqual(abs((x1 - x0) - CELL), CELL / 2)       # and about a column along
        self.assertEqual(text_at(after, "10"), text_at(before, "10"))       # a label of a switch that did not move stays
        bar = lambda svg: [tuple(map(float, m)) for m in re.findall(r'<path d="M([\d.]+),([\d.]+) L[\d.]+,[\d.]+ L([\d.]+),[\d.]+ L[\d.]+,[\d.]+" stroke-width="1.4"/>', svg)
                           if float(m[1]) > 120]
        (l0, t0, r0), (l1, t1, r1) = bar(before)[0], bar(after)[0]
        self.assertEqual((l1, t1 - t0, r1 - r0), (l0, CELL, CELL))      # same left end, a row lower, a column longer

    def test_a_value_that_causes_a_fault_is_reported_not_refused(self):
        self.assertEqual(layout.check(solve(ring())), [])
        for k in (1, 2):
            s = built(ring(), {"row_offset": {"3": k}})
            faults = report.run(s)[s.bands[0][0]]["faults"]
            self.assertTrue(any(f.startswith("cross") for f in faults), faults)
            self.assertTrue(any(f.startswith("on top of each other") for f in faults), faults)
            self.assertIn("<svg", s.svg())


class Stops(unittest.TestCase):
    def stops(self, g, prefs, message):
        with self.assertRaises(SchematicError) as cm:
            built(g, prefs)
        self.assertNotIsInstance(cm.exception, (KeyError, TypeError))
        self.assertRegex(str(cm.exception), message)
        return cm.exception

    def test_a_value_that_is_not_an_object(self):
        for bad in ([["20", 1]], "20", 1, True):
            self.stops(branches(), {"row_offset": bad}, "row_offset must be an object")

    def test_an_object_value_without_both_keys_names_them(self):
        for bad in ({"rows": 1}, {"rows": 1, "form": "10"}, {"from": "10"}, {}):
            self.stops(branches(), {"row_offset": {"20": bad}},
                       r'switch 20: an object value holds "rows" and "from", both, as \{"rows": 1, "from": "14"\}')

    def test_a_value_that_is_not_a_whole_number(self):
        for bad in (1.5, "1", True, None, [1]):
            self.stops(branches(), {"row_offset": {"20": bad}}, r"row_offset for switch 20: rows must be a whole number")

    def test_zero_a_negative_and_a_too_big_value(self):
        self.stops(branches(), {"row_offset": {"20": 0}}, r"switch 20: rows must be 1 to 8, not 0")
        self.stops(branches(), {"row_offset": {"20": 9}}, r"switch 20: rows must be 1 to 8, not 9")
        self.stops(branches(), {"row_offset": {"20": -1}}, r"switch 20: -1 is negative; a row offset puts the switch further out")

    def test_a_key_that_is_no_switch_of_the_input(self):
        self.stops(branches(), {"row_offset": {"99": 1}}, r"fx: row_offset names switch 99, which this input does not have")
        self.stops(branches(), {"row_offset": {"": 1}}, r"switch label must be a non-empty string")
        self.stops(branches(), {"row_offset": {"e1": 1}}, r"switch e1, which this input does not have")      # an end is no switch

    def test_two_keys_for_one_switch(self):
        self.stops(branches({"20": "20*"}), {"row_offset": {"20": 1, "20*": 2}}, r"which are the same switch")

    def test_a_number_two_switches_share(self):
        self.stops(branches({"31": "30"}), {"row_offset": {"30": 1}}, r"switch 30: 2 switches of this band have that number")

    def test_a_switch_no_slope_runs_into(self):
        for label in ("10", "30", "31"):        # on the main row: nothing to be further from
            self.stops(branches(), {"row_offset": {label: 1}}, rf"switch {label}: no sloped track runs into it")

    def test_a_switch_whose_far_side_joins_back_to_the_slope(self):
        self.stops(loop(), {"row_offset": {"20": 1}}, r"switch 20: what hangs off it joins back to the track its slope leaves")

    def test_a_from_that_is_misshapen_or_no_switch_of_the_input(self):
        self.stops(branches(), {"row_offset": {"20": {"rows": 1, "from": "10", "x": 2}}}, r'switch 20: an object value holds "rows" and "from", both')
        self.stops(branches(), {"row_offset": {"20": {"rows": 1, "from": ""}}}, r'switch 20: "from" must be a switch label')
        self.stops(branches(), {"row_offset": {"20": {"rows": 1.5, "from": "10"}}}, r"switch 20: rows must be a whole number")
        self.stops(branches(), {"row_offset": {"20": {"rows": 1, "from": "99"}}}, r'fx: row_offset for switch 20 names switch 99 in "from", which this input does not have')

    def test_a_from_that_is_not_where_the_slope_comes_from(self):
        self.stops(branches(), {"row_offset": {"20": {"rows": 1, "from": "30"}}},
                   r'switch 20: no sloped track into it comes from switch 30, its "from"; the sloped tracks into it come from switch 10')

    def test_an_error_is_raised_before_any_layout_for_a_bad_shape(self):
        from unittest import mock
        with mock.patch.object(layout, "layout", side_effect=AssertionError("laid out")):
            self.stops(branches(), {"row_offset": {"20": 1.5}}, "whole number")
            self.stops(branches(), {"row_offset": {"99": 1}}, "does not have")


class DrawnAsWithoutIt(unittest.TestCase):
    """Which way the switches face, and the rows outside the moved part, are those of the drawing without the key."""

    def compare(self, spec, label, moved):
        plain = solve(made_up(spec))
        out = solve(made_up(spec), row_offset={label: 1})
        (rows0, facing0), (rows1, facing1) = rows_and_facing(plain), rows_and_facing(out)
        self.assertEqual(layout.check(plain), [])
        self.assertEqual(facing1, facing0)
        self.assertEqual({n: rows1[n] - rows0[n] for n in rows0 if rows1[n] != rows0[n]}, moved)
        return out

    def test_a_switch_that_a_search_round_puts_level_is_not_refused(self):
        out = self.compare("1B-2C 30,1C-3B 100,2A-1A 300,3A-e0 50,3C-e1 400,2B-e2 200", "3", {"3": 1, "e0": 1, "e1": 1})
        self.assertEqual(layout.check(out), [])

    def test_no_other_way_of_facing_the_switches_is_taken(self):
        out = self.compare("1C-2A 300,1B-3B 30,1A-e0 200,2B-e1 200,3A-e2 200,3C-e3 50,2C-e4 200", "2",
                           {"2": 1, "e1": 1, "e4": 1})
        self.assertEqual(layout.check(out), [])

    def test_a_value_that_causes_a_fault_keeps_the_fold_and_is_reported(self):
        out = self.compare("1B-2A 100,2C-3A 300,1C-4A 100,4B-e0 400,1A-e1 200,2B-e2 400,3C-e3 50,3B-e4 400,4C-e5 400",
                           "3", {"3": 1, "e3": 1, "e4": 1})
        self.assertTrue(layout.check(out))

    def test_the_rules_the_search_settled_with_hold_through_the_move(self):
        spec = "1B-3B 200,2B-3C 30,4B-1C 400,4C-e0 200,4A-e1 100,2A-e2 200,2C-e3 100,1A-e4 50,3A-e5 400"
        out = self.compare(spec, "2", {"2": 1, "e2": 1, "e3": 1})
        self.assertEqual(layout.check(out), [])       # from no rules alone, two tracks outside the part clash

    def test_the_columns_from_no_rules_are_kept_when_they_fault_less(self):
        spec = "3C-2C 30,1C-3A 30,1A-3B 300,2B-e0 100,2A-e1 100,1B-e2 200"
        out = solve(made_up(spec), row_offset={"3": 1})
        self.assertEqual(len(layout.check(out)), 1)   # under the settled rules alone, four faults

    def test_two_tracks_that_did_not_move_are_not_put_on_each_other(self):
        """From the settled rules and from none alike, a track or turnback off the part is put on another one there."""
        for spec, wanted, part in (
                ("1A-2A 50,1C-3A 300,2B-4A 50,2C-4B 30,1B-e0 300,3B-e1 100,3C-e2 200,4C-e3 30", {"3": 2}, {"3", "e1", "e2"}),
                ("1A-2B 300,1B-3A 50,3C-4A 30,2C-5C 30,1C-e0 200,2A-e1 200,3B-e2 30,4B-e3 50,4C-e4 30,5A-e5 300,5B-e6 200",
                 {"4": 1}, {"4", "e3", "e4"})):
            with self.subTest(spec=spec):
                self.assertEqual(layout.check(solve(made_up(spec))), [])
                out = solve(made_up(spec), row_offset=wanted)
                self.assertEqual(layout.faults_outside(layout.faults(out), out["strands"], part), set())
                self.assertTrue(layout.check(out))      # the moved part's own faults stay, and are reported

    def test_the_held_columns_are_placed_in_one_round(self):
        """A second round would add the rules that clear the part's faults, and put two tracks off the part together."""
        out = solve(made_up("1C-2C 100,1B-3C 100,2A-4A 50,4C-5B 50,2B-6C 30,6B-7A 100,1A-e0 300,3A-e1 200,3B-e2 50,"
                            "4B-e3 200,5A-e4 200,5C-e5 50,6A-e6 300,7B-e7 50,7C-e8 30"), row_offset={"5": 1})
        self.assertEqual(layout.faults_outside(layout.faults(out), out["strands"], {"5", "e4", "e5"}), set())

    def with_ends(self, spec, wanted, subs=None, west=None):
        """`spec` with these ends made connectors and the track to end `west` the declared west end, `wanted` moved."""
        g, opts = made_up(spec), dict(sheet.DEFAULTS, row_offset=wanted)
        for n, sub in (subs or {}).items():
            g["nodes"][n].update(sub=sub, to="X")
        if west:
            next(e for e in g["edges"] if e["v"] == west)["names"] = ["West"]
            opts["left_end"] = "West"
        return layout.layout(g, opts, [])

    def test_two_ends_on_one_point_do_not_win_over_a_fault_that_is_reported(self):
        out = self.with_ends("1B-2C 30,2A-3C 30,1C-e0 400,3B-e1 300,3A-e2 200,1A-e3 30,2B-e4 300", {"1": 1}, west="e3")
        at = where(out)
        self.assertNotEqual(at["e0"], at["e1"])
        self.assertEqual([f.split(":")[0] for f in layout.check(out)], ["on top of each other"])

    def test_a_connector_on_another_track_does_not_win_over_a_fault_that_is_reported(self):
        out = self.with_ends("1C-2B 200,1B-3B 400,3C-4B 30,2A-5C 300,4C-e0 400,1A-e1 100,5B-e2 400,5A-e3 30,3A-e4 30,"
                             "4A-e5 50,2C-e6 200", {"2": 1},
                             dict(e0="helix", e1="helix", e5="helix", e2="link", e3="link"))
        at = where(out)
        self.assertNotEqual(at["e1"], at["e2"])
        self.assertEqual([f.split(":")[0] for f in layout.check(out)], ["cross"])

    def test_ends_that_do_meet_and_a_connector_without_room_are_reported(self):
        out = self.with_ends("1B-2C 30,2B-3A 30,2A-4C 300,1C-e0 50,4B-e1 200,4A-e2 300,3B-e3 30,3C-e4 300,1A-e5 200",
                             {"1": 1}, dict(e0="link", e3="link", e4="helix", e5="helix"), "e1")
        self.assertEqual((where(out)["e0"], layout.faults(out)), (where(out)["e2"], []))
        self.assertEqual(layout.check(out), ["meet at one point: track end-1 and track 4-end near column 3, row 2"])
        out = self.with_ends("1C-2C 300,1A-3C 200,2B-4B 30,3A-5B 30,2A-e0 300,5A-e1 30,4C-e2 300,1B-e3 300,3B-e4 100,"
                             "5C-e5 50,4A-e6 200", {"1": 1}, dict(e0="link", e1="helix", e4="link", e5="link"), "e3")
        self.assertEqual(layout.check(out), ["no room for a connector: track 2-end and track end-3 near column 4, row 3"])

    def test_the_sheet_log_and_report_say_that_ends_meet(self):
        g = made_up("1B-2C 30,2B-3A 30,2A-4C 300,1C-e0 50,4B-e1 200,4A-e2 300,3B-e3 30,3C-e4 300,1A-e5 200")
        for n, sub in dict(e0="link", e3="link", e4="helix", e5="helix").items():
            g["nodes"][n].update(sub=sub, to="X")
        g["edges"][4]["names"] = ["West"]
        s = built(g, {"row_offset": {"1": 1}, "left_end": "West"})
        self.assertTrue(any("1 drawing faults ['meet at one point: t3 / t5']" in x for x in s.log), s.log)
        self.assertEqual(len([f for f in report.run(s)[s.bands[0][0]]["faults"] if f.startswith("meet at one point")]), 1)

    def test_a_part_that_goes_past_the_declared_west_end_is_warned_of(self):
        g = made_up("1A-2C 50,1C-3B 200,3C-4C 30,1B-e0 400,2A-e1 400,2B-e2 300,3A-e3 300,4A-e4 50,4B-e5 400")
        g["edges"][3]["names"] = ["West"]
        opts = dict(sheet.DEFAULTS, left_end="West")
        plain, moved = [], []
        before = where(layout.layout(g, opts, plain))
        after = where(layout.layout(g, dict(opts, row_offset={"4": 1}), moved))
        ends = [e for e in before if e.startswith("e")]
        self.assertEqual(min(ends, key=lambda e: before[e][0]), "e0")       # the declared end is the leftmost
        self.assertTrue(any(after[e][0] < after["e0"][0] for e in ("e4", "e5")), after)     # until switch 4's part moves
        self.assertEqual([w for w in plain if "row_offset" in w], [])
        self.assertEqual(len([w for w in moved if "row_offset: the moved part goes past an end" in w]), 1, moved)


def two_pieces():
    """Two tracks that do not join, each as `branches` with a switch numbered 20; the second piece's ids start "b"."""
    g, b = branches(), branches()
    g["nodes"].update({"b" + n: dict(d, label="b" + n if d["label"] and n != "20" else d["label"])
                       for n, d in b["nodes"].items()})
    g["edges"] += [dict(e, id="b" + e["id"], u="b" + e["u"], v="b" + e["v"]) for e in b["edges"]]
    return g


class AcrossPieces(unittest.TestCase):
    def test_a_number_in_two_bands_is_said_in_the_log(self):
        g = two_pieces()
        log = built(g, {"row_offset": {"20": 1}}).log
        self.assertEqual([x for x in log if "row_offset" in x],
                         ["fx: row_offset 20 moves a switch of that number in each of Fx level and Fx level, piece 2"])

    def test_columns_that_cannot_be_placed_after_the_move_stop_and_drop_no_piece(self):
        from unittest import mock
        real_apply, real_place = offsets.apply, layout.place

        def marked(R, nodes, strands, wanted):
            rows, moved = real_apply(R, nodes, strands, wanted)
            return dict(rows, moved=True), moved

        def place(nodes, strands, R, *args, **kw):
            if R.get("moved"):
                raise layout.Unsettled("columns: constraints do not settle")
            return real_place(nodes, strands, R, *args, **kw)

        g = two_pieces()
        g["nodes"]["20"]["label"] = "19"        # only the smaller piece has a switch 20
        with mock.patch.object(offsets, "apply", marked), mock.patch.object(layout, "place", place), \
                self.assertRaisesRegex(offsets.RowOffsetError,
                                       r"switch 20: with the part moved out the columns cannot be placed"):
            built(g, {"row_offset": {"20": 1}})

    def test_a_smaller_piece_that_cannot_be_drawn_names_the_preference_it_takes_with_it(self):
        from unittest import mock
        real = layout.layout

        def fail_the_second(g, opts, w):
            if "b10" in g["nodes"]:
                raise SchematicError("no drawing found")
            return real(g, opts, w)

        g = two_pieces()
        g["nodes"]["20"]["label"] = "19"
        with mock.patch.object(layout, "layout", fail_the_second):
            log = built(g, {"row_offset": {"20": 1}}).log
        self.assertIn("Fx level, piece 2: not drawn, no drawing found; its row_offset for switch 20 is not applied", log)


class Moving(unittest.TestCase):
    """offsets.apply on made-up rows."""

    def made(self):
        """m (row 2) slopes down to n (row 1) by strand s; n's level leg b runs to end p, its sloped leg c to end q (row 0)."""
        nodes = {k: dict(kind="switch" if k in "mn" else "end", label=k) for k in "mnpq"}
        strands = {"s": dict(src=("m", "C"), dst=("n", "A")), "b": dict(src=("n", "B"), dst=("p", "E")),
                   "c": dict(src=("n", "C"), dst=("q", "E")), "main": dict(src=("m", "B"), dst=("m", "A"))}
        R = dict(srow=dict(s=1, b=1, c=0, main=2), nrow=dict(m=2, n=1, p=1, q=0), diag=set(), cost=0)
        return R, nodes, strands

    def test_a_part_moved_under_row_zero_brings_the_whole_band_up(self):
        R, nodes, strands = self.made()
        out, moved = offsets.apply(R, nodes, strands, [("n", "n", 2, None)])
        self.assertEqual(moved, {"n", "p", "q"})
        self.assertEqual(out["nrow"], dict(m=4, n=1, p=1, q=0))        # n, p, q two rows further down, m and its main two up
        self.assertEqual(out["srow"], dict(s=1, b=1, c=0, main=4))
        self.assertEqual(R["nrow"], dict(m=2, n=1, p=1, q=0))           # the rows given are not changed

    def two_slopes(self):
        """As `made`, but n's sloped leg c runs level on n's row to switch k (row 0) and slopes there, and s is a
        diagonal: both s (from m) and c (from k) are level at n and sloped at their other switch."""
        R, nodes, strands = self.made()
        nodes.update(k=dict(kind="switch", label="k"), q=dict(kind="end", label="q"))
        strands.update(c=dict(src=("n", "C"), dst=("k", "A")), d=dict(src=("k", "B"), dst=("q", "E")))
        R = dict(R, srow=dict(b=1, c=1, d=0, main=2), nrow=dict(m=2, n=1, p=1, k=0, q=0), diag={"s"})
        return R, nodes, strands

    def test_two_slopes_into_a_switch_stop_and_name_both(self):
        R, nodes, strands = self.two_slopes()
        with self.assertRaisesRegex(offsets.RowOffsetError, r'switch n: 2 sloped tracks run into it, from switch k and m, '
                                    r'so it cannot say which track to move away from; say which, as \{"n": \{"rows": 1, "from": "'):
            offsets.apply(R, nodes, strands, [("n", "n", 1, None)])

    def test_from_says_which_of_two_slopes(self):
        R, nodes, strands = self.two_slopes()
        out, moved = offsets.apply(R, nodes, strands, [("n", "n", 1, "m")])       # away from m: n and all beyond it, k included
        self.assertEqual(moved, {"n", "p", "k", "q"})
        self.assertEqual(out["nrow"], dict(m=3, n=1, p=1, k=0, q=0))
        self.assertEqual(out["srow"], dict(b=1, c=1, d=0, main=3))
        with self.assertRaisesRegex(offsets.RowOffsetError, r'switch n: no sloped track into it comes from switch p, its "from"'):
            offsets.apply(R, nodes, strands, [("n", "n", 1, "p")])

    def test_a_from_on_a_switch_with_one_slope_draws_as_the_rows_alone(self):
        self.assertEqual(where(solve(branches(), row_offset={"20": {"rows": 1, "from": "10"}})),
                         where(solve(branches(), row_offset={"20": 1})))

    def test_nothing_wanted_gives_the_same_rows(self):
        R, nodes, strands = self.made()
        out, moved = offsets.apply(R, nodes, strands, [])
        self.assertIs(out, R)
        self.assertEqual(moved, set())


if __name__ == "__main__":
    unittest.main()
