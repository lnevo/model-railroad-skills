"""Plans with loose pieces: the export's scale and part numbers, joins AnyRail makes, runs through a level cut that
share a switch, and switches with a leg that goes nowhere. All track here is made up."""
import copy
import json
import math
import re
import tempfile
import unittest
from pathlib import Path

import example
import helpers
from schematic import anyplan as A
from schematic import edits, layout, plan_reader
from schematic.core import SchematicError, check_legs
from plan_cuts_helpers import panel
from test_anyplan import ends


def switch(x, y, z=0.0):
    """A loose plan switch centred on (x, y)."""
    return {"eps": [{"x": x - 12, "y": y, "z": z}, {"x": x + 12, "y": y, "z": z}, {"x": x, "y": y, "z": z}]}


def example_parts():
    return json.loads((helpers.folder() / "parts.json").read_text())


def labels(g):
    return {n: d["label"] for n, d in g["nodes"].items() if d["kind"] != "end"}


class LooseParts(unittest.TestCase):
    """Loose switches far from the track change the spread of the parts, not the export's scale or its numbers."""

    LOOSE = [switch(2600, 1900), switch(2700, 1950), switch(2650, 2000)]

    def export(self, k, ky=None):
        def times(m):
            by = k if m.group(1).startswith("x") else (ky or k)
            return f'{m.group(1)}="{float(m.group(2)) * by:.2f}"'
        text = re.sub(r'\b(x|y|xcen|ycen|xb|yb|xc|yc)="([-0-9.]+)"', times, (helpers.folder() / "plan.xml").read_text())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "plan.xml"
        path.write_text(text)
        return str(path)

    def same_as_without(self, k):
        g = plan_reader.read(self.export(k), None, example_parts() + self.LOOSE)
        usual = helpers.graph()
        self.assertEqual(labels(g), labels(usual))
        for a, b in zip(usual["edges"], g["edges"]):
            self.assertAlmostEqual(a["cm"], b["cm"], delta=max(0.5, a["cm"] * 0.005), msg=a["id"])

    def test_at_the_usual_size(self):
        self.same_as_without(1)

    def test_at_another_size(self):
        self.same_as_without(2)
        self.same_as_without(0.6)

    def test_an_export_stretched_on_one_axis_is_still_called_that(self):
        with self.assertRaisesRegex(plan_reader.PlanError, "not a uniform copy"):
            plan_reader.read(self.export(1, 1.05), None, example_parts() + self.LOOSE)

    def test_parts_of_another_plan_are_not_blamed_on_the_export_size(self):
        other = [switch((i * 379) % 1300, (i * 611) % 700) for i in range(14)]
        with self.assertRaisesRegex(plan_reader.PlanError, "line up with") as e:
            plan_reader.read(str(helpers.folder() / "plan.xml"), None, other)
        self.assertNotIn("uniform", str(e.exception))

    def test_a_switch_over_another_gets_the_part_whose_legs_lie_as_its_own(self):
        # a switch turned a quarter on another level, its centre nearer the junction's than its own part's is
        parts = example_parts()
        own = parts[10]["eps"]
        x, y = (sum(e[k] for e in own) / 3 for k in "xy")
        for e in own:
            e["x"] += 1.0
        parts.append({"eps": [{"x": x, "y": y - 12, "z": 40.0}, {"x": x, "y": y + 12, "z": 40.0},
                              {"x": x, "y": y, "z": 40.0}]})
        g = plan_reader.read(str(helpers.folder() / "plan.xml"), None, parts)
        self.assertEqual((g["nodes"]["S1"]["label"], g["nodes"]["S1"]["z"]), ("T10", 0.0))


