"""The tracks of a solved sheet (schematic.plan_tracks) on small made-up bands and on the example's sheet."""
import unittest

import helpers
from schematic import le, plan_tracks
from schematic.core import SchematicError


def strand(src, dst):
    return dict(src=src, dst=dst)


# end - switch 7A - (C to C) - switch 7B; 7A's B leg runs through a turnback to an end bumper
BAND = {
    "nodes": {"end1": {"kind": "end"}, "end2": {"kind": "end"}, "tb": {"kind": "turnR"},
              "sw1": {"kind": "switch", "label": "7A"}, "sw2": {"kind": "switch", "label": "7B"}},
    "strands": {"s1": strand(("end1", "A"), ("sw1", "A")), "s2": strand(("sw1", "C"), ("sw2", "C")),
                "s3": strand(("sw1", "B"), ("tb", "A")), "s4": strand(("tb", "B"), ("end2", "A"))},
}


class Runs(unittest.TestCase):
    def test_a_track_through_a_turnback_is_one_run(self):
        runs = plan_tracks.runs(BAND)
        self.assertIn((("sw1", "B"), [("s3", False), ("s4", False)], ("end2", "A")), runs)
        self.assertIn((("end1", "A"), [("s1", False)], ("sw1", "A")), runs)
        self.assertEqual(sorted(s for _a, chain, _b in runs for s, _r in chain), ["s1", "s2", "s3", "s4"])

    def test_tracks_drawn_away_from_a_turnback_are_one_run(self):
        band = {"nodes": {"S": {"kind": "switch"}, "T": {"kind": "switch"}, "tb": {"kind": "turnL"}},
                "strands": {"a": strand(("tb", 0), ("S", "A")), "b": strand(("tb", 1), ("T", "C"))}}
        self.assertIn(plan_tracks.runs(band), ([(("S", "A"), [("a", True), ("b", False)], ("T", "C"))],
                                               [(("T", "C"), [("b", True), ("a", False)], ("S", "A"))]))

    def test_skipped_tracks_start_no_run(self):
        runs = plan_tracks.runs(BAND, skip={"s2"})
        self.assertNotIn("s2", [s for _a, chain, _b in runs for s, _r in chain])

    def test_a_turnback_only_one_track_reaches_stops(self):
        band = {"nodes": {"tb": {"kind": "turnR"}, "e": {"kind": "end"}},
                "strands": {"s1": strand(("tb", "A"), ("e", "A"))}}
        with self.assertRaisesRegex(SchematicError, "turnback tb: only track s1 reaches it"):
            plan_tracks.runs(band)

    def test_a_closed_loop_of_turnbacks_stops(self):
        band = {"nodes": {"t1": {"kind": "turnR"}, "t2": {"kind": "turnL"}},
                "strands": {"s1": strand(("t1", "A"), ("t2", "A")), "s2": strand(("t2", "B"), ("t1", "B"))}}
        with self.assertRaisesRegex(SchematicError, "closed loop of turnbacks"):
            plan_tracks.runs(band)


class ExampleTracks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bands = helpers.build().bands
        cls.joined = le.partners(cls.bands)
        cls.levels = {title: i for i, (title, _b, _o) in enumerate(cls.bands, 1)}

    def tracks(self, tags):
        found = plan_tracks.tracks(self.bands, self.joined, tags, self.levels)
        plan_tracks.track_names(found)
        return {t["name"]: t for t in found}

    def test_every_track_once_by_its_ends(self):
        got = self.tracks({1: "H1", 2: "H2"})
        self.assertEqual(sorted(got), [
            "Track 1-11", "Track 1-2", "Track 1-H2", "Track 11 Spur", "Track 11-12", "Track 12 Spur", "Track 12-13",
            "Track 13 Spur 1", "Track 13 Spur 2", "Track 2-6 1", "Track 2-6 2", "Track 21 Spur", "Track 21-22",
            "Track 22 Spur", "Track 22-H1", "Track 3-6 1", "Track 3-6 2", "Track 3-8", "Track 4-21", "Track 4-5",
            "Track 4-8", "Track 5 Loop", "Track 8 Spur"])
        self.assertTrue(got["Track 5 Loop"]["loop"])
        over = got["Track 4-21"]                # cut by the connectors between the two levels
        self.assertEqual((over["plan_ends"], over["trial"]), (("21A", "4B"), ["Track e10"]))
        self.assertEqual(over["cm"], 196.0)     # both pieces
        ends = plan_tracks.leg_ends(got.values())
        upper, lower = (next(i for i, (_t, b, _o) in enumerate(self.bands) if n in b["nodes"]) for n in ("U1", "S4"))
        self.assertEqual((ends[(upper, "U1", "A")], ends[(lower, "S4", "B")]),
                         ((over, ("sw", "4")), (over, ("sw", "21"))))
        self.assertIs(plan_tracks.by_leg(got.values())[(lower, "S4", "B")], over)
        band, node = over["band"], next(n for n, _p in over["legs"] if n.startswith("LINK"))
        self.assertEqual(plan_tracks.end_label(self.bands, self.joined, band, node), "4")

    def test_a_helix_end_with_no_tag_stops(self):
        with self.assertRaisesRegex(SchematicError, "helix end on band 'Lower level', whose level has no helix tag"):
            self.tracks({1: "H1"})


