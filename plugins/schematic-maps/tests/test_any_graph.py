"""`schematic plan PLAN.any`: the graph built from made-up bytes, track only; no real plan is read."""
import io
import itertools
import json
import math
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import helpers  # noqa: F401  (puts the plugin on the module path)
from schematic import any_graph as G
from schematic import anyplan as A
from schematic import cli, core, edits, like
from schematic.core import SchematicError
from schematic.plan_reader import PX_PER_CM, PlanError
from test_anyplan import curve, end, name, text

SYSTEM = "QRS83"
WEST, EAST, UP = 90.0, 270.0, 0.0          # AnyRail headings: 0 is up, turning left


def layer(ident, title):
    return b"\x07\x00" + struct.pack("<I", ident) + text(title) + b"\x01\x00" + b"\x09\x00" + struct.pack("<I", ident + 1)


def part(*ends, z=0.0, flex=False):
    out = name("P-%d" % len(ends), SYSTEM) + b"".join(end(x, y, z, a, SYSTEM) for x, y, a in ends)
    if flex:
        (x0, y0, _), (x1, y1, _) = ends
        out += curve([(x0 + (x1 - x0) * k / 3, y0 + (y1 - y0) * k / 3) for k in range(4)])
    return out


def turnout(x, y, way, z=0.0):
    """A left-hand turnout with its points at (x, y), running east (way 1) or west (-1): straight end 20 cm on,
    diverging end up the screen."""
    back, on = (WEST, EAST) if way > 0 else (EAST, WEST)
    out = math.radians(on + 15 * way)
    return part((x, y, back), (x + 20 * way, y, on), (x + 19 * way, y - 5, math.degrees(out)), z=z)


def plan():
    return b"".join([
        b"\x00" * 16,
        layer(100, "Lower A"),
        turnout(100.0, 100.0, 1),                                        # 0
        part((120.0, 100.0, WEST), (150.0, 100.0, EAST), flex=True),     # 1
        turnout(170.0, 100.0, -1),                                       # 2
        layer(200, "Main A"),
        turnout(100.0, 300.0, 1, z=10.0),                                # 3
        part((120.0, 300.0, WEST), (150.0, 300.0, EAST), z=10.0, flex=True),      # 4
        part((150.0, 300.0, WEST), z=10.0),                              # 5: a buffer stop
        layer(300, "Loose A"),
        turnout(400.0, 400.0, 1),                                        # 6
    ])


def write(folder, data, stem="plan.any"):
    p = Path(folder) / stem
    p.write_bytes(data)
    return p


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.any = write(self.tmp, plan())


class Layers(Folder):
    def test_each_part_is_on_the_last_layer_written_before_it(self):
        self.assertEqual([p["layer"] for p in A.read(self.any)],
                         ["Lower A"] * 3 + ["Main A"] * 3 + ["Loose A"])

    def test_leave_out_keeps_every_part_number(self):
        parts = A.leave_out(A.read(self.any), ["Loose*"])
        self.assertEqual([(p["index"], len(p["ends"])) for p in parts][-2:], [(5, 1), (6, 0)])

    def test_a_pattern_that_matches_no_layer_stops(self):
        with self.assertRaisesRegex(PlanError, "matches no layer"):
            A.leave_out(A.read(self.any), ["Spare*"])


