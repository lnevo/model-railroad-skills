"""The faster solve gives the same drawings: the lean left-to-right graph in orient, the column search that prices a
move from the nodes it moves, the column rules held one after the other, the faults looked for between near segments only, and the row flips that skip a search that cannot
win."""
import itertools
import random
import unittest
from unittest import mock

import copy

import helpers
from schematic import columns, layout, orient, rows, rules, sheet
from schematic.core import JUNCTION, descend
from test_solve_limits import triangle


def plain_descend_columns(start, items, push, cost, weight):
    """core.descend over full column dicts, as place ran before descend_columns."""
    return descend(start, items, lambda xs, n, step: {**xs, **push(xs, n, step)}, cost)


class LeanGraph(unittest.TestCase):
    def test_the_same_counts_as_building_the_strands(self):
        graphs = [triangle(), helpers.graph()]
        for g in graphs:
            g, _ = orient.split_through_loops(g)
            frame = orient.Frame(g)
            junctions = sorted(n for n, d in g["nodes"].items() if d["kind"] in JUNCTION)
            rng = random.Random(4)
            for case in range(200):
                sig = {n: rng.choice((1, -1)) for n in junctions}
                nodes, strands = orient.build(g, sig, set())
                col = orient.columns(nodes, strands)
                want = (orient.cyclic_nodes(nodes, strands), max(col.values()) if col else None)
                self.assertEqual(frame.dag(sig), want, f"case {case}")


class ParityTest(unittest.TestCase):
    def test_parity_says_what_colour_says(self):
        for g in (triangle(), helpers.graph()):
            g, _ = orient.split_through_loops(g)
            sw = [e for e in g["edges"] if all(g["nodes"][n]["kind"] in JUNCTION for n in (e["u"], e["v"]))]
            parity = orient.Parity(g, sw)
            rng = random.Random(8)
            for case in range(300):
                ids = {e["id"] for e in sw if rng.random() < rng.choice((0.1, 0.3, 0.6))}
                self.assertEqual(parity.fits(ids), orient.colour(g, sw, ids) is not None, f"case {case}")

    def test_the_search_finds_the_same_with_and_without_the_parity_test(self):
        g, _ = orient.split_through_loops(helpers.graph())
        sw = [e for e in g["edges"] if all(g["nodes"][n]["kind"] in JUNCTION for n in (e["u"], e["v"]))]
        cand = [e for e in sw if not e["link"]]

        class Everything:           # a parity test that lets every set through to colour
            mask = {e["id"]: 0 for e in sw}
            target = 0

        fast, plain = [], []
        orient.search(g, sw, [], cand, range(4), fast, None)
        orient.search(g, sw, [], cand, range(4), plain, None, parity=Everything())
        self.assertEqual(sorted((c, i) for c, i, _, _ in fast), sorted((c, i) for c, i, _, _ in plain))
        self.assertTrue(fast)


class ColumnSearch(unittest.TestCase):
    def test_whole_sheets_are_the_same_as_with_the_plain_search(self):
        inputs, data = [(helpers.graph(), "example")], helpers.data_with_signals()
        for hints in (False, True):
            with self.subTest(hints=hints):
                fast = sheet.solve(inputs, data, True, hints)
                with mock.patch.object(columns, "descend_columns", plain_descend_columns):
                    plain = sheet.solve(inputs, data, True, hints)
                self.assertEqual(fast.svg(), plain.svg())
                self.assertEqual(fast.log, plain.log)

    def test_holding_one_rule_after_the_other_is_the_same_as_placing_with_each(self):
        rng, dropped, held = random.Random(5), 0, 0
        for _ in range(150):
            nodes = list(range(rng.randint(3, 9)))
            rule = lambda: (rng.choice(nodes), rng.choice(nodes), rng.randint(-4, 4))
            cons = [(a, b, rng.randint(1, 4)) for a, b in zip(nodes, nodes[1:])]
            sure, more = {rule() for _ in range(2)}, sorted({rule() for _ in range(12)})
            try:
                want = columns.least_columns(nodes, [*cons, *sure])
            except columns.Unsettled:
                with self.assertRaises(columns.Unsettled):
                    columns.hold_most(nodes, cons, sure, more)
                continue
            kept = set(sure)
            for r in more:
                try:
                    want = columns.least_columns(nodes, [*cons, *kept, r])
                    kept.add(r)
                except columns.Unsettled:
                    dropped += 1
            self.assertEqual(columns.hold_most(nodes, cons, sure, more), (kept, want))
            held += 1
        self.assertGreater(min(dropped, held), 20)


