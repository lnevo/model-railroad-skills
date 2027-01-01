"""The JMRI tables of the example railroad (schematic.tables), from its plan and the facts in its overrides."""
import contextlib
import functools
import io
import json
import os
import shutil
import subprocess
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

import helpers
import xover_legs
from schematic import cli, jmri_xml, sheet, slots, tables, tables_panel
from schematic.core import SchematicError
from schematic.signal_systems import KINDS, SYSTEMS

JMRI = Path("/Applications/JMRI/xml")
SCHEMA = JMRI / "schema/layout-5-5-5.xsd"


@functools.cache
def plan():
    return tables.read_plan(helpers.graph(), "example", helpers.data_with_signals())


def facts(**changed):
    opts = sheet.options("example", helpers.data_with_signals(), preferences=False)
    return tables.read_facts(opts | changed, plan())


def made(**changed):
    return tables.tables(plan(), facts(**changed))[0]


def by_user(root, section, *tags):
    return {jmri_xml.user_name(el): el for el in jmri_xml.beans(root, section, *tags)}


class Example(unittest.TestCase):
    def test_every_block_has_its_length_and_sensor(self):
        root = made()
        blocks = {jmri_xml.user_name(b): b for b in jmri_xml.beans(root, "blocks", "block") if b.get("length")}
        self.assertEqual(len(blocks), 36)
        self.assertNotIn("OS 6", blocks)                            # its four corners instead
        self.assertEqual([n for n in blocks if n.startswith("OS 6")], ["OS 6a", "OS 6b", "OS 6c", "OS 6d"])
        self.assertEqual(blocks["Track Summit"].get("length"), "4284.0")    # a helix drawn on two levels, 60 in between
        self.assertEqual(blocks["OS 12"].get("length"), "426.0")    # the short links beside it are part of it
        sensors = by_user(root, "sensors", "sensor")
        self.assertEqual(jmri_xml.system_name(sensors["OS 2 occupied"]), "M2S200")
        self.assertEqual(jmri_xml.system_name(sensors["Track 11 Spur occupied"]), "IS:BLOCK:TRACK-11-SPUR")
        self.assertEqual({b.findtext("occupancysensor") for b in blocks.values()} - set(sensors), set())

    def test_turnouts_go_to_their_connection_with_their_feedback(self):
        root = made()
        got = {jmri_xml.section_key(sec)[1]: {jmri_xml.user_name(t): t for t in sec.findall("turnout")}
               for sec in root.findall("turnouts")}
        mqtt, lcc, internal = (got[tables.CONNECTIONS[k]["T"][1]] for k in ("mqtt", "lcc", "internal"))
        self.assertEqual((list(mqtt), list(lcc), len(internal)), (["Switch 2", "Switch 6"], ["Switch 21"], 9))
        self.assertEqual([mqtt["Switch 6"].get(k) for k in ("feedback", "sensor1", "sensor2")],
                         ["TWOSENSOR", "Switch 6 thrown", "Switch 6 closed"])
        self.assertEqual(mqtt["Switch 2"].get("feedback"), "ONESENSOR")
        self.assertEqual(internal["Switch 1"].get("feedback"), "DIRECT")

    def test_only_what_is_internal_is_set_at_start(self):
        root = made()
        targets = {a.findtext("namedBean/name"): a.findtext("state/enum")
                   for a in root.find("LogixNGDigitalActions") if a.tag != "DigitalMany"}
        self.assertEqual({name[:2] for name in targets}, {"IS", "IT"})
        self.assertEqual((targets["IS:BLOCK:OS-1"], targets["IT:SWITCH:1"], len(targets)), ("Inactive", "Closed", 42))

    def test_the_facts_are_optional_but_the_train(self):
        root = made(connections={}, devices={})
        self.assertEqual([len(root.findall(s)) for s in ("sensors", "turnouts")], [1, 1])
        with self.assertRaisesRegex(SchematicError, '"train_cm": 150, not None'):
            tables.train_cm({})

    def test_one_detector_may_report_several_blocks(self):
        root = made(devices={"sensors": {"OS 6a": "M2S9", "OS 6b": "M2S9"}})
        full = {jmri_xml.user_name(b): b.findtext("occupancysensor") for b in jmri_xml.beans(root, "blocks", "block")
                if b.get("length")}
        self.assertEqual((full["OS 6a"], full["OS 6b"]), ("OS 6a occupied", "OS 6a occupied"))

    def test_wrong_facts_stop(self):
        for message, changed in (
                ("signal_system 'x' is none of basic, ", {"signal_system": "x"}),
                ("'M2': 'loconet' is not a JMRI connection prefix", {"connections": {"M2": "loconet"}}),
                ("the plan has no switch 99", {"devices": {"turnouts": {"99": "IT1"}}}),
                ("the plan has no block Track 9", {"devices": {"sensors": {"Track 9": "IS1"}}}),
                (r"'NT5' is not the system name of a turnout .* on a connection given \(I, M2, L\)",
                 {"devices": {"turnouts": {"6": "NT5"}}}),
                ("'M2T5' is not the system name of a sensor", {"devices": {"sensors": {"OS 1": "M2T5"}}}),
                ("'M2S1' is given for both", {"devices": {"feedback": {"6": ["M2S1", "M2S1"]}}}),
                ("'M2S1' is also the occupancy sensor",
                 {"devices": {"feedback": {"6": ["M2S1"]}, "sensors": {"OS 1": "M2S1"}}}),
                ("'LT5' needs the two events of an LCC turnout", {"devices": {"turnouts": {"6": "LT5"}}}),
                ("devices feedback 6: give a list of one sensor", {"devices": {"feedback": {"6": "M2S1"}}})):
            with self.subTest(message), self.assertRaisesRegex(SchematicError, message):
                made(**changed)


