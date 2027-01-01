"""Which way every switch faces (schematic.direction_breaks), on the example's plan."""
import unittest

import helpers  # noqa: F401  the plugin on the module path
import signal_plan
from schematic import direction_breaks
from schematic.core import SchematicError


class DirectionBreaks(unittest.TestCase):
    def setUp(self):
        self.g, self.opts = signal_plan.prepared()

    def solve(self, *breaks, **opts):
        return direction_breaks.solve(self.g, {**self.opts, **opts}, breaks, "list.csv")

    def stops(self, message, *breaks, **opts):
        with self.assertRaisesRegex(SchematicError, message):
            self.solve(*breaks, **opts)

    def test_every_switch_faces_the_main_routes_way(self):
        west_facing = {"S3", "NEW:8"}           # points to the east
        rail = self.solve(signal_plan.LOOP)
        self.assertEqual({n for n, way in rail.items() if way == -1}, west_facing)
        self.assertEqual(len(rail), 12)
        self.assertEqual(self.solve(("5C", "5B")), rail)

    def test_with_no_main_route_the_west_end_sets_the_way(self):
        rail = self.solve(signal_plan.LOOP)
        self.assertEqual(self.solve(signal_plan.LOOP, main_route=None, left_end="Engine Spur"), rail)
        turned = self.solve(signal_plan.LOOP, main_route=None, left_end="Spur")
        self.assertEqual(turned, {n: -way for n, way in rail.items()})
        self.stops("list.csv: switches .* have no direction: no main route reaches them", signal_plan.LOOP,
                   main_route=None)

    def test_breaks_that_do_not_fit_stop(self):
        self.stops("a loop of the plan has no direction with the breaks none")
        self.stops("list.csv: 1C-99A names no track between two switches", signal_plan.LOOP, ("1C", "99A"))
        self.stops(r"disagree on the direction at \[", signal_plan.LOOP, ("4B", "21A"))

    def test_a_loop_of_two_more_switches_takes_its_break_on_any_track(self):
        """A main from West into a loop that has Switches 3 and 4 in it. A guessed route runs on round the loop."""
        nodes = {n: dict(kind="switch", label=n, xy=(0.0, 0.0)) for n in "1234"}
        nodes |= {n: dict(kind="end", label="", xy=(0.0, 0.0)) for n in "WXYZ"}
        legs = (("W", "E", "1", "A"), ("1", "B", "2", "A"), ("1", "C", "X", "E"), ("2", "B", "3", "A"),
                ("3", "B", "4", "B"), ("4", "A", "2", "C"), ("3", "C", "Y", "E"), ("4", "C", "Z", "E"))
        g = {"nodes": nodes, "edges": [dict(id=f"e{i}", u=u, up=up, v=v, vp=vp, cm=200, link=False, main=v not in "XYZ",
                                            names=["West"] if u == "W" else []) for i, (u, up, v, vp) in enumerate(legs)]}
        round_it = [["1", "2"], ["2", "3"], ["3", "4"], ["4", "2"]]
        stops = 0
        for cut in (("2B", "3A"), ("3B", "4B"), ("2C", "4A")):
            with self.subTest(cut):
                given = direction_breaks.solve(g, {"main_route": [["1", "2"]]}, [cut], "list.csv")
                west = direction_breaks.solve(g, {"main_route": round_it, "left_end": "West"}, [cut], "list.csv", True)
                self.assertEqual((given["1"], given["2"], west), (1, 1, given))
                try:                        # never a direction other than the right one
                    self.assertEqual(direction_breaks.solve(g, {"main_route": round_it}, [cut], "list.csv", True), given)
                except SchematicError as e:
                    self.assertIn("give left_end", str(e))
                    stops += 1
        self.assertEqual(stops, 2)

    def test_a_drawn_switch_the_plan_does_not_have_stops(self):
        title, band, _o = signal_plan.drawn().bands[0]
        with self.assertRaisesRegex(SchematicError, r"Upper level: switches \['U2'\] are drawn but not in the plan"):
            direction_breaks.band_rail(title, band, {"U1": 1})


if __name__ == "__main__":
    unittest.main()
