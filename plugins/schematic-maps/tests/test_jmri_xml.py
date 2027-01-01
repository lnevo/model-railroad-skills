"""The form of a JMRI tables file (schematic.jmri_xml), on a few beans of the made-up example."""
import re
import unittest
import xml.etree.ElementTree as ET

import helpers  # noqa: F401  the plugin on the module path
from schematic import jmri_xml as jx
from schematic.core import SchematicError

LOOK = {"occupiedsense": "2", "trackcolor": "darkGray", "occupiedcolor": "red", "extracolor": "white"}
NAMES = jx.StartNames("IQ$PHE:Start", "IQC$PHE:Start", "IQDA$PHE:Start", "Set on start", re.compile(r"IQ\w*\$PHE:"))


def tables(*sections):
    root = ET.Element("layout-config")
    for tag, cls in sections:
        jx.sub(root, tag, **{"class": cls})
    return root


def names(els):
    return [jx.system_name(el) or el.tag for el in els]


class Order(unittest.TestCase):
    def test_numbers_in_a_name_compare_as_numbers_and_a_prefix_first(self):
        self.assertEqual(sorted(["IS:B2", "IB10a", "IB10", "IS:A", "IB2"], key=jx.alphanum_key),
                         ["IB2", "IB10", "IB10a", "IS:A", "IS:B2"])

    def test_beans_take_store_order_and_settings_keep_their_place(self):
        root = ET.fromstring("<layout-config><turnouts><operations /><turnout><systemName>IT10</systemName></turnout>"
                             "<defaultclosedspeed /><turnout><systemName>IT9</systemName></turnout></turnouts>"
                             "</layout-config>")
        jx.jmri_sort(root)
        self.assertEqual(names(root[0]), ["operations", "IT9", "defaultclosedspeed", "IT10"])


class Beans(unittest.TestCase):
    def test_blocks_are_written_twice_after_the_section_s_settings(self):
        root = tables(jx.BLOCKS, jx.LAYOUT_BLOCKS)
        jx.sub(root[0], "defaultspeed", "Normal")
        made = [jx.block_beans(f"IB{n}", f"ILB{n}", user, "", 254.0, sensor, LOOK)
                for n, user, sensor in ((10, "Track 1-H2", None), (9, "OS 2", "BS 2"))]
        jx.fill(root[0], [m[0] for m in made], [m[1] for m in made])
        jx.fill(root[1], [m[2] for m in made])
        self.assertEqual([(n, jx.sort_group(el), el.get("length")) for n, el in zip(names(root[0]), root[0])],
                         [("defaultspeed", "bean", None), ("IB9", "block-names", None), ("IB10", "block-names", None),
                          ("IB9", "block", "254.0"), ("IB10", "block", "254.0")])
        self.assertEqual([(jx.user_name(el), el.get("occupancysensor")) for el in root[1]],
                         [("OS 2", "BS 2"), ("Track 1-H2", None)])
        jx.check_names(root)                # a block's two elements are one bean
        held = names(root[0])
        root[0][1:] = [root[0][i] for i in (2, 1, 4, 3)]
        jx.jmri_sort(root)                  # each pass is sorted on its own
        self.assertEqual(names(root[0]), held)
        self.assertEqual([el.get("length") for el in root[0]], [None, None, None, "254.0", "254.0"])

    def test_a_mast_is_written_by_its_system_name(self):
        head, hidden = (jx.mast_bean(f"IF${kind}:basic:one-low({on})", "Mast 2R", "")
                        for kind, on in (("shsm", "IH1"), ("vsm", "$1")))
        self.assertEqual([(m.tag, m.find("unlit").get("allowed")) for m in (head, hidden)],
                         [("signalmast", "no"), ("virtualsignalmast", "yes")])
        with self.assertRaisesRegex(SchematicError, "mast 'Mast 2R': system name 'IF1' is neither"):
            jx.mast_bean("IF1", "Mast 2R", "")


class StartLogixNG(unittest.TestCase):
    def test_the_actions_run_in_their_order_after_the_file_s_own_logixng(self):
        root = tables(jx.LOGIXNGS, jx.CONDITIONALNGS, jx.DIGITAL_ACTIONS)
        jx.sub(jx.sub(root[0], "LogixNG"), "systemName", "IQ1")
        jx.sub(root[0], "Clipboard")
        actions = [jx.start_action("sensor", "IQDA$PHE:S2", "IS2", "Inactive"),
                   jx.start_action("turnout", "IQDA$PHE:T1", "IT1", "Thrown")]
        jx.start_logixng(root, actions, NAMES)
        self.assertEqual([names(sec) for sec in root],
                         [["IQ1", "IQ$PHE:Start", "Clipboard"], ["IQC$PHE:Start"],
                          ["IQDA$PHE:Start", "IQDA$PHE:S2", "IQDA$PHE:T1"]])
        self.assertEqual([[c.text for c in s] for s in root[2][0].find("Actions")],
                         [["A1", "IQDA$PHE:S2"], ["A2", "IQDA$PHE:T1"]])
        self.assertEqual((actions[1].tag, actions[1].findtext("namedBean/name"), actions[1].findtext("state/enum")),
                         ("ActionTurnout", "IT1", "Thrown"))
        with self.assertRaisesRegex(SchematicError, "hold the startup LogixNG's names already"):
            jx.start_logixng(root, [], NAMES)

    def test_tables_without_a_logixng_section_stop(self):
        with self.assertRaisesRegex(SchematicError, "no LogixNGConditionalNGs section"):
            jx.start_logixng(tables(jx.LOGIXNGS, jx.DIGITAL_ACTIONS), [], NAMES)


class Names(unittest.TestCase):
    def setUp(self):
        self.root = tables(jx.INTERNAL_TURNOUTS, jx.LAYOUT_BLOCKS, jx.MASTS)
        self.root[0].append(jx.bean("turnout", {}, "IT1", "Switch 1", ""))
        self.root[1].append(jx.block_beans("IB1", "ILB1", "OS 1", "", 100.0, None, LOOK)[2])
        self.root[2].append(jx.mast_bean("IF$vsm:basic:one-low($1)", "Mast 2R", ""))

    def test_a_name_given_twice_in_one_kind_stops(self):
        self.root[0].append(jx.bean("turnout", {}, "IT2", "Switch 1", ""))
        with self.assertRaisesRegex(SchematicError, "names given twice: turnout 'Switch 1' x2"):
            jx.check_names(self.root)

    def test_what_a_panel_binds_that_is_no_bean_is_listed_by_band(self):
        lower = {"turnouts": {"1": "Switch 1"}, "os": {"1": "OS 1"}, "masts": [{"mast": "Mast 2R"}]}
        self.assertEqual(jx.unbound(self.root, {"Lower": lower}, {"OS 1"}), [])
        upper = {"turnouts": {"21": "Switch 21"}, "blocks": {"e1": ["Track 21-22"]},
                 "xover_blocks": {"DX": {"A": "OS 6a", "B": "OS 1"}, "DY": "one"}, "masts": [{"mast": "Mast 22L"}]}
        self.assertEqual(jx.unbound(self.root, {"Lower": lower, "Upper": upper}, {"Track 5"}), [
            "Upper: turnouts ['Switch 21'], blocks ['OS 6a', 'Track 21-22'], masts ['Mast 22L']",
            "the panel draws blocks ['Track 5']"])


if __name__ == "__main__":
    unittest.main()
