"""The settings that place a sheet's words and bars: `title_align`, `connector_side`, `switch_number_side`, a
`station_side` close to the tracks, `min_cells` to a bumper, `milepost_branches`, `mileposts` `band_step` and the `to` of a
band. Without them the drawing is unchanged."""
import functools
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers
import test_fold
from schematic import detail, draw, fold, label_check, labels, layout, mileposts, sheet
from schematic.core import SchematicError


def built(overrides=None, **prefs):
    """The example with `prefs` in its preferences and `overrides` in its plan overrides."""
    src = helpers.data_with_signals()
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for f in src.iterdir():
            shutil.copy(f, d / f.name)
        for kind, more in (("plan_overrides", overrides or {}), ("preferences", prefs)):
            p = d / f"example.{kind}.json"
            p.write_text(json.dumps(dict(json.loads(p.read_text()), **more)))
        return sheet.build([(helpers.graph(), "example")], d)


@functools.lru_cache(None)
def plain():
    return built()


def texts(svg, word):
    """[(x, y, anchor)] of each text `word`."""
    return [(float(x), float(y), a) for x, y, a in
            re.findall(rf'<text x="([-\d.]+)" y="([-\d.]+)"[^>]*text-anchor="(\w+)"[^>]*>{re.escape(word)}</text>', svg)]


def circles(svg):
    return [(float(x), float(y)) for x, y in re.findall(r'<circle cx="([-\d.]+)" cy="([-\d.]+)" r="8"', svg)]


def bars(svg):
    """[(left x, right x, y of the bar, y of its ends)] of the station bars."""
    return [(float(m[0]), float(m[3]), float(m[2]), float(m[1])) for m in
            re.findall(r'<path d="M([-\d.]+),([-\d.]+) L\1,([-\d.]+) L([-\d.]+),\3 L\4,\2" stroke-width="1.4"/>', svg)]


def level(s, word):
    return next((b, o) for t, b, o in s.bands if t.startswith(word))


class Defaults(unittest.TestCase):
    def test_unset_empty_and_default_values_draw_as_before(self):
        base = plain().svg()
        for prefs in ({"title_align": {}}, {"title_align": {"Lower": "band"}}, {"connector_side": {"Upper": "auto"}},
                      {"switch_number_side": {}}, {"station_side": {}}, {"min_cells": []}):
            with self.subTest(prefs=prefs):
                self.assertEqual(built(**prefs).svg(), base)
        self.assertEqual(built({"milepost_branches": []}, mileposts=True).svg(), built(mileposts={"band_step": {}}).svg())
        side = {"Yard": ["11", "12", "13"]}
        self.assertEqual(built(stations=side, station_side={"Yard": "top"}).svg(),
                         built(stations=side, station_side={"Yard": {"side": "top"}}).svg())