class Graph(Folder):
    def read(self, **kw):
        return G.read(self.any, **kw)

    def switches(self, g):
        return {d["label"]: n for n, d in g["nodes"].items() if d["kind"] == "switch"}

    def test_junctions_are_keyed_by_place_and_labelled_by_part(self):
        g = self.read(leave_out=["Loose*", "Main*"])
        self.assertEqual(self.switches(g), {"T0": "S110.0_100.0z0.0", "T2": "S160.0_100.0z0.0"})
        d = g["nodes"]["S110.0_100.0z0.0"]
        self.assertEqual((d["place"], d["z"], d["hand"], d["district"]), ([110.0, 100.0], 0.0, -1, "Lower A"))
        self.assertEqual([round(v, 3) for v in d["xy"]], [round(110 * PX_PER_CM, 2), round(100 * PX_PER_CM, 2)])

    def test_a_length_takes_half_the_way_to_each_switch_end(self):
        g = self.read(leave_out=["Loose*", "Main*"])
        between = next(e for e in g["edges"] if {e["u"], e["v"]} == {"S110.0_100.0z0.0", "S160.0_100.0z0.0"})
        self.assertEqual((between["up"], between["vp"], between["cm"]), ("B", "B", 40.0))       # 30 of flex, 5 and 5

    def test_a_buffer_stop_and_a_free_end_are_bumpers(self):
        g = self.read(leave_out=["Loose*", "Lower*"])
        ends = [d for d in g["nodes"].values() if d["kind"] == "end"]
        self.assertEqual([d["sub"] for d in ends], ["bumper"] * 3)

    def test_the_district_map_names_districts_and_marks_main_track(self):
        g = self.read(district_map={"Main*": "Mainline", "Lower*": "Staging"})
        self.assertEqual({(e["district"], e["main"]) for e in g["edges"]} & {("Staging", False), ("Mainline", True)},
                         {("Staging", False), ("Mainline", True)})
        self.assertTrue(any("does not name" in n and "Loose A" in n for n in g["notes"]))

    def test_section_height_and_largest_keep_one_piece(self):
        for kw in (dict(skip="+Lower"), dict(z_range=(-5, 5), largest=True), dict(largest=True)):
            self.assertEqual(sorted(self.switches(self.read(**kw))), ["T0", "T2"], kw)
        self.assertEqual(sorted(self.switches(self.read(skip="+Main", z_range=(5, 20)))), ["T3"])
        self.assertEqual(sorted(self.switches(self.read())), ["T0", "T2", "T3", "T6"])

    def test_the_keys_do_not_change_when_the_parts_are_saved_in_another_order(self):
        before = self.read()
        pieces = plan()
        first, loose = pieces.index(layer(100, "Lower A")), pieces.index(layer(300, "Loose A"))
        write(self.tmp, pieces[:first] + pieces[loose:] + pieces[first:loose])
        after = self.read()
        self.assertEqual(sorted(before["nodes"]), sorted(after["nodes"]))
        self.assertEqual(before["edges"], after["edges"])

    def test_a_three_way_is_two_halves_the_plugin_knows(self):
        write(self.tmp, b"\x00" * 16 + layer(1, "A") + part(
            (100.0, 100.0, WEST), (134.0, 100.0, EAST), (133.0, 96.0, EAST + 10), (133.0, 104.0, EAST - 10)))
        g = self.read()
        halves = core.three_way_parts(g["nodes"])
        self.assertEqual(len(halves), 1)
        (part_id, pair), = halves.items()
        core.check_three_way(part_id, pair, g["nodes"], {e["id"]: dict(src=[e["u"]], dst=[e["v"]]) for e in g["edges"]})
        self.assertEqual([g["nodes"][n]["label"] for n in pair], ["T0", "T0b"])

    def test_a_three_way_with_its_ends_in_any_order_has_the_same_halves(self):
        def halves(ends):
            write(self.tmp, b"\x00" * 16 + layer(1, "A") + part(*ends))
            g = self.read()
            legs = sorted((e["u"], e["up"], e["vp"], e["cm"], g["nodes"][e["v"]]["xy"]) for e in g["edges"])
            return [(d["label"], d["hand"], d["xy"], d["dirs"]) for n, d in sorted(g["nodes"].items())
                    if d["kind"] == "switch"], legs
        ends = [(100.0, 100.0, WEST), (134.0, 100.0, EAST), (133.0, 96.0, EAST + 10), (133.0, 104.0, EAST - 10)]
        first = halves(ends)
        self.assertEqual([(label, hand) for label, hand, *_ in first[0]], [("T0", 1), ("T0b", -1)])   # right, then left
        for order in itertools.permutations(ends):
            self.assertEqual(halves(order), first, order)

    def test_a_double_crossover_has_its_tracks_as_a_b_and_d_c(self):
        write(self.tmp, b"\x00" * 16 + layer(1, "A") + part(
            (100.0, 100.0, WEST), (148.0, 100.0, EAST), (148.0, 105.0, EAST), (100.0, 105.0, WEST)))
        g = self.read()
        (node, d), = [(n, d) for n, d in g["nodes"].items() if d["kind"] == "dx"]
        self.assertEqual((d["hand"], node), (1, "X124.0_102.5z0.0"))
        at = {e["up"]: g["nodes"][e["v"]]["xy"] for e in g["edges"]}
        self.assertEqual({k: [round(c / PX_PER_CM) for c in v] for k, v in at.items()},
                         {"A": [100, 100], "B": [148, 100], "C": [148, 105], "D": [100, 105]})

    def test_a_crossing_cuts_the_track_and_says_so(self):
        write(self.tmp, plan() + part((170.0, 100.0, WEST), (190.0, 100.0, EAST), (178.0, 92.0, 315.0),
                                      (182.0, 108.0, 135.0)))
        g = self.read()
        self.assertEqual([(c["part"], c["ends"]) for c in g["cuts"]], [("T7", 1)])
        self.assertIn("cut", [d.get("sub") for d in g["nodes"].values()])


