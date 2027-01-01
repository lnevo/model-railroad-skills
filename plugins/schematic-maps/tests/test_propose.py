"""The proposed main line and interlockings (schematic.propose), on the example railroad and on small made-up plans."""
import json
import tempfile
import unittest
from pathlib import Path

import helpers
from schematic import cli, propose, sheet
from schematic.core import SchematicError

TRAIN = 150.0
# A main from West to East with a passing track between 1 and 3 that is shorter than it, and a yard at 9 off the siding.
PASSING = [("West", "1A", 300, 1), ("1B", "3B", 260, 1), ("1C", "9A", 100, 0), ("9B", "3C", 120, 0),
           ("9C", "Yard", 90, 0), ("3A", "East", 300, 1)]


def plan(tracks):
    """A plan graph of `tracks` [(one end, the other, cm, main)]: "1A" is leg A of switch 1, any other end its name."""
    nodes, edges = {}, []
    for i, (a, b, cm, main) in enumerate(tracks):
        legs, names = [], []
        for end in (a, b):
            switch = end[0].isdigit()
            n, port = (end[:-1], end[-1]) if switch else (end, "E")
            nodes.setdefault(n, dict(kind="switch", label=n, hand=1, xy=[int(n) * 10.0, 0.0]) if switch else
                             dict(kind="end", sub="bumper", label="", xy=[0.0 if n == "West" else 999.0, 0.0]))
            legs.append((n, port))
            names += [] if switch else [n]
        (u, up), (v, vp) = legs
        edges.append(dict(id=f"e{i}", u=u, up=up, v=v, vp=vp, names=names, cm=float(cm), link=False, main=bool(main),
                          hidden=False))
    return dict(nodes=nodes, edges=edges)


def proposed(tracks, ends=(), **given):
    return propose.propose(plan(tracks), dict(sheet.DEFAULTS, **given), TRAIN, ends)


class MainLine(unittest.TestCase):
    ROUTE = [["West", "1", "direct"], ["1", "3", "direct"], ["3", "East", "direct"]]

    def test_the_marked_track_is_listed_in_running_order_from_the_west(self):
        self.assertEqual(proposed(PASSING[::-1]).main_route, self.ROUTE)

    def test_between_two_ends_it_runs_straight_through_its_switches_past_a_shorter_siding(self):
        bare = [(a, b, cm, 0) for a, b, cm, _main in PASSING]
        self.assertEqual(proposed(bare, ("West", "East")).main_route, self.ROUTE)

    def test_it_takes_no_way_a_train_cannot_run(self):
        with self.assertRaisesRegex(SchematicError, "no train can run from Yard to East without turning back"):
            proposed([("West", "1A", 300, 0), ("1B", "Yard", 90, 0), ("1C", "East", 90, 0)], ("Yard", "East"))

    def test_nothing_marked_and_no_ends_stops(self):
        with self.assertRaisesRegex(SchematicError, "marks no track as main; name the main line's two ends"):
            proposed([(a, b, cm, 0) for a, b, cm, _main in PASSING])


class Interlockings(unittest.TestCase):
    def groups(self, *tracks):
        return proposed(tracks).interlockings

    def test_a_track_that_holds_a_train_parts_two(self):
        for cm, other in ((150, "Interlocking 1"), (151, "Interlocking 3")):
            with self.subTest(cm=cm):
                self.assertEqual(self.groups(("West", "1A", 300, 1), ("1B", "3B", cm, 1), ("3A", "East", 300, 1)),
                                 {"1": "Interlocking 1", "3": other})

    def test_a_switch_off_the_main_is_in_one_only_between_two_on_it(self):
        main = [("West", "1A", 300, 1), ("1B", "3B", 400, 1), ("3A", "East", 300, 1), ("7B", "Yard", 90, 0)]
        self.assertEqual(self.groups(*main, ("1C", "7A", 30, 0), ("7C", "3C", 30, 0)),
                         dict.fromkeys("137", "Interlocking 1"))
        self.assertEqual(self.groups(*main, ("1C", "7A", 30, 0), ("7C", "3C", 130, 0)),
                         {"1": "Interlocking 1", "3": "Interlocking 3"})


class Example(unittest.TestCase):
    def test_the_command_writes_what_the_owner_can_correct_and_pass_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            graph, out = folder / "graph.json", folder / "proposed.json"
            overrides = folder / "example.plan_overrides.json"
            graph.write_text(json.dumps(helpers.graph()))
            facts = json.loads((helpers.folder() / overrides.name).read_text())
            route, _ = facts.pop("main_route"), facts.pop("interlockings")
            overrides.write_text(json.dumps(facts))
            run = ["propose", str(graph), "example", str(out), "--data", tmp, "--train-cm", "100"]
            self.assertEqual(cli.run([*run, "--ends", "Summit", "22"]), 0)
            got = json.loads(out.read_text())
            self.assertEqual(got["interlockings"], {
                "1": "Interlocking 1", "2": "Interlocking 2", "21": "Interlocking 21", "22": "Interlocking 22",
                **dict.fromkeys("3468", "Interlocking 3")})
            got["interlockings"] = {"1": "West", "2": "West"}
            got["main_route"] = route
            overrides.write_text(json.dumps(facts | got))
            self.assertEqual(cli.run(run), 0)
            self.assertEqual(json.loads(out.read_text()), got)

    def test_bad_corrections_stop(self):
        for given, message in (({"77": "West"}, "names switch 77, which the plan does not have"),
                               ({"1": ""}, "an object of switch number to the name")):
            with self.subTest(given=given), self.assertRaisesRegex(SchematicError, message):
                proposed(PASSING, interlockings=given)
        with self.assertRaisesRegex(SchematicError, "two ends are given too; use one"):
            proposed(PASSING, ("West", "East"), main_route=MainLine.ROUTE)


if __name__ == "__main__":
    unittest.main()
