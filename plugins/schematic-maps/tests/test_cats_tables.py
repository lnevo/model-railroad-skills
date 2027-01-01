"""The CATS bindings of the tables (schematic.cats_tables): a CATS panel of the same plan on the same devices."""
import contextlib
import functools
import io
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

import helpers
import xover_legs
from schematic import cats, cats_grid, cats_tables, cli, sheet, tables
from schematic.core import SchematicError
from schematic.signal_systems import SYSTEMS
from test_tables import facts, plan

TEMPLATES = [ET.Element("SIGNALTEMPLATE", TEMPLATENAME=name) for name in ("single", "double")]


@functools.cache
def crossings():
    """(plan, facts) of the railroad whose crossover halves join by leg B or C."""
    with TemporaryDirectory() as folder:
        graph = Path(folder) / "graph.json"
        graph.write_text(json.dumps(xover_legs.graph()))
        (Path(folder) / "x.plan_overrides.json").write_text(json.dumps({"_layer": 1, "train_cm": 100}))
        got = tables.read_plan(graph, "x", folder)
        return got, tables.read_facts(sheet.options("x", folder, preferences=False), got)


def made(got, given):
    """(the tables, the bindings, the notes) of plan `got` with the facts `given`."""
    root = tables.tables(got, given)[0]
    return (root, *cats_tables.bindings(root, got.drawing, got.masts, given.system))


def beyond(P, cell, edge):
    """The block across `edge` of `cell`."""
    far, back = P.shared.get((cell, edge)) or cats_grid.neighbour(cell, edge)
    return next(P.names[P.find(b)] for t, b in P.cells[far].items() if back in cats.ENDS[t])


class OnThePanel(unittest.TestCase):
    def each(self):
        for name, (got, given) in {"example": (plan(), facts()), "crossovers": crossings()}.items():
            root, b, _notes = made(got, given)
            for scale in (1, 2):
                with self.subTest(name, scale=scale):
                    yield got, root, b, cats.panel(got.drawing.bands, scale=scale, bindings=b)

    def test_every_block_switch_and_mast_is_bound(self):
        for got, _root, _b, P in self.each():
            self.assertEqual(cats.faults(P, None), [])
            doc = cats.to_xml(P, header=TEMPLATES)
            named = {e.get("NAME"): e for e in doc.iter("BLOCK")}
            self.assertEqual({n for n, e in named.items() if e.find("OCCUPIEDSPEC") is not None}, set(got.blocks))
            self.assertEqual({n for n in named if n not in got.blocks}, {"OS 6 X"} & set(named))
            for route in doc.iter("ROUTEINFO"):
                said = {e.tag: e.findtext("IOSPEC") for e in route}
                want = "close" if route.get("NORMAL") else "throw"
                self.assertEqual(said, {"ROUTECOMMAND": want, "SELECTEDREPORT": want})
            self.assertEqual({e.find("ROUTEINFO/ROUTECOMMAND/IOSPEC").get("USER_NAME") for e in doc.iter("SWITCHPOINTS")},
                             {f"Switch {n}" for n in got.switches})

    def test_each_mast_stands_between_its_blocks_and_hidden_ones_are_left_out(self):
        for got, _root, _b, P in self.each():
            layer = got.drawing.layer.bands
            want = {f"Mast {m['name']}": (m["protects"] or layer[m["band"]]["os"][m["node"]],
                                          layer[m["band"]]["blocks"][m["strand"]][0]) for m in got.masts["home"]}
            want |= {f"Mast {x['name']}": (x["protects"], x["facing"]) for x in got.masts["intermediates"]}
            edges = cats.boundaries(P)
            self.assertEqual({s["name"]: (P.names[edges[at]], beyond(P, *at)) for at, s in P.signals.items()}, want)

    def test_a_switch_is_closed_on_the_legs_the_jmri_panel_has(self):
        for got, root, b, _P in self.each():
            le = root.find("LayoutEditor")
            block_of = {s.get("ident"): s.get("blockname") for s in le.findall("tracksegment")}
            jmri, mine = {}, {}
            for t in le.findall("layoutturnout"):
                on = {leg: block_of[t.get(f"connect{leg.lower()}name")] for leg in "ABCD"
                      if t.get(f"connect{leg.lower()}name")}
                closed = ("AB", "CD") if "D" in on else ("AB",) if t.get("continuing") == "2" else ("AC",)
                jmri.setdefault(t.get("turnoutname"), set()).update(frozenset(on[leg] for leg in w) for w in closed)
            for _title, band, _o in got.drawing.bands:
                for d in band["nodes"].values():
                    if d["kind"] not in ("switch", "dx"):
                        continue
                    entry, legs = b["switches"][d["label"]], d["ins"] | d["outs"]
                    for way in ("AB", "DC") if d["kind"] == "dx" else ("A" + entry["normal"],):
                        user = entry["routes"][entry["normal"]]["ROUTECOMMAND"]["USER_NAME"]
                        mine.setdefault(user, set()).add(frozenset(b["tracks"][legs[leg]] for leg in way))
            self.assertEqual(mine, jmri)