class Review(Folder):
    base = (b"\x00" * 16 + layer(1, "A") + turnout(100.0, 100.0, 1)
            + part((120.0, 100.0, WEST), (150.0, 100.0, EAST), flex=True))

    def graph(self, data, **kw):
        write(self.tmp, data)
        return G.read(self.any, **kw)

    def bumpers(self, g):
        return [n for n, d in g["nodes"].items() if d["kind"] == "end"]

    def test_track_beyond_a_crossing_is_listed_as_left_out(self):
        g = self.graph(self.base + part((150.0, 100.0, WEST), (170.0, 100.0, EAST), (158.0, 92.0, 315.0),
                                        (162.0, 108.0, 135.0))
                       + part((170.0, 100.0, WEST), (470.0, 100.0, EAST), flex=True) + part((470.0, 100.0, WEST)))
        self.assertEqual(g["left_out"], [dict(cm=300.0, segments=1)])

    def test_a_layer_name_beyond_ascii_is_its_own_layer(self):
        write(self.tmp, self.base + layer(5, "X").replace(text("X"), struct.pack("<Q", 7) + "Gäste1".encode())
              + turnout(100.0, 300.0, 1))
        self.assertEqual([p["layer"] for p in A.read(self.any)], ["A", "A", "Gäste1"])

    def test_keys_of_stacked_junctions_do_not_depend_on_order_or_layers_left_out(self):
        low = layer(1, "L") + turnout(100.0, 100.0, 1)
        high = layer(5, "U") + turnout(100.0, 100.0, 1, z=20.0)
        one = self.graph(b"\x00" * 16 + low + high)
        two = self.graph(b"\x00" * 16 + high + low)
        self.assertEqual(sorted(one["nodes"]), sorted(two["nodes"]))
        self.assertLess(set(self.graph(b"\x00" * 16 + low + high, leave_out=["L"])["nodes"]), set(one["nodes"]))

    def test_the_legs_of_a_small_turnout_are_not_joined(self):
        out = math.radians(EAST + 13)
        g = self.graph(b"\x00" * 16 + layer(1, "A") + part(
            (100.0, 100.0, WEST), (111.0, 100.0, EAST), (110.8, 98.8, math.degrees(out))))
        self.assertEqual((len(self.bumpers(g)), len(g["edges"])), (3, 3))

    def test_a_buffer_stop_is_never_joined(self):
        g = self.graph(b"\x00" * 16 + layer(1, "A") + turnout(50.0, 100.0, 1) + part((100.0, 100.0, WEST))
                       + turnout(154.0, 100.0, -1) + part((104.0, 100.0, EAST))
                       + part((70.0, 100.0, WEST), (100.0, 100.0, EAST), flex=True)
                       + part((104.0, 100.0, WEST), (134.0, 100.0, EAST), flex=True))
        self.assertNotIn("joins", g)
        self.assertFalse(any({e["u"], e["v"]} <= {n for n, d in g["nodes"].items() if d["kind"] == "switch"}
                             for e in g["edges"]))

    def test_no_switch_in_the_height_range_is_said_so(self):
        with self.assertRaisesRegex(PlanError, "no switches between 50 and 60 cm"):
            self.graph(self.base, z_range=(50, 60))