def drawn(switches, k=1.0, symbol=1.5, deg=10, half=7.0, reach=1.0, last=None):
    """(export text, parts) of turnouts [(x, y, 1 or -1 for the way they face)], each leg run to its part's end. The
    export draws a turnout as a symbol `symbol` cm from centre to leg, whatever the part's size, at `k` times the usual
    size. A part's diverging end lies `reach` times as far from its points as its straight end;
    `last` is the last switch's angle, when not `deg` as the others'."""
    px = plan_reader.PX_PER_CM * k
    out, parts = [], []
    for n, (x, y, d) in enumerate(switches):
        turn = math.radians(deg if n != len(switches) - 1 or last is None else last)

        def leg(r, at=(x, y), d=d, turn=turn):
            return {"A": (at[0] - d * r, at[1]), "B": (at[0] + d * r, at[1]),
                    "C": (at[0] + d * r * math.cos(turn), at[1] + r * math.sin(turn))}
        s, e = leg(symbol), leg(half)
        far = 2 * half * reach
        e["C"] = (e["A"][0] + d * far * math.cos(turn), e["A"][1] + far * math.sin(turn))
        out.append(f'<layoutturnout ident="S{n}" type="{"RH" if d > 0 else "LH"}_TURNOUT" blockname="T_0_Main" '
                   f'xcen="{x * px}" ycen="{y * px}" xb="{s["B"][0] * px}" yb="{s["B"][1] * px}" '
                   f'xc="{s["C"][0] * px}" yc="{s["C"][1] * px}"/>')
        for p, (ex, ey) in e.items():
            out.append(f'<positionablepoint ident="E{n}{p}" type="END_BUMPER" x="{ex * px}" y="{ey * px}" '
                       f'connect1name="G{n}{p}"/>')
            out.append(f'<tracksegment ident="G{n}{p}" blockname="T_0_Main" connect1name="S{n}" type1="TURNOUT_{p}" '
                       f'connect2name="E{n}{p}" type2="POS_POINT"/>')
        parts.append({"eps": [{"x": ex, "y": ey, "z": 0.0} for ex, ey in e.values()]})
    return panel(*out), parts


class DrawnSymbols(unittest.TestCase):
    """The export's turnout symbols are shorter than the parts, and its size is whatever the user picked."""

    def read(self, switches, loose=(), **how):
        text, parts = drawn(switches, **how)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.xml"
            path.write_text(text)
            return plan_reader.read(str(path), None, parts + drawn(loose)[1])

    def assert_own_numbers(self, switches, **how):
        g = self.read(switches, **how)
        self.assertEqual(labels(g), {f"S{n}": f"T{n}" for n in range(len(switches))})
        return g

    def test_close_neighbours_keep_their_own_numbers(self):
        far = [(0, 0, 1), (100, 40, 1), (230, 90, -1), (330, 10, 1), (420, 120, -1)]
        for dx in (-8, -6.9, -3, 0, 3, 6.9, 8):
            for ways in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                with self.subTest(dx=dx, ways=ways):
                    self.assert_own_numbers(far + [(600, 200, ways[0]), (600 + dx, 203.3, ways[1])])

    def test_a_shallow_shelf_of_turnouts_whose_diverging_ends_reach_farther(self):
        # the rows are so close that a centre off to one side of the turnouts skews the scale across them
        for seed in range(4):
            shelf = [(30 * i, (i * (3 + 2 * seed)) % 11, 1 if (i + seed) % 3 else -1) for i in range(8)]
            for reach in (0.97, 1.02, 1.05):
                with self.subTest(seed=seed, reach=reach):
                    g = self.assert_own_numbers(shelf, reach=reach)
                    self.assertIn("scale correction 1.0 1.0", g["notes"])

    def test_neighbours_that_face_alike_are_not_swapped_for_a_few_degrees(self):
        switches = [(0, 0, 1), (100, 40, 1), (230, 90, -1), (330, 10, 1), (600, 200, 1), (601.2, 200, 1)]
        text, _ = drawn(switches, last=28)
        parts = drawn(switches)[1]                  # each of the two last parts bends as its neighbour is drawn
        parts[4] = drawn(switches, deg=14)[1][4]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.xml"
            path.write_text(text)
            g = plan_reader.read(str(path), None, parts)
        self.assertEqual((g["nodes"]["S4"]["label"], g["nodes"]["S5"]["label"]), ("T4", "T5"))

    def test_a_turnout_over_a_double_crossover_on_another_level(self):
        x, y = example.DX[1][2]
        for off in (0.0, 0.5, 1.4, 3.0):
            for own in (0.0, 1.0):          # with the crossover's own part exact, or a little off so the turnout is nearer
                with self.subTest(off=off, own=own):
                    parts = example_parts()
                    for e in parts[example.DX[1][1]]["eps"]:
                        e["x"] += own
                    parts.append(switch(x + off, y, 40.0))
                    g = plan_reader.read(str(helpers.folder() / "plan.xml"), None, parts)
                    self.assertEqual((g["nodes"]["DX"]["label"], g["nodes"]["DX"]["z"]), ("T14", 0.0))

    def test_an_evenly_spaced_ladder_is_not_taken_at_half_its_size(self):
        ladder = [(30 * i, 8 * i, 1) for i in range(8)]
        loose = [(30 * i + 240, 8 * i + 64, 1) for i in range(8)]
        g = self.assert_own_numbers(ladder + [(500, 10, 1), (620, 200, 1)], loose=loose, k=2)
        self.assertTrue(any("2.000 times" in n for n in g["notes"]), g["notes"])

    def test_a_big_plan_exported_a_little_off_the_usual_size(self):
        big = [((i * 379) % 1500, (i * 611) % 700, 1) for i in range(50)]
        for k in (0.92, 0.95, 1.05, 1.12):
            with self.subTest(k=k):
                self.assert_own_numbers(big, k=k)