class Title(unittest.TestCase):
    def test_the_title_stands_at_the_margin_and_the_band_does_not_move(self):
        shift = {"band_shift": {"Upper": 90}, "equal_width": False}
        was, now = built(**shift).svg(), built(**shift, title_align={"Upper": "margin"}).svg()
        self.assertNotEqual(texts(was, "UPPER LEVEL")[0][0], draw.PAGE_LEFT)
        self.assertEqual(texts(now, "UPPER LEVEL")[0][0], draw.PAGE_LEFT)
        self.assertEqual(texts(now, "UPPER LEVEL")[0][1], texts(was, "UPPER LEVEL")[0][1])
        self.assertEqual([a for a in was.split("\n") if "UPPER LEVEL" not in a],
                         [a for a in now.split("\n") if "UPPER LEVEL" not in a])

    def test_every_row_of_a_folded_band_has_its_title_at_the_margin(self):
        shift = {"band_shift": {"Lower": 30}}
        bands = [(t, b, dict(o, title_align={"Lower": "margin"}, **shift)) for t, b, o in test_fold.long_bands()]
        svg, notes = test_fold.page(bands, fold=True, **shift)
        self.assertIn("Lower level cut at", "".join(notes))
        first = {x for x, *_ in texts(svg, "LOWER LEVEL")}      # inside the first row's group, which starts at ROW_LEFT + 30
        self.assertEqual(first, {draw.PAGE_LEFT - fold.ROW_LEFT - 30.0})
        again = re.findall(r'<text x="([-\d.]+)"[^>]*>LOWER LEVEL \(CONTINUED\)', svg)
        self.assertEqual({float(x) for x in again}, {draw.PAGE_LEFT})

    def test_a_detail_sheet_keeps_its_title_on_its_band(self):
        s, m = plain(), built(title_align={"Lower": "margin"})
        one = lambda b: detail.sheets(b.bands, [("Yard", ["11", "12", "13"])])[0][2]
        self.assertEqual(one(m), one(s))

    def test_what_cannot_be_read_stops(self):
        for prefs, msg in (({"title_align": {"Upper": "left"}}, "title_align for Upper must be band or margin, not 'left'"),
                           ({"title_align": {"Attic": "margin"}}, "title_align names Attic, which is not a band"),
                           ({"connector_side": {"Upper": "right"}}, "connector_side for Upper must be auto, beside, above or below"),
                           ({"connector_side": {"Attic": "beside"}}, "connector_side names Attic, which is not a band")):
            with self.subTest(prefs=prefs), self.assertRaisesRegex(SchematicError, msg):
                built(**prefs)
        band, title, o = next((b, t, dict(o)) for t, b, o in plain().bands if t.startswith("Upper"))
        nodes = {n: dict(d, sub="bumper") if d.get("sub") == "link" else d for n, d in band["nodes"].items()}
        with self.assertRaisesRegex(SchematicError, "connector_side for Upper must be"):      # no connector on it
            draw.draw_band(dict(band, nodes=nodes), title, dict(o, connector_side={"Upper": "right"}), 0, 0)


class Connector(unittest.TestCase):
    def test_the_words_stand_where_they_are_asked_to(self):
        for side in ("beside", "above", "below"):
            svg = built(connector_side={"Upper": side, "Lower": side}).svg()
            for word in ("TO LOWER LEVEL", "TO UPPER LEVEL"):
                (x, y, anchor), = texts(svg, word)
                cx, cy = min(circles(svg), key=lambda c: abs(c[0] - x) + abs(c[1] - y))
                with self.subTest(side=side, word=word):
                    if side == "beside":        # both circles of the example are at the east end of their track
                        self.assertEqual((round(x - cx, 1), round(y - cy, 1), anchor), (12.0, 2.2, "start"))
                    else:
                        self.assertEqual(y < cy, side == "above")

    def test_a_turned_band_has_them_as_the_reader_sees_them(self):
        svg = built(connector_side={"Upper": "above"}, rotate_bands=["Upper"], equal_width=False).svg()
        (_, y, _), = texts(svg, "TO LOWER LEVEL")
        (_, letter, _) = min(texts(svg, "A"), key=lambda t: abs(t[1] - y))
        self.assertLess(y, letter)

    def test_a_band_says_what_connectors_to_it_read(self):
        bands = [{"name": "Lower level", "below": 5, "to": "Yard"}, {"name": "Upper level", "below": 99}]
        svg = built({"levels": {"bands": bands}}).svg()
        self.assertEqual((len(texts(svg, "TO YARD")), len(texts(svg, "TO LOWER LEVEL")), len(texts(svg, "LOWER LEVEL"))), (1, 0, 1))
        with self.assertRaisesRegex(SchematicError, "band Lower level: to, the words of a connector to it, must be text"):
            built({"levels": {"bands": [dict(bands[0], to=" "), bands[1]]}})


