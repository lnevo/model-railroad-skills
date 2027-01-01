"""The blocks of a solved sheet (schematic.block_layer) and the owner's exceptions to them (schematic.block_overrides),
on the example's sheet and on a small made-up band."""
import unittest

import helpers
from schematic import block_layer, le, plan_tracks
from schematic.block_overrides import HalfGift, Overrides, Split, TrackGift, split_edges
from schematic.core import SchematicError

CORNERS = {"6": {leg: f"OS 6{leg.lower()}" for leg in "ABCD"}}


class Sheet(unittest.TestCase):
    """Cases over `bands`, `joined`, `levels` and the named tracks `found`."""

    def layer(self, *, names=None, tracks=(), halves=(), splits=(), **given):
        """The layer with the strand names `names` ({(band, strand): name}) and the overrides given."""
        found = [dict(t, names=names or {}) for t in self.found]
        block_layer.name_tracks(found)
        return block_layer.layer(self.bands, found, self.levels, Overrides("list.csv", tracks, halves, splits),
                                 **given)

    def stops(self, message, **given):
        with self.assertRaisesRegex(SchematicError, message):
            self.layer(**given)


class Example(Sheet):
    @classmethod
    def setUpClass(cls):
        cls.bands = helpers.build().bands
        cls.joined = le.partners(cls.bands)
        cls.levels = {title: i for i, (title, _b, _o) in enumerate(cls.bands, 1)}
        cls.found = plan_tracks.tracks(cls.bands, cls.joined, {1: "H1", 2: "H2"}, cls.levels)
        cls.lower = next(i for i, (_t, b, _o) in enumerate(cls.bands) if "L11" in b["nodes"])

    def test_a_block_per_switch_and_track_with_short_links_in_the_switches(self):
        lay = self.layer()
        self.assertEqual({k: (p["part_of"], p["cm"]) for k, p in lay.parts.items()},
                         {"Track 11-12": ("OS 11", 21.3), "Track 12-13": ("OS 12", 21.3)})
        os_ = [block for band in lay.bands.values() for block in band["os"].values()]
        self.assertEqual(sorted(os_), sorted(f"OS {n}" for n in (1, 2, 3, 4, 5, 6, 8, 11, 12, 13, 21, 22)))
        self.assertEqual(len(lay.tracks), len(self.found) - 2 + 1)      # less the links, and the loop is two
        self.assertEqual((lay.bands[self.lower]["blocks"]["e14"], lay.rows[self.lower]["e14"]),
                         (["OS 11"], ["Track 11-12"]))
        self.assertEqual((lay.cm["OS 11"], lay.cm["Track 1-2"]), (0.0, 136.0))

    def test_a_balloon_loop_is_two_blocks_by_the_leg_each_leaves(self):
        lay = self.layer()
        rows = lay.rows[self.lower]
        at = {s["src" if s["src"][0] == "S5" else "dst"][1]: rows[sid]
              for sid, s in self.bands[self.lower][1]["strands"].items() if sid.startswith("e12")}
        self.assertEqual(at, {"B": ["Track 5 Loop 1"], "C": ["Track 5 Loop 2"]})
        self.assertEqual(lay.cm["Track 5 Loop 1"], 261.8)

    def test_a_track_cut_by_a_connector_is_one_block_on_both_bands(self):
        lay = self.layer()
        self.assertEqual([lay.rows[bi][sid] for bi, sid in ((1 - self.lower, "e10y"), (self.lower, "e10x"))],
                         [["Track 4-21"]] * 2)

    def test_the_length_of_a_link_and_the_os_names_are_the_callers(self):
        lay = self.layer(link_cm=70.0, os_prefix="Plant ")
        self.assertEqual(lay.parts["Track 4-5"]["part_of"], "Plant 4")
        self.assertEqual(lay.parts["Track 4-5"]["why"],
                         "the rule: under 70 cm between two switches, so in the lower-numbered switch's OS block")

    def test_a_link_cut_by_a_connector_stops(self):
        self.stops("Track 4-21 is under 200 cm, a link, and cut by a connector on 'Lower level'", link_cm=200.0,
                   corners=CORNERS)

    def test_a_mast_at_a_links_end_puts_the_boundary_at_the_mast(self):
        here = self.lower
        lay = self.layer(posts={(here, "L11", "C"): "12L"})
        self.assertEqual(lay.parts["Track 11-12"]["part_of"], "OS 12")
        self.stops("Track 11-12 has a home mast facing it at both ends",
                   posts={(here, "L11", "C"): "12L", (here, "L12", "A"): "13R"})

    def test_a_track_given_to_a_double_crossover_is_in_its_corner_block(self):
        gift = TrackGift(3, 2, ("2", "6"), "OS 6d", parallel=2)
        self.assertEqual(self.layer(tracks=[gift], corners=CORNERS).parts["Track 2-6 2"]["part_of"], "OS 6d")
        self.stops("Track 2-6 2 leaves double crossover 6 at leg D, which has no corner block given", tracks=[gift])

    def test_pieces_given_to_the_switches_at_their_ends(self):
        at_5 = TrackGift(4, 2, ("4", "5"), "OS 5", end="5", cm=20.0)
        lay = self.layer(tracks=[at_5])
        self.assertEqual((lay.cm["Track 4-5"], lay.parts["Track 4-5 at 5"]["cm"]), (45.5, 20.0))
        self.assertEqual(lay.parts["Track 4-5 at 5"]["why"], "list.csv line 4")
        strand = self.bands[self.lower][1]["strands"]["e11"]
        want = [["Track 4-5"], ["Track 4-5 at 5"]]
        self.assertEqual(lay.rows[self.lower]["e11"], sum(want if strand["src"][0] == "S4" else want[::-1], []))
        both = [at_5._replace(cm=None, inside=True), TrackGift(5, 2, ("4", "5"), "OS 4", end="4", inside=True)]
        lay = self.layer(tracks=both)
        self.assertEqual(lay.inside, {"Track 4-5 at 4": "OS 4", "Track 4-5 at 5": "OS 5"})
        self.assertNotIn("Track 4-5", lay.tracks)
        self.assertEqual(sorted(lay.rows[self.lower]["e11"]), ["OS 4", "OS 5"])

    def test_a_row_of_another_level_is_passed_by(self):
        self.assertNotIn("Track 4-5", self.layer(tracks=[TrackGift(2, 7, ("4", "5"), "OS 4")]).parts)

    def test_rows_that_do_not_fit_stop_by_line(self):
        whole = TrackGift(2, 2, ("4", "5"), "OS 4")
        for rows, message in (
                ([whole._replace(switches=("4", "9"))],
                 r"list.csv: line 2 \(level 2\): no track runs Switch 4 to Switch 9 \(tracks at those switches: Track "
                 "4-5, Track 4-8"),
                ([whole._replace(switches=("2", "6"))], r"2 tracks run Switch 2 to Switch 6 .*: give parallel"),
                ([whole._replace(parallel=2)], "parallel 2 of Switch 4 to Switch 5, but 1 track run there"),
                ([whole._replace(end="6")], "end 6 is neither end switch of Track 4-5"),
                ([whole, whole._replace(line=3, end="5")], r"line 3 .* Track 4-5 is given a block on line 2 already"),
                ([whole._replace(block="OS 1")], "list.csv line 2: Track 4-5 is given OS 1, the OS block of neither")):
            with self.subTest(message=message):
                self.stops(message, tracks=rows)

    def test_a_block_has_the_name_its_strands_are_given(self):
        here = self.lower
        lay = self.layer(names={(here, "e1"): "Main", (here, "e12.0"): "East", (here, "e12.1"): "West"},
                         splits=[])
        self.assertLessEqual({"Track Main", "Track East", "Track West"}, set(lay.tracks))
        self.assertLessEqual({"Track Turn 1", "Track Turn 2"},
                             set(self.layer(names={(here, "e12.0"): "Turn", (here, "e12.1"): "Turn"}).tracks))
        self.stops("Track Main names two blocks", names={(here, "e1"): "Main", (here, "e2"): "Main"})