class Signals(unittest.TestCase):
    def test_a_mast_of_each_kind(self):
        masts = by_user(made(), "signalmasts", "signalmast", "virtualsignalmast")
        self.assertEqual([jmri_xml.system_name(masts[m]) for m in ("Mast 5", "Mast 12LA", "Mast 2R", "Bumper 8 Spur")],
                         ["IF$shsm:basic:one-searchlight(IH:5)", "IF$shsm:basic:one-low(IH:12LA)",
                          "IF$shsm:basic:two-searchlight(IH:2R:1)(IH:2R:2)", "IF$vsm:basic:one-low($0001)"])

    def test_another_system_changes_types_heads_speed_and_aspects_only(self):
        basic = made()
        for name, system in SYSTEMS.items():
            with self.subTest(name):
                self.assertEqual(tuple(system.masts), KINDS)
                root = made(signal_system=name)
                self.assertEqual(set(by_user(root, "signalmasts", "signalmast")),
                                 set(by_user(basic, "signalmasts", "signalmast")))
                self.assertEqual({t.findtext("defaultthrownspeed") for t in root.findall("turnouts")}, {system.thrown})
        masts = by_user(made(signal_system="CSX-1998-three-heads"), "signalmasts", "signalmast")
        self.assertTrue(jmri_xml.system_name(masts["Mast 2R"]).endswith("CLS-3-3-3-hi(IH:2R:1)(IH:2R:2)(IH:2R:3)"))
        masts = by_user(made(signal_system="BNSF-1996"), "signalmasts", "signalmast", "virtualsignalmast")
        off = {n: [a.text for a in m.iter("disabledAspect")] for n, m in masts.items()}
        self.assertEqual((off["Mast 5"], off["Bumper 8 Spur"], off["Mast 2R"]), (["Restricting"], ["Restricting"], []))


