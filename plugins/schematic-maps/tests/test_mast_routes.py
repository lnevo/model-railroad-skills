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


class ReachesSignal(unittest.TestCase):
    """Whether a route a mast governs reaches another signal."""

    @staticmethod
    def reaches(b, node, leg, *posts):
        return mast_routes.reaches_signal([("Main level", b, {})], (0, node, leg), {0: {(node, leg), *posts}}, {})

    def test_bumpers_reach_no_signal(self):
        bands = [("Main level", made_band(), {})]
        self.assertEqual(mast_routes.route_ends(bands, (0, "S1", "A"), {0: {("S1", "A")}}, {}),
                         (False, {(0, "W"), (0, "Y"), (0, "Z")}))

    def test_a_mast_facing_the_train_is_a_signal(self):
        b = made_band()
        self.assertFalse(self.reaches(b, "S1", "A", ("S3", "B")))   # it faces a train coming back from 3's B leg
        self.assertTrue(self.reaches(b, "S3", "B", ("S1", "B")))

    def test_ends_that_run_on_reach_a_signal_and_others_do_not(self):
        b = made_band()
        for sub, want in (("helix", True), ("open", True), ("bumper", False), ("link", False)):
            with self.subTest(end=sub):
                b["nodes"]["Z"]["sub"] = sub
                self.assertEqual(self.reaches(b, "S1", "A"), want)

    def test_a_joined_connector_is_followed_to_the_other_band(self):
        b = made_band()
        b["nodes"]["Z"]["sub"] = "link"
        other = dict(nodes={"L": dict(kind="end", sub="link", ins={}, outs={"E": "f0"}),
                            "S5": dict(kind="switch", label="5", ins={"A": "f0"}, outs={})},
                     strands={"f0": dict(src=("L", "E"), dst=("S5", "A"), cm=50.0)})
        bands, joined = [("Main level", b, {}), ("Upper level", other, {})], {(0, "Z"): (1, "L"), (1, "L"): (0, "Z")}
        for upper, want in (({("S5", "A")}, True), (set(), False)):
            self.assertEqual(
                mast_routes.reaches_signal(bands, (0, "S1", "A"), {0: {("S1", "A")}, 1: upper}, joined), want)

    def test_a_turnback_is_followed(self):
        b = turned_back(made_band(), 100.0)
        self.assertTrue(self.reaches(b, "S1", "A", ("S3", "C")))
        b["nodes"]["T"]["outs"] = {}
        with self.assertRaisesRegex(SchematicError, "turnback T on Main level has 1 tracks, not two"):
            self.reaches(b, "S1", "A")


if __name__ == "__main__":
    unittest.main()