class Numbers(unittest.TestCase):
    def at(self, s, label):
        """How far below its switch's row the number of a switch stands."""
        svg, (band, o) = s.svg(), level(s, "Lower")
        rows = sorted({float(y) for y in re.findall(r'<path d="M[-\d.]+,([\d.]+) L[-\d.]+,\1" stroke-width="3.2"', svg)})
        return min((texts(svg, label)[0][1] - y for y in rows), key=abs)

    def test_a_number_stands_above_or_below(self):
        for label in ("1", "2", "3"):
            for side, dy in (("above", -7), ("below", 13)):
                with self.subTest(label=label, side=side):
                    self.assertAlmostEqual(self.at(built(switch_number_side={label: side}), label), dy, places=1)

    def test_a_star_names_a_moved_switch_only(self):
        s = plain()
        band, _ = level(s, "Lower")
        self.assertEqual([d["label"] for d in band["nodes"].values() if "*" in (d.get("label") or "")], [])
        with self.assertRaisesRegex(SchematicError, r"switch_number_side names switch 1\*, which this input does not have"):
            built(switch_number_side={"1*": "below"})
        edits = [dict(e, map=dict(e["map"], T10="1*")) if e["op"] == "relabel" else e for e in helpers.example.OVERRIDES["edits"]]
        for key in ("1*", "1"):
            for side, dy in (("above", -7), ("below", 13)):
                with self.subTest(key=key, side=side):
                    s = built({"edits": edits}, switch_number_side={key: side})
                    self.assertAlmostEqual(self.at(s, "1*"), dy, places=1)
        with self.assertRaisesRegex(SchematicError, r"names switch 1\* and switch 1, which are the same switch"):
            built({"edits": edits}, switch_number_side={"1*": "below", "1": "below"})

    def test_what_cannot_be_read_stops(self):
        for value, msg in (({"1": "left"}, "switch_number_side for switch 1: the side must be above or below"),
                           (["1"], "switch_number_side must be an object"),
                           ({"99": "above"}, "example: switch_number_side names switch 99, which this input does not have"),
                           ({"6": "above"}, "names switch 6, .*double crossover's stands over its middle")):
            with self.subTest(value=value), self.assertRaisesRegex(SchematicError, msg):
                built(switch_number_side=value)