def part(i, *spec, cm=None, kind="track"):
    return dict(index=i, ends=ends(*spec), cm=cm, curve=None, kind=kind)


class WideJoins(unittest.TestCase):
    def pair(self, gap, deg=180):
        return [part(0, (0, 0, 0, 180), (10, 0, 0, 0), cm=10.0), part(1, (10 + gap, 0, 0, deg), (20, 0, 0, 0), cm=10.0)]

    def test_ends_a_fifth_of_a_centimetre_apart_join_and_the_report_says_so(self):
        parts = self.pair(0.2)
        self.assertEqual(A.joins(parts)[0], [(0, 1, 1, 0)])
        self.assertIn("joined though 0.15 to 0.25 cm apart (part, part, cm): [(0, 1, 0.2)]", A.report(parts))
        self.assertTrue(A.report(parts)[-1].endswith("none"))

    def test_a_wider_gap_and_ends_that_do_not_face_stay_free(self):
        self.assertEqual(A.joins(self.pair(0.3))[0], [])
        self.assertEqual(A.joins(self.pair(0.2, deg=0))[0], [])

    def test_the_closest_end_joins_and_a_joined_end_is_not_taken_again(self):
        spare = part(2, (10.1, -0.2, 0, 180), (20, 9, 0, 0), cm=13.0)
        links, free = A.joins(self.pair(0.2) + [spare])
        self.assertEqual((links, (2, 0) in free), ([(0, 1, 1, 0)], True))
        links, free = A.joins(self.pair(0.0) + [spare])
        self.assertEqual((links, (2, 0) in free), ([(0, 1, 1, 0)], True))

    def test_a_very_short_piece_does_not_join_itself(self):
        self.assertEqual(A.joins([part(0, (0, 0, 0, 180), (0.2, 0, 0, 0), cm=0.2)])[0], [])


