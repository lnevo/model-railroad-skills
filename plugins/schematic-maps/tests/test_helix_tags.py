"""`helix_tags` (which helix track gets which tag) and `helix_tag_side` (beside, above or below its coil): sheet-wide
preferences, checked by name, seen by the label placer and the label check; with neither the drawing is unchanged."""
import json
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import helpers
from schematic import cats, detail, draw, label_check, layers, le, sheet, tags
from schematic.core import SchematicError

OVER = "the other level"


def built(overrides=None, sheet_prefs=None, two=True, **prefs):
    """The example with `prefs` in its preferences; with `two`, a second helix track, Annex, ends on both levels."""
    src = helpers.data_with_signals()
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for f in src.iterdir():
            shutil.copy(f, d / f.name)
        p = d / "example.plan_overrides.json"
        o = json.loads(p.read_text())
        if two:
            o["edits"].append({"op": "end", "ends": [["22", "C", "Annex", "helix", OVER], ["13", "B", "Annex", "helix", OVER]]})
        o.update(overrides or {})
        p.write_text(json.dumps(o))
        p = d / "example.preferences.json"
        p.write_text(json.dumps(dict(json.loads(p.read_text()), **{"helix_style": "coil", **prefs})))
        if sheet_prefs:
            (d / "sheet.preferences.json").write_text(json.dumps(sheet_prefs))
        return sheet.build([(helpers.graph(), "example")], d)


def shown(s):
    """{(band word, helix track): (tag, side)} of a sheet built with either key."""
    out = {}
    for title, b, _ in s.bands:
        for st in b["strands"].values():
            for n in (st["src"][0], st["dst"][0]):
                d = b["nodes"][n]
                if d.get("sub") == "helix":
                    out[(draw.band_key(title), st["name"])] = (d.get(tags.TAG), d.get(tags.SIDE))
    return out


def spots(svg):
    """[(tag, how far its box's middle is from the nearest coil's middle: x, y)] on the finished page, in coil units."""
    got = {"lines": [], "shapes": [], "texts": []}
    label_check.walk(ET.fromstring(svg), (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), got)
    rings = [b for kind, b in got["shapes"] if kind == "circle" and (b[3] - b[1]) > 1.2 * (b[2] - b[0])]
    unit = (rings[0][3] - rings[0][1]) / 18
    mid = lambda b: ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    out = []
    for t, b in got["texts"]:
        if re.fullmatch(r"H\d+", t):
            x, y = mid(b)
            r = min((mid(r) for r in rings), key=lambda r: abs(r[0] - x) + abs(r[1] - y))
            out.append((t, (x - r[0]) / unit, (y - r[1]) / unit))
    return sorted(out)


def faults(svg):
    return [f for f in label_check.check(svg)[0] if re.fullmatch(r"H\d+", f[1]) or re.fullmatch(r"H\d+", f[2])]