def made(label="7"):
    """Bumper - (A) 7 (C) - (C) 7 (A) - (A) 9, a single crossover, its B legs to bumpers; 9's B leg runs round a
    turnback to 11's B leg, and the other legs of 9 and 11 end at bumpers. `label`: the first half's label."""
    nodes, strands = {}, {}
    for n, number in (("X", label), ("Y", label[:-1] + "B" if label[-1] == "A" else label), ("N", "9"), ("E", "11")):
        nodes[n] = dict(kind="switch", label=number)
    nodes["T"] = dict(kind="turnR")
    for sid, src, dst, edge in (
            ("s1", None, ("X", "A"), "e1"), ("s2", ("X", "C"), ("Y", "C"), "e2"), ("s3", ("X", "B"), None, "e3"),
            ("s4", ("Y", "A"), ("N", "A"), "e4"), ("s5", None, ("Y", "B"), "e5"), ("s6", ("N", "B"), ("T", 0), "e6.0"),
            ("s7", ("T", 1), ("E", "B"), "e6.1"), ("s8", ("N", "C"), None, "e8"), ("s9", ("E", "A"), None, "e9"),
            ("s10", ("E", "C"), None, "e10")):
        bump = "B" + sid
        if src is None or dst is None:
            nodes[bump] = dict(kind="end", sub="bumper")
        strands[sid] = dict(src=src or (bump, "E"), dst=dst or (bump, "E"), edge=edge.split(".")[0], cm=80.0,
                            main=False)
    return dict(nodes=nodes, strands=strands, R=dict(srow={}))


