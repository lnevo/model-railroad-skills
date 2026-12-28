"""The `shorten` hint for a track that ends at a bumper, ["20", "bumper"]: a long lead drawn as a short spur. Small
made-up tracks only, and the example's sheet."""
import copy
import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers
from schematic import along, columns, label_check, layout, sheet
from schematic.core import SchematicError
from test_row_offset import branches, built, made_up, solve, where

LEAD = "1A-e0 300,1B-2A 600,1C-e1 900,2B-e2 300,2C-e3 900"      # a long lead off switch 1, another off switch 2


def named(g):
    """The graph with each track to an end named after it: the one to e1 is T1."""
    for e in g["edges"]:
        for n in (e["u"], e["v"]):
            if g["nodes"][n]["kind"] == "end":
                e["names"] = ["T" + n.lstrip("e")]
    return g


def lead():
    return named(made_up(LEAD))


def length(band, name):
    """(columns the track is drawn over, the least it can have)."""
    return next((band["x"][s["dst"][0]] - band["x"][s["src"][0]], band["need"][k][2])
                for k, s in band["strands"].items() if s["name"] == name)


class Short(unittest.TestCase):
    def test_a_long_lead_is_drawn_as_a_short_spur(self):
        base, out = solve(lead()), solve(lead(), shorten=[["1", "bumper", "T1"]])
        g = lead()
        next(e for e in g["edges"] if e["names"] == ["T1"])["cm"] = 30.0
        self.assertGreater(length(base, "T1")[0], length(out, "T1")[0])
        self.assertEqual(length(out, "T1"), length(solve(g), "T1"))         # as a short track is, its length in the plan kept
        self.assertEqual(next(s["cm"] for s in out["strands"].values() if s["name"] == "T1"), 900)
        self.assertEqual((out["R"], layout.check(out)), (base["R"], []))
        for name in ("T0", "T2", "T3"):
            self.assertEqual(length(out, name), length(base, name))

    def test_either_order_a_track_name_and_a_plain_number_say_the_same(self):
        want = where(solve(lead(), shorten=[["1", "bumper", "T1"]]))
        for hint in (["bumper", "1", "T1"], [1, "bumper", "T1"], ["1", "bumper", "t1"]):
            self.assertEqual(where(solve(lead(), shorten=[hint])), want)

    def test_only_the_listed_track_of_two_is_short(self):
        base, out = solve(lead()), solve(lead(), shorten=[["2", "bumper", "T3"]])
        self.assertLess(length(out, "T3")[0], length(base, "T3")[0])
        self.assertEqual(length(out, "T2"), length(base, "T2"))

    def test_random_bands_draw_the_track_at_its_least(self):
        r, shorter = random.Random(5), 0
        for _ in range(40):
            n = r.randint(1, 6)
            free, items = {str(k): list("ABC") for k in range(1, n + 1)}, []
            for k in range(2, n + 1):       # a tree of switches
                o = r.choice([m for m in free if int(m) < k and free[m]])
                items.append((o + free[o].pop(r.randrange(len(free[o]))), str(k) + free[str(k)].pop(r.randrange(3))))
            stubs = [(k + p, f"e{k}{p}") for k in free for p in free[k]]
            g = named(made_up(",".join(f"{a}-{b} {r.choice((30, 100, 400, 900))}" for a, b in items + stubs)))
            leg, end = r.choice(stubs)
            name = "T" + end[1:]
            base, out = solve(copy.deepcopy(g)), solve(copy.deepcopy(g), shorten=[[leg[0], "bumper", name]])
            self.assertEqual(*length(out, name))
            self.assertLessEqual(length(out, name)[0], length(base, name)[0])
            shorter += length(out, name)[0] < length(base, name)[0]
        self.assertGreater(shorter, 10)

    def test_long_names_on_stubs_side_by_side_keep_their_room(self):
        g = made_up("1A-e0 300,1B-2A 60,1C-e1 900,2B-e2 900,2C-e3 900")
        named(g)
        for e in g["edges"]:
            e["names"] = [n + " LONG STORAGE LEAD" for n in e["names"] if n != "T0"]
        hints = [["1", "bumper", "T1 LONG STORAGE LEAD"], ["2", "bumper", "T2 LONG STORAGE LEAD", "T3 LONG STORAGE LEAD"]]
        self.assertEqual(label_check.check(built(copy.deepcopy(g), {"shorten": hints}).svg())[0], [])
        cells = columns.name_cells(hints[0][2], sheet.DEFAULTS)
        self.assertGreaterEqual(length(solve(g, shorten=hints), hints[0][2])[0], cells)

    def test_without_a_bumper_hint_nothing_changes(self):
        self.assertEqual(built(lead(), {}).svg(), built(lead(), {"shorten": []}).svg())
        between = {"shorten": [["1", "2"]]}
        self.assertEqual(length(solve(lead(), **between), "T1"), length(solve(lead()), "T1"))