class TwoRunsAtOneSwitch(unittest.TestCase):
    """Both legs of an upper switch come down through the cut, each to a switch of its own below."""

    def setUp(self):
        self.parts = [
            part(0, (0, 0, 0, 180), (20, 0, 0, 0), (20, 3, 0, 9), kind="turnout"),
            part(1, (20, 0, 0, 180), (120, 0, -20, 0), cm=100.0),
            part(2, (20, 3, 0, 189), (120, 30, -20, 0), cm=110.0),
            part(3, (120, 0, -20, 180), (140, 0, -20, 0), (140, -3, -20, -9), kind="turnout"),
            part(4, (120, 30, -20, 180), (140, 30, -20, 0), (140, 33, -20, 9), kind="turnout")]
        self.upper = self.graph({"S": ("T0", 0.0, {"A": [-1, 0], "B": [1, 0], "C": [0.96, 0.28]}, "A")})
        self.lower = self.graph({n: (n, -20.0, {"A": [-1, 0], "B": [1, 0], "C": [0.96, side]}, "BC")
                                 for n, side in (("T3", -0.28), ("T4", 0.28))})

    @staticmethod
    def graph(switches):
        """{node: (label, height, leg directions, the legs with track)} as a plan graph."""
        g = dict(nodes={}, edges=[])
        for n, (label, z, dirs, have) in switches.items():
            g["nodes"][n] = dict(kind="switch", label=label, z=z, xy=[0.0, 0.0], dirs=dirs, hand=1)
            for p in have:
                g["nodes"][n + p] = dict(kind="end", label="", xy=[0.0, 0.0])
                g["edges"].append(dict(id=f"e{len(g['edges'])}", u=n, up=p, v=n + p, vp="E", cm=10.0))
        return g

    def test_each_leg_gets_its_own_runs_share(self):
        given = A.stub_graphs(self.parts, -5.0, [self.lower, self.upper])
        self.assertEqual(sorted(given), ["T0", "T0", "T3", "T4"])
        got = {e["up"]: (e["v"], e["cm"]) for e in self.upper["edges"][1:]}
        self.assertEqual(got, {"B": ("CUT:T0B", 25.0), "C": ("CUT:T0C", 27.5)})
        self.assertEqual({e["v"]: e["cm"] for e in self.lower["edges"][4:]}, {"CUT:T3": 75.0, "CUT:T4": 82.5})
        check_legs(self.upper)

    def test_the_legs_are_told_apart_whatever_order_the_file_holds_them_in(self):
        p = self.parts[0]["ends"]
        self.parts[0]["ends"] = [p[2], p[0], p[1]]
        A.stub_graphs(self.parts, -5.0, [self.lower, self.upper])
        self.assertEqual({e["up"]: e["cm"] for e in self.upper["edges"][1:]}, {"B": 25.0, "C": 27.5})

    def test_a_broken_run_still_stops(self):
        self.parts[2]["ends"][0]["x"] += 2.0
        with self.assertRaisesRegex(A.PlanError, r"T0 should lack 1 leg .* but lacks \['B', 'C'\]"):
            A.stub_graphs(self.parts, -5.0, [self.lower, self.upper])

    def test_legs_without_directions_stop(self):
        del self.upper["nodes"]["S"]["dirs"]["C"]
        with self.assertRaisesRegex(A.PlanError, "T0 has 2 runs .* cannot be told apart"):
            A.stub_graphs(self.parts, -5.0, [self.lower, self.upper])

    def test_part_numbers_of_another_save_stop(self):
        self.upper["nodes"]["S"]["z"] = 12.0
        with self.assertRaisesRegex(A.PlanError, "T0 is at 12.0 cm in the graph but part 0 of this plan is at 0.0 cm"):
            A.stub_graphs(self.parts, -5.0, [self.lower, self.upper])


class MissingLegs(unittest.TestCase):
    def without(self, node, port):
        """The example's graph less the track on one leg, and that track's far end if it was a bumper."""
        g = copy.deepcopy(helpers.graph())
        e = edits.edge_at(g, node, port)
        g["edges"].remove(e)
        far = edits.far(e, node, port)[0]
        if g["nodes"][far]["kind"] == "end":
            del g["nodes"][far]
        return g

    def test_the_whole_example_passes(self):
        check_legs(helpers.graph())

    def test_each_leg_missing_is_named_with_its_switch(self):
        for node, port, who in (("L13", "B", "switch T44"), ("S1", "A", "switch T10"), ("U2", "C", "switch T32"),
                                ("DX", "B", "double crossover T14")):
            with self.subTest(node=node), self.assertRaisesRegex(SchematicError, f"{who} .*no track on leg {port}"):
                layout.layout(self.without(node, port), {}, [])

    def test_a_track_on_a_leg_that_does_not_exist_and_two_on_one_leg(self):
        g = copy.deepcopy(helpers.graph())
        e = next(e for e in g["edges"] if g["nodes"][e["v"]]["kind"] == "end" and (e["u"], e["up"]) == ("L11", "B"))
        e["vp"] = "B"
        with self.assertRaisesRegex(SchematicError, r"track end END:Y1 has no track on leg E; track end END:Y1 has track on B"):
            layout.layout(g, {}, [])
        e.update(vp="E", up="C")
        with self.assertRaisesRegex(SchematicError, "switch T40 .*more than one track on leg C"):
            layout.layout(g, {}, [])

    def test_an_edit_at_a_missing_leg_names_the_switch(self):
        with self.assertRaisesRegex(SchematicError, "switch T44 has no track on leg B"):
            edits.edge_at(self.without("L13", "B"), "L13", "B")


if __name__ == "__main__":
    unittest.main()
