"""Routes from a switch leg (schematic.mast_routes) on a small made-up band."""
import unittest

import helpers  # noqa: F401  the plugin on the module path
from schematic import mast_routes
from schematic.core import SchematicError

LONG = 150.0


def made_band(inner_cm=20.0):
    """Bumper X - (A) switch 1 (B) - (A) switch 3, with switch 1's C leg and switch 3's B and C legs to bumpers."""
    nodes = {k: dict(kind="end", sub="bumper", ins={}, outs={}) for k in "XWYZ"}
    nodes["S1"] = dict(kind="switch", label="1", ins={}, outs={})
    nodes["S3"] = dict(kind="switch", label="3", ins={}, outs={})
    strands = {}
    for sid, (a, pa), (b, pb), cm in (
            ("e0", ("X", "E"), ("S1", "A"), 200.0), ("e1", ("S1", "B"), ("S3", "A"), inner_cm),
            ("e2", ("S1", "C"), ("W", "E"), 200.0), ("e3", ("S3", "B"), ("Y", "E"), 200.0),
            ("e4", ("S3", "C"), ("Z", "E"), 200.0)):
        strands[sid] = dict(src=(a, pa), dst=(b, pb), cm=cm)
        nodes[a]["outs"][pa] = sid
        nodes[b]["ins"][pb] = sid
    return dict(nodes=nodes, strands=strands)


def turned_back(band, cm):
    """Switch 1's C leg runs to a turnback and on round to switch 3's C leg."""
    band["nodes"]["T"] = dict(kind="turnL", ins={0: "e2"}, outs={1: "e4"})
    band["strands"]["e2"] = dict(src=("S1", "C"), dst=("T", 0), cm=cm)
    band["strands"]["e4"] = dict(src=("T", 1), dst=("S3", "C"), cm=cm)
    return band


def joined_band(b):
    """(the bands, the joined connectors): `b`'s end Z goes on to L on the upper band, then (A) switch 5 (B) and V."""
    other = dict(nodes={"L": dict(kind="end", sub="link", ins={}, outs={"E": "f0"}),
                        "S5": dict(kind="switch", label="5", ins={"A": "f0"}, outs={"B": "f1"}),
                        "V": dict(kind="end", sub="bumper", ins={"E": "f1"}, outs={})},
                 strands={"f0": dict(src=("L", "E"), dst=("S5", "A"), cm=50.0),
                          "f1": dict(src=("S5", "B"), dst=("V", "E"), cm=50.0)})
    return [("Main level", b, {}), ("Upper level", other, {})], {(0, "Z"): (1, "L"), (1, "L"): (0, "Z")}


class FacingOnRoute(unittest.TestCase):
    """The facing points a home mast's routes meet inside its interlocking."""

    def test_routes_through_the_interlocking(self):
        one, facing = {"1": "West", "3": "West"}, mast_routes.facing_on_route
        self.assertEqual(facing(made_band(), "S1", "A", one, LONG), ["1", "3"])
        self.assertEqual(facing(made_band(), "S3", "B", one, LONG), [])     # trailing all the way
        self.assertEqual(facing(made_band(), "S1", "A", {"1": "West", "3": "East"}, LONG), ["1"])
        self.assertEqual(facing(made_band(LONG + 1), "S1", "A", one, LONG), ["1"])      # its own signals
        # from 3's points side round the turnback to 1, trailing there
        self.assertEqual(facing(turned_back(made_band(), 20.0), "S3", "A", one, LONG), ["3"])

    def test_a_double_crossover_is_facing_from_any_leg(self):
        b = made_band()
        b["nodes"]["S3"]["kind"] = "dx"
        self.assertEqual(mast_routes.facing_on_route(b, "S3", "B", {"3": "East"}, LONG), ["3"])