class Panel(unittest.TestCase):
    """The Layout Editor panel of the same file, as JMRI reads it."""

    def test_it_binds_every_block_turnout_and_mast(self):
        root = made()
        panels = root.findall("LayoutEditor")
        self.assertEqual([p.get("name") for p in panels], ["Pine Hollow & Eastern"])
        tracks = panels[0].findall("layoutturnout") + panels[0].findall("tracksegment")
        blocks = {t.get(k) for t in tracks for k in ("blockname", "blockbname", "blockcname", "blockdname")} - {None}
        self.assertEqual(blocks, set(by_user(root, "layoutblocks", "layoutblock")))
        self.assertEqual({t.get("turnoutname") for t in panels[0].findall("layoutturnout")},
                         set(by_user(root, "turnouts", "turnout")))
        masts = set(by_user(root, "signalmasts", "signalmast", "virtualsignalmast"))
        self.assertEqual({m["mast"] for m in slots.Index(panels[0]).masts()}, masts)
        hidden = {m.get("signalmast"): m.get("hidden") == "yes" for m in panels[0].findall("signalmasticon")}
        self.assertEqual(hidden, {m: m.startswith("Bumper ") for m in masts})

    def test_a_mast_of_each_kind_is_in_its_slot_with_any_system(self):
        want = {"Mast 2R": ("turnout", "Track Summit", ["OS 1"]),       # the helix, one block on both levels
                "Mast 3LB": ("turnout", "Track 2-6 2", ["OS 2"]),
                "Mast 7LA": ("turnout", "Track 3-6 1", ["OS 6b"]),      # a corner of the double crossover
                "Mast 12LB": ("turnout", "OS 12", ["OS 11"]),           # a short link, part of an OS block
                "Mast 5": ("anchor", "Track 5 Loop 2", ["Track 5 Loop 1"]),
                "Bumper 8 Spur": ("end bumper", "Track 8 Spur", [])}
        for system in SYSTEMS:
            with self.subTest(system):
                got = {m["mast"]: (m["kind"], m["facing"], list(m["protects"]))
                       for m in slots.Index(made(signal_system=system).find("LayoutEditor")).masts()}
                self.assertEqual({m: got[m] for m in want}, want)

    def test_two_switches_of_one_number_are_one_turnout(self):
        """Crossover 3 is drawn as one; the halves of 5, without their letters, as two turnouts of one name."""
        with TemporaryDirectory() as folder:
            graph, facts_file, out = (Path(folder) / n for n in ("graph.json", "x.plan_overrides.json", "tables.xml"))
            graph.write_text(json.dumps(xover_legs.graph({"X5A": "5", "X5B": "5"})))
            facts_file.write_text(json.dumps({"_layer": 1, "train_cm": 100}))
            tables.write(graph, "x", folder, out)
            root = ET.parse(out).getroot()
        drawn = [t.get("turnoutname") for t in root.find("LayoutEditor").findall("layoutturnout")]
        self.assertEqual(sorted(drawn), ["Switch 3", "Switch 5", "Switch 5"])
        self.assertEqual(set(by_user(root, "turnouts", "turnout")), set(drawn))

    def rewritten(self, preferences=None, title=("", "")):
        """The example's file with more `preferences`, `title` put for another in its layer files, and what it says."""
        with TemporaryDirectory() as folder:
            data, graph, out = Path(folder) / "data", Path(folder) / "graph.json", Path(folder) / "tables.xml"
            shutil.copytree(helpers.data_with_signals(), data)
            for path in data.glob("*.json"):
                path.write_text(path.read_text().replace(*title) if title[0] else path.read_text())
            prefs = data / "example.preferences.json"
            prefs.write_text(json.dumps(json.loads(prefs.read_text()) | (preferences or {})))
            graph.write_text(json.dumps(helpers.graph()))
            log = tables.write(graph, "example", data, out)
            return slots.Index(ET.parse(out).getroot().find("LayoutEditor")).masts(), log

    def test_two_levels_may_share_their_first_word(self):
        named, _log = self.rewritten({"band_order": ["Upper"]}, ("Lower level", "Upper deck"))
        self.assertEqual({m["mast"]: m["facing"] for m in named},
                         {m["mast"]: m["facing"] for m in slots.Index(made().find("LayoutEditor")).masts()})

    def test_a_label_with_no_clean_spot_is_left_off_and_said(self):
        masts, log = self.rewritten({"rotate_bands": ["Lower"]})
        self.assertEqual(len(masts), 29)
        self.assertIn("panel: le labels: label 'TO UPPER LEVEL' lies on a track (left out)", "\n".join(log))

    def test_a_half_to_wire_reversed_is_said(self):
        with TemporaryDirectory() as folder:
            graph = Path(folder) / "graph.json"
            graph.write_text(json.dumps(xover_legs.graph()))
            (Path(folder) / "x.plan_overrides.json").write_text(json.dumps({"_layer": 1, "train_cm": 100}))
            log = tables.write(graph, "x", folder, Path(folder) / "tables.xml")
        self.assertRegex("\n".join(log), "switch 5B .*wire its machine reversed")

    def test_it_has_the_plan_s_name_when_the_sheet_has_no_title(self):
        opts = sheet.options("example", helpers.data_with_signals(), preferences=False)
        self.assertEqual(tables_panel.title_of(opts, "example"), "example")

    @unittest.skipUnless(SCHEMA.exists() and shutil.which("xmllint"), "needs JMRI and xmllint")
    def test_the_file_is_valid_by_jmri_s_schema(self):
        with TemporaryDirectory() as folder:
            out, catalog = Path(folder) / "tables.xml", Path(folder) / "catalog.xml"
            out.write_bytes(tables.text(made()))
            catalog.write_text('<catalog xmlns="urn:oasis:names:tc:entity:xmlns:xml:catalog"><rewriteURI '      # no network
                               f'uriStartString="http://jmri.org/xml/" rewritePrefix="{JMRI.as_uri()}/"/></catalog>')
            got = subprocess.run(["xmllint", "--nonet", "--noout", "--schema", str(SCHEMA), str(out)],
                                 capture_output=True, text=True, env=dict(os.environ, XML_CATALOG_FILES=str(catalog)))
            self.assertEqual(got.returncode, 0, got.stderr)


