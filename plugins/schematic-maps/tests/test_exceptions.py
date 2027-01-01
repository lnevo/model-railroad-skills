"""The owner's exceptions in the plan overrides (schematic.exceptions), in the tables and CATS bindings of the example."""
import json
import unittest
import unittest.mock
from pathlib import Path
from tempfile import TemporaryDirectory

import helpers
from schematic import cats, cats_tables, sheet, tables
from schematic.core import SchematicError
from test_tables import facts, plan


def read(*rows):
    """The example's plan with `rows` for its exceptions."""
    opts = sheet.options("example", helpers.data_with_signals(), preferences=False)
    given = {"exceptions": [{"reason": "a test", **r} for r in rows]}
    with unittest.mock.patch.object(sheet, "options", return_value=opts | given), \
            unittest.mock.patch.object(sheet, "build", return_value=helpers.build()):
        return tables.read_plan(helpers.graph(), "example", helpers.data_with_signals())


def home(got):
    return {m["name"]: m["kind"] for m in got.masts["home"]}


class Exceptions(unittest.TestCase):
    def changed(self, *rows):
        """{block: cm} that `rows` change (None: gone), once both panels are drawn with every block bound."""
        got, given = read(*rows), facts()._replace(sensors={})
        root = tables.tables(got, given)[0]
        bound = cats_tables.bindings(root, got.drawing, got.masts, given.system)[0]
        desk = cats.panel(got.drawing.bands, scale=1, bindings=bound)
        self.assertEqual(cats.faults(desk, None), [])
        self.assertLessEqual(set(got.blocks), set(desk.names.values()))
        was = plan().blocks
        return {b: got.blocks.get(b) for b in was | got.blocks if got.blocks.get(b) != was.get(b)}

    def test_a_track_or_a_piece_of_it_is_given_to_a_switch_s_block(self):
        self.assertEqual(self.changed({"give": "Track 4-8", "to": "OS 4"}), {"Track 4-8": None, "OS 4": 76.0})
        self.assertEqual(self.changed({"give": "Track 1-2", "to": "OS 1", "cm": 40}), {"OS 1": 40, "Track 1-2": 96.0})
        self.assertEqual(self.changed({"give": "Track 1-2", "to": "OS 1"}, {"give": "Track 1-2", "to": "OS 2"}),
                         {"OS 1": 68.0, "OS 2": 68.0, "Track 1-2": None})

    def test_masts_are_left_out_added_and_raised(self):
        was = home(plan())
        self.assertEqual(was.keys() ^ home(read({"no_mast": "Mast 7LB"})).keys(), {"7LA", "7LB", "7L"})
        self.assertEqual(was.keys() ^ home(read({"no_mast": "Mast 6LA"}, {"no_mast": "Mast 6LB"})).keys(), {"6LA", "6LB"})
        self.assertEqual(home(read({"exit_dwarf": "Track 21 Spur"}))["22LB"], "one-low")
        self.assertEqual((was["6LA"], home(read({"running": "Track 5 Loop"}))["6LA"]), ("one-low", "one-searchlight"))

    def test_a_mast_takes_over_the_facing_points_of_one_left_out(self):
        for names, want in ((["Mast 5LA"], {"22L": "two-searchlight"}),
                            (["Mast 5LB"], {"6LA": "two-low", "6LB": "two-low"}),
                            (["Mast 5LA", "Mast 5LB"], {"22L": "two-searchlight", "6LA": "two-low", "6LB": "two-low"})):
            with self.subTest(names):
                was, got = home(plan()), home(read(*({"no_mast": n} for n in names)))
                self.assertEqual({n: k for n, k in got.items() if was.get(n, k) != k}, want)

    def test_a_block_takes_one_track_with_a_buffer_stop(self):
        one, two = ({"give": f"Track 13 Spur {i}", "to": "OS 13"} for i in (1, 2))
        self.assertIn("Bumper OS 13", [m["name"] for m in read(one).masts["virtual"]])
        with self.assertRaisesRegex(SchematicError, r'line 1 \("give": "Track 13 Spur 1"\) and line 2 \("give": "Track '
                                                    r'13 Spur 2"\): .* OS 13 can take only one .*: give only one'):
            read(one, two)

    def test_a_folded_track_is_split_at_its_turnback(self):
        nodes, edge = helpers.graph()["nodes"].values(), helpers.graph()["edges"][0]
        switch = next(d for d in nodes if d["kind"] not in ("end", "dx"))
        ways = (("1", "B", "2", "B", 150.0, True), ("1", "C", "2", "C", 150.0, False), ("2", "A", "1", "A", 400.0, True))
        oval = {"nodes": {n: dict(switch, label=n) for n in "12"},
                "edges": [dict(edge, id=f"e{i}", u=u, up=up, v=v, vp=vp, cm=cm, main=main, link=False, names=[])
                          for i, (u, up, v, vp, cm, main) in enumerate(ways)]}
        with TemporaryDirectory() as folder:
            (Path(folder) / "oval.plan_overrides.json").write_text(json.dumps(
                {"_layer": 1, "train_cm": 500, "exceptions": [{"split": "Track 1-2 1", "reason": "two detectors"}]}))
            blocks = tables.read_plan(oval, "oval", folder).blocks
        self.assertEqual((blocks["Track 1-2 1 1"], blocks["Track 1-2 1 2"], "Track 1-2 1" in blocks), (200.0, 200.0, False))

    def test_a_row_that_does_not_fit_is_named(self):
        for message, row in (
                (r'line 1 \("split": "Track 9"\): the plan has no such track \(it has .*Track 1-2,', {"split": "Track 9"}),
                (r'line 1 \("split": "Track 1-2"\): only a track drawn with one turnback', {"split": "Track 1-2"}),
                ("a balloon loop is two blocks without a row", {"split": "Track 5 Loop"}),
                ("drawn in two pieces", {"give": "Track Summit", "to": "OS 1"}),
                (r"OS 5 is the block of no switch at its ends \(1, 2\)", {"give": "Track 1-2", "to": "OS 5", "cm": 9}),
                ("line 1: Track 1-2 is given OS 5", {"give": "Track 1-2", "to": "OS 5"}),
                (r'line 1 \("no_mast": "Mast 9"\): the plan has no such home mast \(.*Mast 2R,', {"no_mast": "Mast 9"}),
                ("Mast 6LB is at Switch 5 on Track 5 Loop too", {"no_mast": "Mast 6LA"}),
                ("line 1 .*Track 1-2 is no spur", {"exit_dwarf": "Track 1-2"}),
                ("line 1: a split row needs 'reason'", {"split": "Track 1-2", "reason": ""}),
                ("line 1: a give row needs 'to'", {"give": "Track 1-2"}),
                ("line 1: cm is no key of a split row", {"split": "Track 1-2", "cm": 4}),
                ("line 1: .* is not an object with one of split, give", {"block": "Track 1-2"})):
            with self.subTest(message), self.assertRaisesRegex(SchematicError, message):
                read(row)


if __name__ == "__main__":
    unittest.main()