class Tags(unittest.TestCase):
    def test_unset_and_empty_draw_as_before(self):
        base = built()
        self.assertEqual({v for v in shown(base).values()}, {(None, None)})
        for prefs in ({"helix_tags": {}}, {"helix_tags": []}, {"helix_tags": None}, {"helix_tag_side": {}},
                      {"helix_tag_side": None}):
            self.assertEqual(built(**prefs).svg(), base.svg(), prefs)

    def test_stating_what_the_rules_give_draws_the_same(self):
        base = built().svg()
        for prefs in ({"helix_tags": ["Annex", "Summit"]}, {"helix_tags": {"Summit": "H2"}}, {"helix_tag_side": "beside"},
                      {"helix_tag_side": {"Upper": "beside"}}):
            self.assertEqual(built(**prefs).svg(), base, prefs)

    def test_a_list_gives_the_order_and_a_map_the_tag(self):
        for given, summit, annex in ((["Summit", "Annex"], "H1", "H2"), (["Summit"], "H1", "H2"), ({"Summit": "H1"}, "H1", "H2"),
                                     ({"Annex": "H2"}, "H1", "H2"), ({"Annex": "H3"}, "H1", "H3"),
                                     ({"Summit": " N "}, "N", "H1")):
            got = shown(built(helix_tags=given))
            self.assertEqual({k: v[0] for k, v in got.items()},
                             {(b, t): tag for b in ("Upper", "Lower") for t, tag in (("Summit", summit), ("Annex", annex))}, given)

    def test_only_the_tags_change_places(self):
        base, got = built().svg(), built(helix_tags=["Summit", "Annex"]).svg()
        swap = {">H1<": ">H2<", ">H2<": ">H1<"}
        self.assertNotEqual(got, base)
        self.assertEqual(re.sub(">H[12]<", lambda m: swap[m.group()], got), base)

    def test_a_name_with_track_in_front_and_a_turnback_half_get_their_tag(self):
        """The strand is named without "Track ", and a turnback's second half has no name: the tag is on the end."""
        s = built({"helix": {"1": "Track Summit", "22": "Track Summit"}, "main_route": []}, helix_tags={"Track Summit": "H1"})
        self.assertEqual({v[0] for (b, t), v in shown(s).items() if t != "Annex"}, {"H1"})
        s = built({"helix": {"1": "Track Summit", "22": "Track Summit"}, "main_route": []}, helix_tags={"Summit": "H1"})
        self.assertEqual({v[0] for (b, t), v in shown(s).items() if t != "Annex"}, {"H1"})

    def test_labels_and_other_styles(self):
        got = built(helix_tags=["Summit"], track_labels={"Annex": "Zoo"}, helix_style="letters")
        self.assertEqual(shown(got)[("Upper", "Annex")][0], "H2")
        self.assertIn("H1 HELIX TO", built(helix_tags=["Summit"], helix_style="arrow").svg())

    def test_a_long_tag_pushes_the_words_on(self):
        self.assertEqual(faults(built(helix_tags={"Summit": "H100"}).svg()), [])

    def test_what_cannot_be_had_stops(self):
        for given, msg in (
                ({"Nowhere": "H1"}, r"helix_tags names Nowhere, which is not a helix track \(helix tracks: Annex, Summit\)"),
                (["Main"], "helix_tags names Main, which is not a helix track"),
                ({"Summit": "H1", "Annex": "H1"}, "helix_tags gives Annex and Summit the same tag, H1|gives Summit and Annex"),
                (["Summit", "Summit"], "helix_tags lists Summit twice"),
                ({"Summit": ""}, "example: helix_tags gives Summit the tag ''"),
                ({"Summit": 1}, "gives Summit the tag 1"),
                ([1], "helix_tags names helix tracks, not 1"),
                ("Summit", "helix_tags is a list of helix track names")):
            with self.subTest(given=given), self.assertRaisesRegex(SchematicError, msg):
                built(helix_tags=given)
        with self.assertRaisesRegex(SchematicError, "helix_tags gives Summit a tag, but helix_style box draws no tags"):
            built(helix_tags=["Summit"], helix_style="box")

    def test_one_track_named_twice_stops(self):
        with self.assertRaisesRegex(SchematicError, "names one helix track, Summit, twice: Track Summit and Summit"):
            built({"helix": {"1": "Track Summit", "22": "Track Summit"}, "main_route": []},
                  helix_tags={"Track Summit": "H1", "Summit": "H2"})

    def test_inputs_share_one_value(self):
        a, b = {"helix_tags": {"X": "H1"}}, {"helix_tags": {"Y": "H2"}}
        self.assertEqual(tags.merged("helix_tags", [a, b], ["one", "two"]), {"X": "H1", "Y": "H2"})
        self.assertEqual(a, b)
        with self.assertRaisesRegex(SchematicError, "helix_tags gives X 'H1' in one and 'H2' in two"):
            tags.merged("helix_tags", [{"helix_tags": {"X": "H1"}}, {"helix_tags": {"X": "H2"}}], ["one", "two"])
        with self.assertRaisesRegex(SchematicError, "helix_tag_side is 'above' in one and 'below' in two"):
            tags.merged("helix_tag_side", [{"helix_tag_side": "above"}, {"helix_tag_side": "below"}], ["one", "two"])

    def test_the_sheets_own_file_and_underscore_names(self):
        self.assertEqual({v[0] for k, v in shown(built(sheet_prefs={"helix_tags": ["Summit"]})).items() if k[1] == "Summit"}, {"H1"})
        self.assertEqual(layers.merge({"helix_tags": {}}, {"helix_tags": {"_X": "H1"}}), {"helix_tags": {"_X": "H1"}})