class Like(Folder):
    def old(self, g):
        """The graph as another reader might write it: other keys and ids, another order, tracks from the other end."""
        key = {n: f"OLD{i}" for i, n in enumerate(g["nodes"])}
        nodes = {key[n]: dict(d) for n, d in reversed(list(g["nodes"].items()))}
        edges = [dict(e, u=key[e["v"]], up=e["vp"], v=key[e["u"]], vp=e["up"], id=f"e{len(g['edges']) - i + 9}", cm=1.0)
                 for i, e in enumerate(g["edges"])]
        return dict(nodes=nodes, edges=edges[::-1])

    def shape(self, g):
        return list(g["nodes"]), [(e["id"], e["u"], e["up"], e["v"], e["vp"]) for e in g["edges"]]

    def test_keys_ids_direction_and_order_are_the_old_graphs(self):
        g = G.read(self.any)
        old = self.old(g)
        new = G.read(self.any)
        notes = like.apply(new, old)
        self.assertEqual(self.shape(new), self.shape(old))
        self.assertEqual(sorted(e["cm"] for e in new["edges"]), sorted(e["cm"] for e in g["edges"]))   # the plan's
        self.assertEqual(len(notes), 1)

    def test_new_things_come_after_and_gone_ones_are_noted(self):
        old = self.old(G.read(self.any, leave_out=["Loose*"]))
        old["nodes"]["GONE"] = dict(kind="switch", xy=[9000.0, 9000.0])
        new = G.read(self.any)
        notes = like.apply(new, old)
        self.assertEqual(list(new["nodes"])[:len(old["nodes"]) - 1], [n for n in old["nodes"] if n != "GONE"])
        self.assertTrue(any("junction GONE" in n for n in notes))
        self.assertEqual(sum("new: track" in n for n in notes), 3)
        ids = [e["id"] for e in new["edges"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_a_junction_that_could_be_either_of_two_stops(self):
        g = G.read(self.any)
        old = self.old(g)
        twin = next(d for d in old["nodes"].values() if d["kind"] == "switch")
        old["nodes"]["TWIN"] = dict(twin, xy=[twin["xy"][0] + 1.0, twin["xy"][1]])
        with self.assertRaisesRegex(PlanError, "cannot be matched"):
            like.apply(G.read(self.any), old)

    def test_another_plan_stops(self):
        old = self.old(G.read(self.any))
        for d in old["nodes"].values():
            d["xy"] = [d["xy"][0] + 5000.0, d["xy"][1]]
        with self.assertRaisesRegex(PlanError, "same plan"):
            like.apply(G.read(self.any), old)

    def test_cut_stubs_come_back_as_the_old_graph_had_them(self):
        ramp = (name("P-2", SYSTEM) + end(120.0, 100.0, 0.0, WEST, SYSTEM) + end(320.0, 100.0, 20.0, EAST, SYSTEM)
                + curve([(120.0 + 200.0 * k / 3, 100.0) for k in range(4)]))
        write(self.tmp, b"\x00" * 16 + layer(1, "A") + turnout(100.0, 100.0, 1) + ramp
              + turnout(340.0, 100.0, -1, z=20.0))
        parts = A.read(self.any)
        graphs = [G.read(self.any, z_range=r) for r in ((-5, 5), (15, 25))]
        A.stub_graphs(parts, 10.0, graphs)
        # the old graph: the stub track first, written from its end, under other names
        old = json.loads(json.dumps(graphs[0]))
        stub = next(e for e in old["edges"] if e["v"].startswith("CUT:"))
        stub.update(u="CUT:T9", up="E", v=stub["u"], vp=stub["up"], id="e77")
        old["nodes"]["CUT:T9"] = old["nodes"].pop("CUT:T0")
        old["edges"].remove(stub)
        old["edges"].insert(0, stub)
        old["nodes"] = dict([("CUT:T9", old["nodes"].pop("CUT:T9"))] + list(old["nodes"].items()))
        new = G.read(self.any, z_range=(-5, 5))
        like.apply(new, old)
        self.assertIn("like", new)
        other = G.read(self.any, z_range=(15, 25))
        A.stub_graphs(parts, 10.0, [new, other])
        self.assertNotIn("like", new)
        self.assertEqual(self.shape(new), self.shape(old))
        with self.assertRaises(PlanError):          # a second run adds nothing
            A.stub_graphs(parts, 10.0, [new, other])

    def test_the_command_takes_its_own_output_as_the_old_graph(self):
        out = self.tmp / "g.json"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.run(["plan", str(self.any), str(out)]), 0)
            first = json.loads(out.read_text())
            self.assertEqual(cli.run(["plan", str(self.any), str(out), "--like", str(out)]), 0)
        again = json.loads(out.read_text())
        self.assertEqual(self.shape(again), self.shape(first))
        self.assertEqual(again["edges"], first["edges"])


class LikeAgain(Folder):
    H = b"\x00" * 16 + layer(1, "A")

    def graph(self, data, **kw):
        write(self.tmp, self.H + data)
        return G.read(self.any, **kw)

    @staticmethod
    def flex(x0, x1, z0, z1, y=100.0):
        return (name("P-2", SYSTEM) + end(x0, y, z0, WEST, SYSTEM) + end(x1, y, z1, EAST, SYSTEM)
                + curve([(x0 + (x1 - x0) * k / 3, y) for k in range(4)]))

    def three_levels(self):
        return (turnout(100.0, 100.0, 1) + self.flex(120.0, 320.0, 0.0, 20.0) + turnout(340.0, 100.0, -1, z=20.0)
                + turnout(340.0, 100.0, 1, z=20.0) + self.flex(360.0, 560.0, 20.0, 40.0)
                + turnout(580.0, 100.0, -1, z=40.0))

    def stubbed(self, old=None, twice=False):
        write(self.tmp, self.H + self.three_levels())
        parts = A.read(self.any)
        graphs = [G.read(self.any, z_range=r) for r in ((-5, 5), (15, 25), (35, 45))]
        if old:
            like.apply(graphs[1], old)
            if twice:           # the same graph made again before its stubs are added
                again = G.read(self.any, z_range=(15, 25))
                like.apply(again, graphs[1])
                graphs[1] = again
        with redirect_stderr(io.StringIO()):
            A.stub_graphs(parts, 10.0, graphs[:2])
            A.stub_graphs(parts, 30.0, graphs[1:])
        return graphs[1]

    def test_stubs_of_two_cut_heights_come_back(self):
        first = self.stubbed()
        old = json.loads(json.dumps(first).replace("CUT:T2", "CUT:T9"))
        for e, i in zip(old["edges"], reversed([e["id"] for e in old["edges"]])):
            e["id"] = i
        for twice in (False, True):
            new = self.stubbed(old, twice)
            self.assertNotIn("like", new)
            self.assertEqual([(e["id"], e["u"], e["v"]) for e in new["edges"]],
                             [(e["id"], e["u"], e["v"]) for e in old["edges"]])
            self.assertEqual(list(new["nodes"]), list(old["nodes"]))

    def test_a_new_stub_takes_a_free_id_and_not_a_gone_one(self):
        old = self.graph(turnout(100.0, 100.0, 1) + turnout(100.0, 300.0, 1))
        data = turnout(100.0, 100.0, 1) + self.flex(120.0, 320.0, 0.0, 20.0) + turnout(340.0, 100.0, -1, z=20.0)
        low, high = self.graph(data, z_range=(-5, 5)), self.graph(data, z_range=(15, 25))
        old = dict(old, edges=[dict(e, id=f"e{i + 1}") for i, e in enumerate(old["edges"])])
        like.apply(low, old)
        gone = set(low["like"]["edges"]) - {e["id"] for e in low["edges"]}
        A.stub_graphs(A.read(self.any), 10.0, [low, high])
        ids = [e["id"] for e in low["edges"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(gone & set(ids))

    def test_a_double_crossover_turned_a_little_keeps_its_letters(self):
        def dx(degrees):
            r = math.radians(degrees)
            at = lambda a, b: (200 + a * math.cos(r) - b * math.sin(r), 200 + a * math.sin(r) + b * math.cos(r))    # noqa: E731
            return part((*at(-20, -2.5), WEST - degrees), (*at(20, -2.5), EAST - degrees),
                        (*at(20, 2.5), EAST - degrees), (*at(-20, 2.5), WEST - degrees))
        old = self.graph(dx(0.0))
        for turned in (-0.2, 0.2, 180.0):
            new = self.graph(dx(turned if turned != 180.0 else 0.0))
            if turned == 180.0:         # lettered from the other end
                like._relabel_legs(new, next(n for n, d in new["nodes"].items() if d["kind"] == "dx"), like.TURNS[1])
            like.apply(new, old)
            self.assertEqual([(e["u"], e["up"]) for e in new["edges"]], [(e["u"], e["up"]) for e in old["edges"]], turned)
            self.assertEqual([d.get("hand") for d in new["nodes"].values()], [d.get("hand") for d in old["nodes"].values()])

    def test_a_wye_written_the_other_way_round_keeps_its_b_and_c(self):
        def wye(swap):
            legs = [(125.0, 98.5, EAST + 10), (125.0, 101.5, EAST - 10)]
            return part((100.0, 100.0, WEST), *(legs[::-1] if swap else legs))
        old, new = self.graph(wye(False)), self.graph(wye(True))
        like.apply(new, old)

        def ends(g):
            return {e["up"]: g["nodes"][e["v"]]["xy"] for e in g["edges"]}
        self.assertEqual(ends(new), ends(old))

    def test_a_three_way_is_matched_whole_or_not_at_all(self):
        def way(x):
            return part((x, 100.0, WEST), (x + 34, 100.0, EAST), (x + 33, 96.0, EAST + 10), (x + 33, 104.0, EAST - 10))
        anchor = turnout(300.0, 300.0, 1)
        old = self.graph(way(100.0) + anchor)
        new = self.graph(way(110.2) + anchor)          # one half now lies where the other was
        like.apply(new, old)
        halves = core.three_way_parts(new["nodes"])
        self.assertEqual(len(halves), 1)
        self.assertEqual(sum(d["kind"] == "switch" for d in new["nodes"].values()), 3)

    def test_removing_a_switch_keeps_a_hidden_track_hidden(self):
        g = self.graph(turnout(80.0, 100.0, 1) + turnout(100.0, 100.0, 1) + turnout(120.0, 100.0, 1))
        label = g["nodes"]["S110.0_100.0z0.0"]["label"]
        edits.apply_edits(g, [dict(op="hidden", tracks=[dict(cm=[110, 100], leg="B")]),
                              dict(op="remove", switches=[label])])
        self.assertTrue(any(e["hidden"] for e in g["edges"]))


class Hidden(Folder):
    def graph(self, *tracks, **ed):
        g = G.read(self.any)
        edits.apply_edits(g, [dict(op="hidden", tracks=list(tracks), **ed)])
        return g

    def test_the_track_on_that_leg_is_hidden(self):
        g = self.graph(dict(cm=[110, 100], leg="B"))
        (e,) = [e for e in g["edges"] if e["hidden"]]
        self.assertEqual({e["u"], e["v"]}, {"S110.0_100.0z0.0", "S160.0_100.0z0.0"})

    def test_bad_entries_stop(self):
        for track in (dict(cm=[110, 100]), dict(cm=[0, 0], leg="B"), dict(cm=[110, 100], leg="D"),
                      dict(cm=[110, 100], leg="B", what=1), dict(cm="x", leg="B")):
            with self.assertRaises(SchematicError, msg=track):
                self.graph(track)


class Command(Folder):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_plan_reads_an_any_file(self):
        (self.tmp / "map.json").write_text(json.dumps({"Main*": "Mainline"}))
        code, out, err = self.run_cli("plan", self.any, self.tmp / "g.json", "--district-map", self.tmp / "map.json",
                                      "--leave-out", "Loose*")
        self.assertEqual(code, 0, err)
        g = json.loads((self.tmp / "g.json").read_text())
        self.assertEqual(sorted(d["label"] for d in g["nodes"].values() if d["kind"] == "switch"), ["T0", "T2", "T3"])
        self.assertIn("left out: 1 parts", out)

    def test_the_report_leaves_layers_out_and_names_them(self):
        code, out, err = self.run_cli("anyplan", self.any, "--report", "--leave-out", "Lower*")
        self.assertEqual(code, 0, err)
        self.assertIn("4 track parts (3 left out)", out)

    def test_options_of_the_other_kind_of_input_stop(self):
        for args in (("plan", self.any, self.tmp / "g.json", "--parts", "p.json"),
                     ("plan", self.tmp / "x.xml", self.tmp / "g.json", "--leave-out", "A"),
                     ("anyplan", self.any, "--parts", self.tmp / "p.json", "--leave-out", "Loose*")):
            code, _, err = self.run_cli(*args)
            self.assertNotEqual(code, 0, args)
            self.assertFalse((self.tmp / "g.json").exists())

    def test_a_bad_district_map_stops(self):
        (self.tmp / "map.json").write_text("[1]")
        code, _, err = self.run_cli("plan", self.any, self.tmp / "g.json", "--district-map", self.tmp / "map.json")
        self.assertNotEqual(code, 0)
        self.assertIn("district map", err)


if __name__ == "__main__":
    unittest.main()
