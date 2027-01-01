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
        """A main into a loop that has Switches 3 and 4 in it: the owner's route to Switch 2, and a guessed one that runs on
        round the loop."""
        kinds = {"S1": "switch", "S2": "switch", "S3": "switch", "S4": "switch", "W": "end", "X": "end", "Y": "end", "Z": "end"}
        nodes = {n: dict(kind=k, label=n[1:] if k == "switch" else "", xy=(0.0, 0.0)) for n, k in kinds.items()}
        legs = (("W", "E", "S1", "A"), ("S1", "B", "S2", "A"), ("S1", "C", "X", "E"), ("S2", "B", "S3", "A"),
                ("S3", "B", "S4", "B"), ("S4", "A", "S2", "C"), ("S3", "C", "Y", "E"), ("S4", "C", "Z", "E"))
        g = {"nodes": nodes, "edges": [dict(id=f"e{i}", u=u, up=up, v=v, vp=vp, cm=200, names=[], link=False,
                                            main=v not in "XYZ") for i, (u, up, v, vp) in enumerate(legs)]}
        for cut in (("2B", "3A"), ("3B", "4B"), ("2C", "4A")):
            for route, guessed in (([["1", "2"]], False), ([["1", "2"], ["2", "3"], ["3", "4"], ["4", "2"]], True)):
                with self.subTest(cut=cut, guessed=guessed):
                    rail = direction_breaks.solve(g, {"main_route": route}, [cut], "list.csv", guessed)
                    self.assertEqual((rail["S1"], rail["S2"]), (1, 1))

    def test_a_drawn_switch_the_plan_does_not_have_stops(self):
        title, band, _o = signal_plan.drawn().bands[0]
        with self.assertRaisesRegex(SchematicError, r"Upper level: switches \['U2'\] are drawn but not in the plan"):
            direction_breaks.band_rail(title, band, {"U1": 1})


if __name__ == "__main__":
    unittest.main()