class WithSiblings(unittest.TestCase):
    def test_the_lead_stays_short_when_its_switch_slides_away_from_the_bumper(self):
        short = {"shorten": [["2", "bumper"]]}
        g = lambda: named(made_up("1A-e0 300,1B-2A 900,1C-e1 300,2B-e2 900,2C-3A 200,3B-e3 300,3C-e4 300"))
        base = solve(g(), **short)
        for by in (-3, 2, "left", {"columns": -1, "keep_width": False}):
            out = solve(g(), **short, column_offset={"2": by})
            self.assertEqual(length(out, "T2"), length(base, "T2"), by)
            self.assertEqual(layout.check(out), [])
        self.assertNotEqual(where(solve(g(), **short, column_offset={"2": -3}))["2"], where(base)["2"])
        self.assertGreater(*(length(solve(g(), **p, column_offset={"2": -3}), "T2")[0] for p in ({}, short)))

    def test_the_bumper_of_a_switch_that_is_pushed_follows_too(self):
        g = lambda: named(made_up("1B-2A 30,1C-3C 900,3A-4C 100,1A-5C 400,2C-6C 900,5B-7A 30,2B-e2B 900,3B-e3B 30,4A-e4A 900,"
                                  "4B-e4B 400,5A-e5A 100,6A-e6A 900,6B-e6B 30,7B-e7B 30,7C-e7C 30"))
        short = {"shorten": [["4", "bumper", "T4B"]]}
        base, out = solve(g(), **short), solve(g(), **short, column_offset={"3": 2})
        self.assertNotEqual(where(out)["4"], where(base)["4"])
        self.assertEqual(length(out, "T4B"), length(base, "T4B"))

    def test_keep_width_holds_a_bumper_at_the_edge_so_the_lead_grows(self):
        g = lambda: named(made_up("1A-e0 900,1B-e1 900,1C-e2 100"))
        base = solve(g(), shorten=[["1", "bumper", "T0"]])
        out = solve(g(), shorten=[["1", "bumper", "T0"]], column_offset={"1": {"columns": 1, "keep_width": True}})
        self.assertEqual(length(out, "T0")[0], length(base, "T0")[0] + 1)
        self.assertEqual(where(out)["e0"], where(base)["e0"])

    def test_row_offset_and_switch_side_keep_it_short(self):
        g = lambda: named(branches())
        for prefs in ({"row_offset": {"20": 2}}, {"switch_side": {"20": "below"}}, {"switch_side": {"20": "above"}}):
            base, out = solve(g(), **prefs), solve(g(), shorten=[["20", "bumper", "T2"]], **prefs)
            self.assertLess(length(out, "T2")[0], length(base, "T2")[0])
            self.assertEqual(*length(out, "T2"))

    def test_mirror_turns_a_short_track_round_and_keeps_it_short(self):
        g = lambda: named(branches())
        base, out = solve(g(), mirror={"10": "C"}), solve(g(), mirror={"10": "C"}, shorten=[["20", "bumper", "T2"]])
        self.assertLess(length(out, "T2")[0], length(base, "T2")[0])
        self.assertEqual(*length(out, "T2"))


class OnASheet(unittest.TestCase):
    def sheet(self, hints):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "data"
            shutil.copytree(helpers.data_with_signals(), data)
            f = data / "example.preferences.json"
            f.write_text(json.dumps(dict(json.loads(f.read_text()), shorten=hints)))
            return sheet.build([(helpers.graph(), "example")], data)

    def test_a_track_its_name_keeps_long_is_said_in_the_log(self):
        s = self.sheet([["8", "bumper"]])
        self.assertEqual(s.svg(), helpers.build().svg())
        said = [line for line in s.log if "shorten: " in line]
        self.assertEqual(said, ["Lower level: shorten: Engine Spur from switch 8 to a bumper is no shorter for it: its "
                                "name needs the columns it has"])

    def test_names_and_the_fault_report_see_the_short_track(self):
        g = lead()
        base, s = built(g, {}), built(g, {"shorten": [["1", "bumper", "T1"]]})
        (_, was, _), = base.bands
        (_, now, _), = s.bands
        self.assertLess(length(now, "T1")[0], length(was, "T1")[0])
        self.assertIn(">T1<", s.svg())
        self.assertEqual((label_check.check(s.svg())[0], [f for fs in s.faults().values() for f in fs]), ([], []))
        self.assertFalse([line for line in s.log if "shorten: " in line])

    def test_what_cannot_be_honoured_stops_and_names_the_switch_or_the_track(self):
        for hints, says in (
                ([["1", "bumper"]], r"switch 1 has no track that ends at a bumper \(Summit ends at a helix\)"),
                ([["4", "bumper"]], r"switch 4 has no track that ends at a bumper \(Rise ends at a connector\)"),
                ([["99", "bumper"]], "no switch 99 is drawn on this input"),
                ([["13", "bumper"]], r"reaches 2 tracks \(Y-3, Y-4\); list the ones"),
                ([["11", "bumper", "Y-2"]], r"lists Y-2, which it does not reach \(only a track from switch 11 to a bumper\)")):
            with self.assertRaisesRegex(SchematicError, says):
                self.sheet(hints)

    def test_a_wrong_shape_stops_before_the_layout(self):
        for bad in ({"11": "bumper"}, "11", [["11"]], [["11", None]], [["11", True]], ["11"], [["bumper", "bumper"]],
                    [["", "bumper"]]):
            with self.assertRaisesRegex(SchematicError, "fx: shorten"):
                columns.check_shorten({"shorten": bad}, "fx")
        columns.check_shorten({"shorten": [["1", 2, "S-1"]]}, "fx")
        columns.check_shorten({}, "fx")


class Trailing(unittest.TestCase):
    def test_a_bumper_follows_only_from_behind(self):
        band = solve(lead(), shorten=[["1", "bumper"]])
        go = lambda way, **p: along.trailing(band["nodes"], band["strands"], band["x"], {"1"}, way, p)
        self.assertEqual((go(1, shorten=[["1", "bumper", "T0"]]), go(-1, shorten=[["1", "bumper", "T0"]])), ({"e0"}, set()))
        self.assertEqual((go(1), go(1, shorten=[["1", "2"]])), (set(), set()))


if __name__ == "__main__":
    unittest.main()
