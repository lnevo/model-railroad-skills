"""The JMRI tables of the example railroad (schematic.tables), from its plan and the facts in its overrides."""
import functools
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

import helpers
from schematic import cli, jmri_xml, sheet, tables
from schematic.core import SchematicError
from schematic.signal_systems import KINDS, SYSTEMS


@functools.cache
def plan():
    return tables.read_plan(helpers.graph(), "example", helpers.data_with_signals())


def facts(**changed):
    opts = sheet.options("example", helpers.data_with_signals(), preferences=False)
    return tables.read_facts(opts | changed, plan())


def made(**changed):
    return tables.tables(plan(), facts(**changed))


def by_user(root, section, *tags):
    return {jmri_xml.user_name(el): el for el in jmri_xml.beans(root, section, *tags)}


class Example(unittest.TestCase):
    def test_every_block_has_its_length_and_sensor(self):
        root = made()
        blocks = {jmri_xml.user_name(b): b for b in jmri_xml.beans(root, "blocks", "block") if b.get("length")}
        self.assertEqual(len(blocks), 36)
        self.assertNotIn("OS 6", blocks)                            # its four corners instead
        self.assertEqual([n for n in blocks if n.startswith("OS 6")], ["OS 6a", "OS 6b", "OS 6c", "OS 6d"])
        self.assertEqual(blocks["Track Summit"].get("length"), "2760.0")    # one helix track, drawn on two levels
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


if __name__ == "__main__":
    unittest.main()
