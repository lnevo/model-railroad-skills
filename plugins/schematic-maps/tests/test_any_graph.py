"""`schematic plan PLAN.any`: the graph built from made-up bytes, track only; no real plan is read."""
import io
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
from schematic import cli, core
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