class Ends(unittest.TestCase):
    def test_a_track_that_runs_off_the_drawing_does_not_end_at_a_bumper(self):
        for sub, want in (("open", "open"), ("cut", "open"), ("bumper", "bumper"), ("link", "bumper")):
            with self.subTest(sub=sub):
                band = dict(nodes={"E": dict(kind="end", sub=sub)}, strands={})
                self.assertEqual(plan_tracks.end_ref([("Yard", band, {})], {}, 0, "E", {}, {}), (want, None))


class Names(unittest.TestCase):
    def test_names_by_the_end_switches(self):
        sw, bump = (lambda n: ("sw", n)), ("bumper", None)
        # parallel tracks are numbered by their ends' plan legs, not by the drawn row
        found = [
            dict(ends=(sw("9"), sw("15")), row=1, plan_ends=("9C", "15A"), trial=["Track e2"]),
            dict(ends=(sw("15"), sw("9")), row=2, plan_ends=("15B", "9B"), trial=["Track e1"]),
            dict(ends=(sw("13"), bump), row=0, trial=["Track e3"]),
            dict(ends=(sw("7"), sw("7")), row=0, trial=["Track e4"]),
            dict(ends=(("helix", "H1"), sw("21")), row=0, trial=["Track e5"]),
        ]
        plan_tracks.track_names(found)
        self.assertEqual([t["name"] for t in found],
                         ["Track 9-15 2", "Track 9-15 1", "Track 13 Spur", "Track 7 Loop", "Track 21-H1"])
        self.assertEqual([plan_tracks.track_key(t) for t in found],
                         [("9", "15"), ("9", "15"), ("13", ""), ("7", "7"), ("21", "H1")])

    def test_a_track_with_no_switch_stops(self):
        with self.assertRaisesRegex(SchematicError, r"a track \(Track e1\) has no switch at either end"):
            plan_tracks.track_names([dict(ends=(("bumper", None), ("bumper", None)), trial=["Track e1"])])


class FindTrack(unittest.TestCase):
    """A hand list finds its track by the end switches, whichever way the track is drawn."""

    def test_by_its_end_switches_and_place_among_parallel_tracks(self):
        sw, bump = (lambda n: ("sw", n)), ("bumper", None)
        found = [dict(name=name, ends=ends, plan_ends=plan_ends, trial=["Track e1"]) for name, ends, plan_ends in (
            ("Two", (sw("17"), sw("11")), ("17B", "11C")), ("One", (sw("11"), sw("17")), ("11B", "17C")),
            ("Spur", (bump, sw("11")), ("end", "11A")), ("Up", (("helix", "H1"), sw("17")), ("helix", "17A")),
            ("Loop", (sw("7"), sw("7")), ("7B", "7C")))]
        find = plan_tracks.find_track
        self.assertEqual([find(found, ("11", "17"), 2)["name"], find(found, ("11", ""))["name"],
                          find(found, ("7", "7"))["name"], find(found, ("17", "H1"))["name"]],
                         ["Two", "Spur", "Loop", "Up"])
        for key, parallel, message in (
                (("11", "17"), None, r"2 tracks run Switch 11 to Switch 17 \(One, Two\): give parallel"),
                (("11", "17"), 3, "parallel 3 of Switch 11 to Switch 17, but 2 tracks run there"),
                (("11", "19"), None, r"no track runs Switch 11 to Switch 19 \(tracks at those switches: One, Spur, Two"),
                (("19", ""), None, r"no track runs Switch 19 spur \(tracks at those switches: none")):
            with self.subTest(key=key, parallel=parallel), self.assertRaisesRegex(SchematicError, message):
                find(found, key, parallel)


class Order(unittest.TestCase):
    """Two masts of one number and direction are lettered in the plan order of the tracks they face."""

    @staticmethod
    def t(*ends, trial="Track e1"):
        return dict(plan_ends=ends, trial=[trial])

    def test_a_track_end_sorts_by_number_half_letter_and_leg_then_any_other_end(self):
        keys = ["end", "15B", "13BA", "helix", "13AB", "9C", "9B"]
        self.assertEqual(sorted(keys, key=plan_tracks.end_order), ["9B", "9C", "13AB", "13BA", "15B", "end", "helix"])

    def test_the_lower_plan_end_first_whatever_the_leg(self):
        order = plan_tracks.letter_order
        self.assertLess(order(self.t("9B", "end"), 0, "B"), order(self.t("9C", "end", trial="Track e2"), 0, "C"))
        self.assertLess(order(self.t("3B", "11BB"), 0, "B"), order(self.t("3C", "7A"), 0, "C"))
        self.assertLess(order(self.t("17AB", "21BB"), 0, "B"), order(self.t("17BA", "19C"), 0, "A"))

    def test_a_balloon_loops_halves_by_half(self):
        loop = self.t("7B", "7C")
        self.assertLess(plan_tracks.letter_order(loop, 1, "B"), plan_tracks.letter_order(loop, 2, "C"))


if __name__ == "__main__":
    unittest.main()