class Side(unittest.TestCase):
    def sides(self, given, **more):
        return {k: v[1] for k, v in shown(built(helix_tag_side=given, **more)).items()}

    def test_by_sheet_band_tag_and_tag_on_a_band(self):
        US, UA, LS, LA = ("Upper", "Summit"), ("Upper", "Annex"), ("Lower", "Summit"), ("Lower", "Annex")    # H2, H1
        for given, want in (
                ("above", {US: "above", UA: "above", LS: "above", LA: "above"}),
                ({"Upper": "below"}, {US: "below", UA: "below", LS: "beside", LA: "beside"}),
                ({"H1": "above"}, {US: "beside", UA: "above", LS: "beside", LA: "above"}),
                ({"Upper": "below", "H1": "above"}, {US: "below", UA: "above", LS: "beside", LA: "above"}),
                ({"Upper": {"H1": "below"}, "H1": "above", "_why": "a note"}, {US: "beside", UA: "below", LS: "beside", LA: "above"})):
            self.assertEqual(self.sides(given), want, given)
        self.assertEqual(self.sides({"N": "above"}, helix_tags={"Summit": "N"}),       # the tags as helix_tags gives them
                         {US: "above", UA: "beside", LS: "above", LA: "beside"})

    def test_the_tag_stands_where_asked_also_on_a_turned_band(self):
        for turned in ([], ["Lower"], ["Lower", "Upper"]):
            for side, sign in (("above", -1), ("below", 1)):
                svg = built(helix_tag_side=side, rotate_bands=turned).svg()
                got = spots(svg)
                self.assertEqual(len(got), 4)
                for _, dx, dy in got:
                    self.assertAlmostEqual(dy, sign * 14.2, delta=0.7)
                    self.assertLess(abs(dx), 7.2)                       # over the coil (three rings, 7 units apart)
                self.assertEqual(faults(svg), [], (turned, side))

    def test_marks_around_a_moved_tag_keep_clear(self):
        """Station bars on both sides, mileposts, legends, a small band gap: the tag is on nothing."""
        for side in ("above", "below"):
            for st in ("top", "bottom"):
                svg = built(helix_tag_side=side, mileposts={"step": 0.02}, band_gap=8, band_legend={"Upper": "normal"},
                            stations={"Yard": ["11", "12", "13"], "Junction": ["21", "22"], "Throat": ["1"]},
                            station_side={k: st for k in ("Yard", "Junction", "Throat")}).svg()
                self.assertEqual(faults(svg), [], (side, st))

    def test_a_folded_page_shows_each_tag_once_where_asked(self):
        s = built(helix_tag_side="above")
        bands = [(t, b, dict(o, band_cell={"Lower": 110, "Upper": 110})) for t, b, o in s.bands]
        folds = []
        svg = draw.page_svg(bands, dict(s.opts, equal_width=False, fold=True, _folds=folds))
        self.assertTrue(folds)
        self.assertNotIn("through something", folds[0])
        self.assertIn("(CONTINUED)", svg)
        self.assertIn(" cut at ", folds[0])
        for title, b, o in bands:                   # no cut goes through a tag
            boxes = [x for x in b["fold"]["boxes"]]
            cuts = [float(c) for part in folds[0].split("; ") if part.startswith(title) for c in re.findall(r"[\d.]+(?=,|$| \()", part)]
            self.assertEqual(bool(cuts), title.startswith("Lower"), folds)       # only the long band is cut
            self.assertFalse([1 for u in cuts for x in boxes if x[0] < u < x[2]])

    def test_a_tag_on_a_piece_that_is_not_drawn_is_logged(self):
        real = sheet.layout.layout

        def no_upper(g, opts, w):
            if any(d.get("label") == "22" for d in g["nodes"].values()):
                g["piece"] = 2
                raise SchematicError("no drawing found")
            return real(g, opts, w)

        with mock.patch.object(sheet.layout, "layout", no_upper), mock.patch.object(sheet.draw, "check_control_points"):
            s = built({"helix": {"22": "Summit"}, "main_route": [], "milepost_origin": None}, two=False,
                      helix_tag_side={"H1": "above"}, band_order=[])
        self.assertIn("Upper level: not drawn, no drawing found; helix tag H1 is not shown on it", s.log)

    def test_a_detail_sheet_shows_the_sheets_tag_and_side(self):
        s = built(helix_tag_side={"Upper": "below"}, helix_tags=["Summit"], detail_sheets={"Top": ["22"], "Low": ["1"]})
        allo = [o for _, _, o in s.bands]
        got = {name: detail.sheet_svg(s.bands, members, name, detail.owners(allo))[0] for name, members in detail.selections(allo)}
        self.assertEqual([t for t, _, dy in spots(got["Top"]) if dy > 13], ["H1", "H2"])
        self.assertEqual([(t, abs(dy) < 1) for t, _, dy in spots(got["Low"])], [("H1", True)])
        self.assertEqual(faults(got["Top"]) + faults(got["Low"]), [])

    def test_a_tag_that_lands_on_something_is_a_reported_fault(self):
        s = built(helix_tag_side={"Upper": "above"})
        svg = draw.page_svg([(t, b, dict(o, rowh=14)) for t, b, o in s.bands], dict(s.opts, rowh=14, _folds=[]))
        self.assertTrue(faults(svg))

    def test_the_panels_do_not_change(self):
        a, b = built(two=False), built(two=False, helix_tag_side="above", helix_tags={"Summit": "H2"})
        self.assertEqual(le.panel(a.bands).labels, le.panel(b.bands).labels)
        self.assertEqual(cats.panel(a.bands).labels, cats.panel(b.bands).labels)

    def test_what_cannot_be_had_stops(self):
        for given, msg in (
                ("over", "example: helix_tag_side must be one of beside, above, below, or an object by band or tag, not 'over'"),
                ("", "helix_tag_side must be one of"),
                (["above"], "helix_tag_side must be one of"),
                ({"Upper": "left"}, "helix_tag_side for Upper must be one of beside, above, below"),
                ({"Upper": {"H1": 3}}, "helix_tag_side for H1 on Upper must be one of beside, above, below, not 3"),
                ({"H9": "above"}, r"names H9, which is not a band or a helix tag of the sheet \(bands: Lower, Upper; tags: H1, H2\)"),
                ({"H1": {"H1": "above"}}, "names H1, which is not a band of the sheet"),
                ({"Upper": {"H7": "above"}}, "names H7 on Upper, which has only H1, H2")):
            with self.subTest(given=given), self.assertRaisesRegex(SchematicError, msg):
                built(helix_tag_side=given)
        for style in ("box", "letters", "arrow"):
            with self.assertRaisesRegex(SchematicError, f"helix_tag_side .* helix_style is {style}"):
                built(helix_tag_side={"H1": "above"}, helix_style=style)
        with self.assertRaisesRegex(SchematicError, "names Upper, which is a band and a helix tag"):
            built(helix_tag_side={"Upper": "above"}, helix_tags={"Summit": "Upper"})
        with self.assertRaisesRegex(SchematicError, "names Upper, a band with no helix tag on it"):
            built({"helix": {"1": "Summit"}, "main_route": [], "milepost_origin": None}, two=False, helix_tag_side={"Upper": "above"})


if __name__ == "__main__":
    unittest.main()