class Command(unittest.TestCase):
    def test_the_file_and_the_logic_of_a_store(self):
        with TemporaryDirectory() as folder:
            graph, out, store = (Path(folder) / n for n in ("graph.json", "tables.xml", "store.xml"))
            graph.write_text(json.dumps(helpers.graph()))
            args = ["tables", str(graph), "example", str(out), "--data", str(helpers.data_with_signals())]
            self.assertEqual(cli.run(args), 0)
            first = out.read_bytes()
            self.assertTrue(first.startswith(jmri_xml.PROLOG))
            root = ET.fromstring(first)
            self.assertEqual(len(jmri_xml.beans(root, "signalmastlogics", "signalmastlogic")), 0)
            logic = ET.SubElement(root.find("signalmastlogics"), "signalmastlogic", source="Mast 2R")
            ET.SubElement(logic, "destinationMast", destination="Mast 7RA")
            store.write_bytes(ET.tostring(root))
            self.assertEqual(cli.run([*args, "--logic", str(store)]), 0)
            got = jmri_xml.beans(ET.parse(out).getroot(), "signalmastlogics", "signalmastlogic")
            self.assertEqual([x.get("source") for x in got], ["Mast 2R"])

    def test_a_piece_that_cannot_be_drawn_is_warned_of(self):
        """An oval with a siding, and a track of its own that the layout cannot place."""
        nodes = helpers.graph()["nodes"].values()
        switch = next(d for d in nodes if d["kind"] not in ("end", "dx"))
        end = next(d for d in nodes if d["kind"] == "end")
        ways = (("1", "B", "2", "B", 150.0, True), ("1", "C", "2", "C", 150.0, False),
                ("2", "A", "1", "A", 400.0, True), ("X1", "E", "X2", "E", 200.0, False))
        edges = [dict(helpers.graph()["edges"][0], id=f"e{i}", u=u, up=up, v=v, vp=vp, cm=cm, main=main, link=False,
                      names=[]) for i, (u, up, v, vp, cm, main) in enumerate(ways)]
        oval = {"nodes": {"1": dict(switch, label="1"), "2": dict(switch, label="2"),
                          "X1": dict(end, label=""), "X2": dict(end, label="")}, "edges": edges}
        with TemporaryDirectory() as folder, contextlib.redirect_stderr(io.StringIO()) as err:
            graph, facts_file = Path(folder) / "graph.json", Path(folder) / "oval.plan_overrides.json"
            graph.write_text(json.dumps(oval))
            facts_file.write_text(json.dumps({"_layer": 1, "train_cm": 50}))
            self.assertEqual(cli.run(["tables", str(graph), "oval", str(Path(folder) / "tables.xml"), "--data",
                                      folder]), 0)
        self.assertRegex(err.getvalue(), "warning: .*: not drawn, .*its blocks and switches are not in the tables")

    def test_a_boundary_off_the_mileposts_names_their_overrides(self):
        opts = sheet.options("example", helpers.data_with_signals(), preferences=False)
        del opts["milepost_origin"]
        with unittest.mock.patch.object(sheet, "options", return_value=opts), \
                self.assertRaisesRegex(SchematicError, "cannot be numbered: .*milepost_origin"):
            tables.read_plan(helpers.graph(), "example", helpers.data_with_signals())


if __name__ == "__main__":
    unittest.main()