class CloseBars(unittest.TestCase):
    YARD = {"stations": {"Yard": {"switches": ["11", "12", "13"], "tracks": ["Y-1", "Y-2"]}}}

    def bar(self, side, **more):
        svg = built(**{**self.YARD, **more}, station_side={"Yard": side}).svg()
        (a, b, y, ends), = bars(svg)
        self.assertEqual([f for f in label_check.check(svg)[0] if "YARD" in f], [])
        lines = []
        for d in re.findall(r'<path d="M([^"MZ]+)" stroke-width="(?:3.2|1.4)"', svg):
            pts = [tuple(map(float, p.split(","))) for p in d.split(" L")]
            lines += [(*p, *q) for p, q in zip(pts, pts[1:]) if p[1] == q[1] != y]
        return svg, a, b, y, ends, lines

    def test_a_bar_stands_over_its_own_tracks(self):
        svg, a, b, y, ends, lines = self.bar({"side": "bottom", "at": "tracks", "gap": 40})
        low = max(y1 for x1, y1, x2, y2 in lines if y1 < y and x1 < b and x2 > a)
        self.assertLess(ends, y)
        self.assertGreater(texts(svg, "YARD")[0][1], y)
        band, _ = level(plain(), "Lower")
        rows = band["R"]["srow"]
        own = max(rows[k] for k, s in band["strands"].items() if s["name"] in ("Y-1", "Y-2"))
        nrow = max(band["R"]["nrow"][n] for n, d in band["nodes"].items() if d.get("label") in ("11", "12", "13"))
        self.assertAlmostEqual(y - low, 40 + (max(own, nrow) - max(rows.values())) * 28, delta=0.2)

    def test_a_bar_stands_over_every_track_of_its_length(self):
        svg, a, b, y, ends, lines = self.bar({"side": "top", "at": "span", "gap": 40})
        top = min(y1 for x1, y1, x2, y2 in lines if x1 < b and x2 > a and y1 > y)
        self.assertAlmostEqual(top - y, 40, delta=0.2)
        self.assertGreater(ends, y)
        self.assertLess(texts(svg, "YARD")[0][1], y)

    def test_the_band_makes_room_past_its_outer_rows(self):
        for side in ("top", "bottom"):
            svg = built(stations={"All": ["1", "2", "3", "4"]}, station_side={"All": {"side": side, "at": "span", "gap": 90}}).svg()
            (name,), (title,) = texts(svg, "ALL"), texts(svg, "LOWER LEVEL")
            self.assertGreater(name[1], title[1] + 8)
            self.assertEqual([f for f in label_check.check(svg)[0] if "ALL" in f], [])

    def test_a_plain_bar_goes_out_a_lane_where_a_close_one_is(self):
        svg = built(stations={"One": ["2", "3"], "Two": ["2", "3"]},
                    station_side={"One": {"side": "top", "at": "span"}, "Two": "top"}).svg()
        self.assertLess(texts(svg, "TWO")[0][1], texts(svg, "ONE")[0][1])
        self.assertEqual([f for f in label_check.check(svg)[0] if "ONE" in f or "TWO" in f], [])

    def boxes(self, svg, *names):
        """{station: (left, right, top, bottom)} of each bar with its name, on a sheet whose bars are all on top."""
        out = {}
        for name in names:
            (x, y, _), = texts(svg, name.upper())
            a, b, bar, _ = next(v for v in bars(svg) if abs((v[0] + v[1]) / 2 - x) < 0.2 and abs(v[2] - 7 - y) < 0.2)
            half = labels.text_width(name.upper(), 12, "bold", 1) / 2
            out[name] = (min(a, x - half), max(b, x + half), y - 10, bar + 6)
        return out

    def assertApart(self, svg, *names):
        got = list(self.boxes(svg, *names).values())
        for i, p in enumerate(got):
            for q in got[i + 1:]:
                self.assertFalse(p[0] < q[1] and q[0] < p[1] and p[2] < q[3] and q[2] < p[3], (names, got))
        self.assertEqual([f for f in label_check.check(svg)[0] if any(n.upper() in f for n in names)], [])

    def test_two_close_bars_are_kept_apart(self):
        for at in ("tracks", "span"):
            side = {"side": "top", "at": at}
            with self.subTest(at=at):
                self.assertApart(built(stations={"Alpha": ["1", "2"], "Beta": ["2", "6"]},
                                       station_side={"Alpha": side, "Beta": side}).svg(), "Alpha", "Beta")
        three = {n: {"side": "top", "at": "span"} for n in ("Alpha", "Beta", "Gamma")}
        self.assertApart(built(stations=dict.fromkeys(three, ["1", "2"]), station_side=three).svg(), *three)

    def test_a_plain_bar_clears_a_close_one_at_any_gap(self):
        for gap in (8, 34, 60, 82, 120, 160):
            with self.subTest(gap=gap):
                self.assertApart(built(stations={"Eng": ["8"], "Plainone": ["2", "4"]},
                                       station_side={"Eng": {"side": "top", "at": "span", "gap": gap}, "Plainone": "top"}).svg(),
                                 "Eng", "Plainone")

    def test_a_bar_that_cannot_be_moved_clear_stops_with_both_names(self):
        near = {"side": "top", "at": "tracks", "gap": 8}        # the engine spur is the next row up
        one = built(stations={"One": ["3"]}, station_side={"One": near}).svg()
        self.assertEqual(len(bars(one)), 1)
        with self.assertRaisesRegex(SchematicError, "station_side for Two and One: their bars would lie on each other, and Two's"):
            built(stations={"One": ["3"], "Two": ["3"]}, station_side={"One": near, "Two": near}).svg()

    def test_a_turned_band_has_it_on_the_side_asked_for(self):
        svg = built(stations={"One": ["2", "3"]}, station_side={"One": {"side": "top", "at": "span"}},
                    rotate_bands=["Lower"], equal_width=False).svg()
        self.assertEqual([f for f in label_check.check(svg)[0] if "ONE" in f], [])

    def test_a_detail_sheet_has_it_where_the_sheet_does(self):
        side = {"Yard": {"side": "bottom", "at": "tracks", "gap": 40}}
        one = lambda s: detail.sheets(s.bands, [("Yard", ["11", "12", "13"])])[0][2]
        got = bars(one(built(**self.YARD, station_side=side)))
        self.assertNotEqual(got, bars(one(built(**self.YARD))))

    def test_what_cannot_be_read_stops(self):
        for side, msg in (({"side": "left"}, "station Yard: side must be top or bottom, not 'left'"),
                          ({"at": "span"}, "station Yard: a side given as an object needs `side`"),
                          ({"side": "top", "over": 3}, "station Yard: .* not over"),
                          ({"side": "top", "at": "roof"}, "station Yard: at must be band, tracks or span"),
                          ({"side": "top", "gap": 20}, "station Yard: a gap needs at tracks or span"),
                          ({"side": "top", "at": "span", "gap": 2}, "station Yard: gap must be a number of drawing units, 8 or"),
                          ({"side": "top", "at": "tracks", "gap": 28}, "station_side for Yard: its bar, 28 from its row, would lie on")):
            with self.subTest(side=side), self.assertRaisesRegex(SchematicError, msg):
                built(**self.YARD, station_side={"Yard": side}).svg()