class Names(unittest.TestCase):
    def test_devices_of_each_connection(self):
        _root, b, _notes = made(plan(), facts(
            connections={"M2": "mqtt", "L": "lcc"},
            devices={"turnouts": {"6": "M2T60", "21": "LT1.2.3.4.5.6.7.8;1.2.3.4.5.6.7.9"},
                     "sensors": {"OS 6a": "M2S9", "OS 6b": "M2S9"}}))
        device = {n: [b["switches"][n]["routes"]["B"]["ROUTECOMMAND"][k] for k in ("JMRIPREFIX", "DECADDR")]
                  for n in ("1", "6", "21")}
        self.assertEqual(device, {"1": ["IT", ":SWITCH:1"], "6": ["M2T", "60"],
                                  "21": ["LT", "1.2.3.4.5.6.7.8;1.2.3.4.5.6.7.9"]})
        self.assertEqual(b["blocks"]["OS 6a"], b["blocks"]["OS 6b"])
        self.assertEqual(b["blocks"]["OS 6a"]["occupied"],
                         {"DECADDR": "9", "JMRIPREFIX": "M2S", "USER_NAME": "OS 6a occupied", "command": "close"})

    def test_a_system_with_no_cats_template_is_said_and_not_bound(self):
        for name in SYSTEMS:
            _root, b, notes = made(plan(), facts(signal_system=name))
            given = {m.get("template") for m in b["masts"].values()}
            said = any("no CATS signal template for " in n for n in notes)
            self.assertEqual((given, said), ({"single", "double"}, False) if name == "basic" else ({None}, True), name)

    def test_bindings_of_another_plan_stop(self):
        _root, b, _notes = made(plan(), facts())
        for changed, message in (({"tracks": {"e99": "Track 9"}}, "bindings name track e99, which no drawn band has"),
                                 ({"tracks": {"e0": ""}}, "give a block name for each track id"),
                                 ({"masts": {"2R": {"place": {"track": "e0"}}}}, "mast 2R: its place needs")):
            with self.subTest(message), self.assertRaisesRegex(SchematicError, message):
                cats.panel(plan().drawing.bands, bindings=b | changed)


class Command(unittest.TestCase):
    def test_the_option_writes_them_and_cats_reads_them(self):
        with TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as out:
            graph, t, b, panel = (str(Path(folder) / n) for n in ("g.json", "t.xml", "b.json", "p.xml"))
            Path(graph).write_text(json.dumps(helpers.graph()))
            data = ["--data", str(helpers.data_with_signals())]
            self.assertEqual(cli.run(["tables", graph, "example", t, *data]), 0)
            alone = Path(t).read_bytes()
            self.assertEqual(cli.run(["tables", graph, "example", t, *data, "--cats-bindings", b]), 0)
            self.assertEqual(Path(t).read_bytes(), alone)
            self.assertEqual(cli.run(["cats", panel, *data, f"{graph}:example", "--bindings", b]), 0)
            doc = ET.parse(panel).getroot()
        held = {e.get("TEMPLATENAME"): int(e.get("TEMPLATEHEADS")) for e in doc.iter("SIGNALTEMPLATE")}
        self.assertEqual(held, {"single": 1, "double": 2})
        self.assertEqual({e.text for e in doc.iter("PHYSIGNAL")}, set(held))
        self.assertIn("bound: 36 block sensors, 15 switch points, 22 masts", out.getvalue())


if __name__ == "__main__":
    unittest.main()