class RouteEnds(unittest.TestCase):
    """The buffer stops a train that enters switch 1 or 3 reaches before any other mast."""

    @staticmethod
    def ends(b, node, leg, *posts):
        got = mast_routes.route_ends([("Main level", b, {})], (0, node, leg), {0: {(node, leg), *posts}}, {})
        return {n for _band, n in got}

    def test_every_route_runs_to_its_buffer_stop(self):
        self.assertEqual(self.ends(made_band(), "S1", "A"), {"W", "Y", "Z"})

    def test_a_route_stops_at_a_mast_that_faces_the_train(self):
        b = made_band()
        self.assertEqual(self.ends(b, "S1", "A", ("S3", "B")), {"W", "Y", "Z"})     # faces a train coming back
        self.assertEqual(self.ends(b, "S1", "A", ("S3", "A")), {"W"})
        b["nodes"]["W"]["sub"] = "open"
        self.assertEqual(self.ends(b, "S1", "A", ("S3", "A")), set())

    def test_a_joined_connector_is_followed_to_the_other_band(self):
        b = made_band()
        b["nodes"]["Z"]["sub"] = "link"
        bands, joined = joined_band(b)
        for upper, want in ((set(), {(0, "W"), (0, "Y"), (1, "V")}), ({("S5", "A")}, {(0, "W"), (0, "Y")})):
            self.assertEqual(mast_routes.route_ends(bands, (0, "S1", "A"), {0: {("S1", "A")}, 1: upper}, joined), want)

    def test_the_legs_a_route_enters_by_go_on_past_a_paired_helix(self):
        b = made_band()
        b["nodes"]["Z"]["sub"] = "helix"
        bands, joined = joined_band(b)
        bands[1][1]["nodes"]["L"]["sub"] = "helix"
        start, near, far = (0, "S1", "A"), (0, "S3", "A"), (1, "S5", "A")
        for posts, pairs, want in (({}, joined, {start, near, far}), ({1: {("S5", "A")}}, joined, {start, near}),
                                   ({}, {}, {start, near})):
            self.assertEqual(mast_routes.legs_passed(bands, start, posts, pairs), want)

    def test_a_turnback_is_followed(self):
        b = turned_back(made_band(), 100.0)
        self.assertEqual(self.ends(b, "S1", "A", ("S3", "A")), {"X"})
        b["nodes"]["T"]["outs"] = {}
        with self.assertRaisesRegex(SchematicError, "turnback T on Main level has 1 tracks, not two"):
            self.ends(b, "S1", "A")


class Approach(unittest.TestCase):
    """Whether a train can come along the main to the mast at switch 1's leg B, past switch 3, with no signal first."""

    def unsignalled(self, b, main, posts=(), ahead=(), start=("S1", "B"), bands=None, joined=None):
        for sid, s in b["strands"].items():
            s["main"] = sid in main
        bands = bands or [("Main level", b, {})]
        posts = {bi: {start, *posts} for bi in range(len(bands))}
        return mast_routes.approach_unsignalled(bands, (0, *start), posts, {0: set(ahead)}, joined or {})

    def test_a_main_from_off_the_drawing_needs_a_signal_before_the_mast(self):
        b, main = made_band(), ("e0", "e1", "e3")
        b["nodes"]["Y"]["sub"] = "open"
        self.assertTrue(self.unsignalled(b, main))
        self.assertFalse(self.unsignalled(b, main, posts=[("S3", "B")]))
        self.assertFalse(self.unsignalled(b, main, ahead=[("S1", "B")]))        # an intermediate on the way
        self.assertTrue(self.unsignalled(b, main, posts=[("S3", "C"), ("S3", "A")]))

    def test_leaving_a_yard_or_station_needs_none(self):
        b = made_band()
        self.assertFalse(self.unsignalled(b, ("e0", "e1", "e3")))               # the main starts at a buffer stop
        b["nodes"]["Y"]["sub"] = b["nodes"]["Z"]["sub"] = "open"
        self.assertFalse(self.unsignalled(b, ("e0", "e1")))                     # and here at switch 3

    def test_a_main_that_comes_round_to_the_same_mast_has_no_signal_before_it(self):
        b = turned_back(made_band(), 100.0)
        self.assertFalse(self.unsignalled(b, ("e0", "e1", "e2", "e4"), start=("S3", "C")))
        b["strands"]["e0"] = dict(src=("S3", "B"), dst=("S1", "A"), cm=200.0)
        b["nodes"]["S3"]["ins"]["B"] = "e0"
        self.assertTrue(self.unsignalled(b, ("e0", "e1"), start=("S1", "A")))

    def test_a_paired_helix_is_followed_to_its_level(self):
        b = made_band()
        b["nodes"]["Z"]["sub"] = "helix"
        bands, joined = joined_band(b)
        bands[1][1]["nodes"]["L"]["sub"] = "helix"
        bands[1][1]["strands"]["f0"]["main"] = bands[1][1]["strands"]["f1"]["main"] = True
        main = ("e1", "e4")
        self.assertTrue(self.unsignalled(b, main))                              # not paired: off the drawing
        self.assertFalse(self.unsignalled(b, main, bands=bands, joined=joined))
        bands[1][1]["nodes"]["V"]["sub"] = "open"
        self.assertTrue(self.unsignalled(b, main, bands=bands, joined=joined))
        self.assertFalse(self.unsignalled(b, main, posts=[("S5", "B")], bands=bands, joined=joined))


if __name__ == "__main__":
    unittest.main()
