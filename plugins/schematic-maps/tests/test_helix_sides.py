"""`helix_side` for each helix track, by switch or by name; and mileposts on a detail sheet with a plan cut's end at the
west end of its band."""
import copy
import json
import unittest

import helpers
from schematic import detail, mileposts, sheet
from schematic.core import SchematicError

OVER = "the other level"
ANNEX = {"op": "end", "ends": [["22", "C", "Annex", "helix", OVER], ["13", "B", "Annex", "helix", OVER]]}


def options(two=True, **over):
    o = sheet.options("example", helpers.data_with_signals(), False)
    if two:                             # a second helix track, Annex, on both levels
        o["edits"] = o["edits"] + [ANNEX]
    return dict(o, helix_style="coil", **over)


def bands(log=None, two=True, **over):
    return sheet.build_bands([(helpers.graph(), "example")], [options(two, **over)], [] if log is None else log)


def ends(built):
    """{(band title, helix track): the end of the band it is drawn at}."""
    out = {}
    for title, b, _ in built:
        mid = (min(b["x"].values()) + max(b["x"].values())) / 2
        for s in b["strands"].values():
            for n in (s["src"][0], s["dst"][0]):
                if b["nodes"][n].get("sub") == "helix":
                    out[(title, s["name"])] = "east" if b["x"][n] > mid else "west"
    return out


class HelixSides(unittest.TestCase):
    def test_each_switch_has_its_own_side(self):
        for lower, upper in (("west", "east"), ("east", "west")):
            got = ends(bands(two=False, helix_side={"1": lower, "22": upper}))
            self.assertEqual(got, {("Lower level", "Summit"): lower, ("Upper level", "Summit"): upper})

    def test_a_switch_is_named_as_in_helix(self):
        """By its number, or at a track by the name the plan gives it or the one `helix` gives it."""
        g = copy.deepcopy(helpers.graph())
        track = next(e for e in g["edges"] if "END:W" in (e["u"], e["v"]))
        track["names"] = ["East Lead"]
        for key in ("1", "1@East Lead", "1@Summit"):
            with self.subTest(key=key):
                helix = {"1@East Lead": "Summit", "22": "Summit"}
                o = options(two=False, helix=helix, helix_side={key: "east", "22": "west"})
                self.assertEqual(ends(sheet.build_bands([(g, "example")], [o], [])),
                                 {("Lower level", "Summit"): "east", ("Upper level", "Summit"): "west"})

    def test_two_helix_tracks_of_one_band_end_at_its_two_ends(self):
        for summit, annex in (("west", "east"), ("east", "west")):
            log = []
            got = ends(bands(log, helix_side={"Summit": summit, "Annex": annex, "_why": "a note"}))
            self.assertEqual((got[("Lower level", "Summit")], got[("Lower level", "Annex")]), (summit, annex))
            self.assertNotIn("Lower level: helix_side", "\n".join(log))

    def test_one_side_for_all_said_either_way_draws_the_same(self):
        for side in ("west", "east"):
            word, each = bands(two=False, helix_side=side), bands(two=False, helix_side={"Summit": side})
            self.assertEqual([(t, b) for t, b, _ in word], [(t, b) for t, b, _ in each])

    def test_a_side_that_is_not_kept_is_said(self):
        """Both of Upper's helix tracks leave switch 22 the same way, so they cannot end apart."""
        log = []
        got = ends(bands(log, helix_side={"Summit": "west", "Annex": "east"}))
        self.assertEqual(got[("Upper level", "Summit")], got[("Upper level", "Annex")])
        said = [line for line in log if line.startswith("Upper level") and "could not be drawn at the" in line]
        self.assertEqual(len(said), 1, log)

    def test_what_cannot_be_read_stops(self):
        for sides, msg in (
                ({"1": "left", "22": "east"}, "helix_side for 1 must be west or east, not 'left'"),
                ({"1": ["west"], "22": "east"}, "helix_side for 1 must be west or east"),
                ({"1": "west"}, "helix_side gives no side for Summit from switch 22"),
                ({}, "gives no side for Summit from switch 1, Summit from switch 22"),
                ({"Summit": "west", "2": "east"}, "helix_side names 2, which is neither a helix track nor a switch"),
                ({"Summit": "west", "Nowhere": "east"}, r"names Nowhere.*helix tracks: Summit from switch 1, Summit from"),
                ({"Summit": "west", "1": "east"}, "one helix track two sides: west as Summit and east as 1")):
            with self.subTest(sides=sides), self.assertRaisesRegex(SchematicError, msg):
                bands(two=False, helix_side=sides)


class PlanCutAtTheWestEnd(unittest.TestCase):
    def counts(self, graph):
        """{strand: count at its two ends} of the lower level's band and of a detail sheet of switches 1 and 2."""
        o = options(two=False, mileposts=True)
        g = sheet.prepare(graph, o, [])
        post = mileposts.compute([g], [o])[0]
        band = next(b for t, b, _ in sheet.build_input(graph, "example", o, ["Summit"], [], post) if t == "Lower level")
        cut = detail.cut(band, ["1", "2"], o, "Mill", {})
        return [{sid: mileposts.span(b, sid) for sid in b["strands"]} for b in (band, cut)]

    def test_the_count_is_the_same_as_for_any_other_track_end(self):
        plain = helpers.graph()
        stub = json.loads(json.dumps(copy.deepcopy(plain)).replace('"END:W"', '"CUT:T3"'))
        self.assertIn("CUT:T3", stub["nodes"])
        want, got = self.counts(plain), self.counts(stub)
        self.assertEqual(got, want)
        helix = next(e["id"] for e in stub["edges"] if "CUT:T3" in (e["u"], e["v"]))
        self.assertIsNotNone(got[1][helix])


if __name__ == "__main__":
    unittest.main()