class LongTracks(unittest.TestCase):
    def columns(self, s, name):
        band, _ = level(s, "Lower")
        st = next(v for v in band["strands"].values() if v["name"] == name)
        return band["x"][st["dst"][0]] - band["x"][st["src"][0]]

    def test_a_track_to_a_bumper_is_drawn_longer(self):
        was = self.columns(plain(), "Y-1")
        for hint in (["11", "bumper", 6], ["bumper", "11", 6], ["11", "bumper", 6, "Y-1"], ["11", "bumper", 6, {"leg": "B"}]):
            with self.subTest(hint=hint):
                s = built(min_cells=[hint])
                self.assertEqual((was, self.columns(s, "Y-1")), (2, 6))
                self.assertEqual([f for _, b, _ in s.bands for f in layout.check(b)], [])

    def test_the_leg_picks_one_of_two(self):
        s = built(min_cells=[["13", "bumper", 7, {"leg": "C"}]])
        self.assertEqual((self.columns(s, "Y-4") >= 7, self.columns(s, "Y-3") < 7), (True, True))

    def test_what_cannot_be_read_stops(self):
        for hint, msg in ((["11", "bumper"], "example: min_cells .* the third field is the number of columns"),
                          (["11", "bumper", {"leg": "B"}], "the third field is the number of columns"),
                          (["bumper", "bumper", 4], "names no switch"),
                          (["1", "2", 4, {"leg": "B"}], 'only a hint with "bumper" picks a leg'),
                          (["11", "bumper", 4, {"leg": "X"}], "a leg is picked once"),
                          (["13", "bumper", 4], "min_cells .* reaches 2 tracks .*after the columns, or pick one by its leg"),
                          (["1", "bumper", 4], "switch 1 has no track that ends at a bumper"),
                          (["99", "bumper", 4], "no switch 99 is drawn on this input")):
            with self.subTest(hint=hint), self.assertRaisesRegex(SchematicError, msg):
                built(min_cells=[hint])