class Made(Sheet):
    levels = {"Yard": 1}
    SPLIT = Split(8, 1, ("9", "11"))

    def use(self, band):
        self.bands = [("Yard", band, {})]
        self.found = plan_tracks.tracks(self.bands, {}, {}, self.levels)

    def setUp(self):
        self.use(made())

    def os_of(self, **given):
        return {n: block for n, block in self.layer(**given).bands[0]["os"].items() if n in "XY"}

    def test_a_crossover_is_one_block_or_one_a_half(self):
        lay = self.layer()
        self.assertEqual((self.os_of(), lay.rows[0]["s2"]), ({"X": "OS 7", "Y": "OS 7"}, ["OS 7"]))
        by_track = [HalfGift(2, 1, "7", "OS 7b", toward="9")]
        self.stops("crossover 7: give both halves an OS block of their own in list.csv, or neither", halves=by_track)
        self.use(made("7A"))
        both = [HalfGift(2, 1, "7A", "Lead"), HalfGift(3, 1, "7B", "Ladder", toward="9")]
        self.assertEqual(self.os_of(halves=both), {"X": "Lead", "Y": "Ladder"})
        self.assertNotIn("s2", self.layer(halves=both).rows[0])         # drawn between two blocks: in neither

    def test_half_rows_that_do_not_fit_stop(self):
        row = HalfGift(2, 1, "7", "OS 7b", toward="9")
        for rows, message in (
                ([row._replace(toward="")], "2 crossover half labelled 7 is drawn"),
                ([row._replace(toward="11")], "no crossover half labelled 7 has its leg A track running to Switch 11"),
                ([row, row._replace(line=3)], r"line 3 \(level 1\): that half is given its block on line 2 too")):
            with self.subTest(message=message):
                self.stops(message, halves=rows)

    def test_a_split_track_is_two_blocks_half_1_at_the_lower_switch(self):
        self.assertEqual(self.layer().rows[0]["s6"], ["Track 9-11"])
        lay = self.layer(splits=[self.SPLIT])
        self.assertEqual((lay.rows[0]["s6"], lay.rows[0]["s7"]), (["Track 9-11 1"], ["Track 9-11 2"]))

    def test_a_track_of_two_names_must_be_split(self):
        names = {(0, "s6"): "K-2", (0, "s7"): "K-1"}
        self.stops(r"Track 9-11 carries names \['K-1', 'K-2'\] but is one block", names=names)
        self.assertLessEqual({"Track K-1", "Track K-2"}, set(self.layer(names=names, splits=[self.SPLIT]).tracks))

    def test_splits_that_do_not_fit_stop(self):
        self.stops("Track 9-11 is already split on line 8", splits=[self.SPLIT, self.SPLIT._replace(line=9)])
        self.stops(r"Track 7-9 is drawn as 1 track\(s\)", splits=[Split(8, 1, ("7", "9"))])
        self.stops("Track 9-11 is split in halves and given to OS blocks", splits=[self.SPLIT],
                   tracks=[TrackGift(2, 1, ("9", "11"), "OS 9")])
        band = made()
        band["strands"]["s7"]["edge"] = "e7"
        with self.assertRaisesRegex(SchematicError, r"list.csv: e6 \(Track 9-11\) is not a track folded"):
            block_layer.loop_halves(band, {"e6": "Track 9-11"}, "list.csv")
        two = [dict(t, name="Track 9-11", trial=["Track e6", "Track e7"]) for t in self.found]
        with self.assertRaisesRegex(SchematicError, "drawn on Track e6, Track e7"):
            split_edges(two, self.levels, Overrides("list.csv", splits=[self.SPLIT]))


if __name__ == "__main__":
    unittest.main()