class Faults(unittest.TestCase):
    def test_looking_only_at_near_segments_misses_no_fault(self):
        every = lambda segs: itertools.combinations(range(len(segs)), 2)
        rng, found = random.Random(3), 0
        for _ in range(60):
            band = dict(strands={f"s{i}": dict(src=(i, "B"), dst=(rng.randint(0, 9), "A")) for i in range(10)})
            drawn = {}
            for k in band["strands"]:
                pts = [(rng.randint(0, 12), rng.randint(0, 5))]
                for _ in range(rng.randint(1, 3)):
                    w, h = rng.randint(0, 4), rng.choice((-1, 0, 0, 1))
                    pts.append((pts[-1][0] + (w if not h else 1), pts[-1][1] + h))
                drawn[k] = pts
            with mock.patch.object(layout, "paths", return_value=drawn):
                near = layout.faults(band)
                with mock.patch.object(layout, "near_pairs", every):
                    self.assertEqual(near, layout.faults(band))
            found += len(near)
        self.assertGreater(found, 60)


class BigBand(unittest.TestCase):
    def test_a_big_band_lays_out_fewer_orientations_and_says_so(self):
        g, real, calls, starts = helpers.graph(), layout.layout_one, [], []
        real_opt = rows.Rows.optimise

        def counted(*a, **kw):
            calls.append(kw.get("big"))
            return real(*a, **kw)

        def optimise(self):
            starts.append((self.optimised, self.restart_every_round))
            return real_opt(self)

        warnings = []
        with mock.patch.object(layout, "BIG_BAND", 1), mock.patch.object(layout, "layout_one", counted), \
                mock.patch.object(rows.Rows, "optimise", optimise), \
                mock.patch.object(layout, "faults", return_value=[("cross", "a", ((0, 0), (1, 1)), "b", ((0, 1), (1, 0)))]):
            layout.layout(g, {}, warnings)
        self.assertTrue(calls)
        self.assertLessEqual(len(calls), layout.BIG_ORIENTATIONS)      # no drawing is perfect, yet only three are tried
        self.assertTrue(all(calls))
        self.assertTrue(any(w.startswith("big band") for w in warnings), warnings)
        self.assertTrue(all(not every for _, every in starts))

    def test_an_orientation_that_does_not_settle_does_not_count(self):
        g, real, calls = helpers.graph(), layout.layout_one, []

        def first_two_fail(*a, **kw):
            calls.append(1)
            if len(calls) <= 2:
                raise columns.Unsettled("columns: constraints do not settle")
            return real(*a, **kw)

        found = orient.orient(orient.split_through_loops(g)[0])
        if len(found) < 4:
            self.skipTest("the example has too few orientations")
        with mock.patch.object(layout, "BIG_BAND", 1), mock.patch.object(layout, "layout_one", first_two_fail), \
                mock.patch.object(layout, "faults", return_value=[("cross", "a", ((0, 0), (1, 1)), "b", ((0, 1), (1, 0)))]):
            band = layout.layout(g, {}, [])
        self.assertIn("nodes", band)
        self.assertFalse(band.get("relaxed"))          # drawn as it is, from the orientations after the two dropped
        self.assertEqual(len(calls), min(len(found), 2 + layout.BIG_ORIENTATIONS))

    def test_the_local_row_search_keeps_every_rule(self):
        lower = next(b for t, b, _ in helpers.build(False).bands if t == "Lower level")
        nodes, strands = copy.deepcopy(lower["nodes"]), copy.deepcopy(lower["strands"])
        snaps = [sorted(strands)[i:i + 4] for i in range(0, len(strands), 3)]
        r = rows.Rows(nodes, strands, snaps, rule_pins=rules.level_legs(nodes, strands, {}))
        r.local, r.restart_every_round = True, False
        for _ in range(2):
            got = r.optimise()
            p = r.prepare()             # the classes and rules of the legs it chose
            find = p["find"]
            row = {find(s): got["srow"][s] for s in got["srow"]}
            for c, ds in p["above"].items():
                for d in ds:
                    self.assertGreater(row[d], row[c])
            self.assertIsNone(r.warm)

    def test_a_small_band_is_not_big(self):
        warnings = []
        layout.layout(helpers.graph(), {}, warnings)
        self.assertFalse(any(w.startswith("big band") for w in warnings))


if __name__ == "__main__":
    unittest.main()