class Branches(unittest.TestCase):
    def tables(self, *branches):
        o = dict(sheet.options("example", helpers.data_with_signals(), False), mileposts=True)
        if branches:
            o["milepost_branches"] = list(branches)
        g = sheet.prepare(helpers.graph(), o, [])
        return g, mileposts.compute([g], [o])[0]["edges"]

    def test_the_count_runs_on_from_the_route(self):
        g, was = self.tables()
        _, now = self.tables(["1", "13"])
        self.assertEqual({k: now[k] for k in was}, was)
        more = [now[k] for k in now if k not in was]
        name = {e["id"]: e["names"] for e in g["edges"]}
        self.assertEqual({n for k in set(now) - set(was) for n in name[k]}, {"Yard Lead", "Link 11-12", "Link 12-13"})
        ends = sorted((at, at + m) for _, at, m, _ in more)
        self.assertEqual(ends[0][0], 0.0)       # switch 1 is the origin
        for (_, end), (start, _) in zip(ends, ends[1:]):
            self.assertAlmostEqual(end, start)

    def test_a_second_branch_starts_where_the_first_came(self):
        self.assertEqual(self.tables(["1", "11"], ["11", "13"])[1], self.tables(["1", "13"])[1])

    def test_the_leg_picks_the_track(self):
        g, now = self.tables(["2", "6", {"leg": "C"}])
        name = {e["id"]: e["names"] for e in g["edges"]}
        self.assertIn(["Passing"], [name[k] for k in now if k not in self.tables()[1]])

    def test_the_ticks_are_drawn_with_the_bands_own_step(self):
        s = built({"milepost_branches": [["1", "13"]]}, mileposts={"step": 1, "band_step": {"Lower": 0.05}})
        self.assertIn("mileposts: every 1 mile, Lower every 0.05", "\n".join(s.log))
        self.assertGreater(len(re.findall(r'fill="#fff"/>', s.svg())),
                           len(re.findall(r'fill="#fff"/>', built(mileposts={"step": 1, "band_step": {"Lower": 0.05}}).svg())))

    def zeros(self, svg):
        return len([t for t in texts(svg, "0")])

    def test_the_origins_number_is_drawn_once(self):
        step = {"step": 1, "band_step": {"Lower": 0.02}}
        self.assertEqual(self.zeros(built(mileposts=step).svg()), 1)
        s = built({"milepost_branches": [["1", "13"]]}, mileposts=step)
        self.assertEqual(self.zeros(s.svg()), 1)
        band, _ = level(s, "Lower")
        at = [sid for sid in band["strands"] if any(v == 0 for _, v in mileposts.ticks(band, sid, 0.02))]
        self.assertEqual([band["strands"][sid]["name"] for sid in at], ["Main West"])

    def test_on_a_branch_it_is_drawn_where_no_route_track_leaves_the_origin(self):
        s = built({"milepost_branches": [["1", "13"]]}, mileposts={"step": 1, "band_step": {"Lower": 0.02}})
        band, _ = level(s, "Lower")
        off = [sid for sid, st in band["strands"].items() if st["name"] == "Main West"]
        alone = dict(band, strands={k: v for k, v in band["strands"].items() if k not in off})
        at = [sid for sid in alone["strands"] if any(v == 0 for _, v in mileposts.ticks(alone, sid, 0.02))]
        self.assertEqual([alone["strands"][sid]["name"] for sid in at], ["Yard Lead"])

    def test_what_cannot_be_read_stops(self):
        for branch, msg in (("11", "milepost_branches must be a list"), (["1", "11", "B"], "milepost_branches must be a list"),
                            (["11", "13"], "milepost_branches 11 to 13: no count reaches 11"),
                            (["1", "13", "direct"], "milepost_branches 1 to 13 finds no track between them")):
            with self.subTest(branch=branch), self.assertRaisesRegex(SchematicError, msg):
                self.tables(branch)
        for value, msg in (({"band_step": {"Attic": 1}}, "band_step names Attic, which is not a band of the sheet"),
                           ({"band_step": {"Lower": 0}}, "mileposts band_step for Lower must be a number of miles above 0"),
                           ({"band_step": 1}, "band_step must be an object")):
            with self.subTest(value=value), self.assertRaisesRegex(SchematicError, msg):
                built(mileposts=value)


if __name__ == "__main__":
    unittest.main()
