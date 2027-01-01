"""Discovered Signal Mast Logic taken out of a Store and merged into tables (schematic.jmri_sml)."""
import unittest
import xml.etree.ElementTree as ET

import helpers  # noqa: F401  the plugin on the module path
from schematic import jmri_sml
from schematic.core import SchematicError

MASTS = """<signalmast><systemName>IF$shsm:basic:one-low(IH1)</systemName><userName>Mast 2R</userName>%s
<unlit allowed="no" /></signalmast>
<virtualsignalmast><systemName>IF$vsm:basic:one-low($1)</systemName><userName>Bumper 2</userName></virtualsignalmast>"""
LOGIC = '<signalmastlogic source="Mast 2R"><destinationMast destination="Bumper 2" /></signalmastlogic>'


def tables(props="", logic="", masts=MASTS):
    return ET.fromstring(f"<layout-config><signalmasts>{masts % props}</signalmasts><signalmastlogics>"
                         f"<logicDelay>500</logicDelay>{logic}</signalmastlogics></layout-config>")


class Discovered(unittest.TestCase):
    def setUp(self):
        self.store = tables("<properties><property /></properties>", LOGIC)
        self.logics, self.props = jmri_sml.read_discovered(jmri_sml.discovered_from_store(self.store), "d.xml")

    def test_a_store_s_logic_goes_into_tables_built_without_it(self):
        root = tables()
        self.assertEqual(jmri_sml.missing_logic(root), ["Mast 2R", "Bumper 2"])
        jmri_sml.merge_discovered(root, self.logics, self.props)
        self.assertEqual(jmri_sml.missing_logic(root), [])
        self.assertEqual([el.tag for el in root.find("signalmastlogics")], ["logicDelay", "signalmastlogic"])
        self.assertEqual([el.tag for el in root.find("signalmasts/signalmast")],
                         ["systemName", "userName", "properties", "unlit"])
        with self.assertRaisesRegex(SchematicError, "hold logic already"):
            jmri_sml.merge_discovered(root, self.logics, self.props)

    def test_logic_for_a_mast_the_tables_lack_stops(self):
        root = tables(masts=MASTS.replace("Bumper 2", "Bumper 3"))
        with self.assertRaisesRegex(SchematicError, r"names masts the tables do not hold \(Bumper 2\)"):
            jmri_sml.merge_discovered(root, self.logics, self.props)

    def test_a_store_without_logic_or_a_document_of_another_form_stops(self):
        with self.assertRaisesRegex(SchematicError, "holds no Signal Mast Logic"):
            jmri_sml.discovered_from_store(tables())
        for body, why in (("<other />", "not <discovered-sml>"),
                          (f"<discovered-sml>{LOGIC * 2}</discovered-sml>", "given twice"),
                          ("<discovered-sml><x /></discovered-sml>", "neither signalmastlogic"),
                          ("<discovered-sml><mastproperties mast='M' /></discovered-sml>", "exactly one")):
            with self.subTest(why=why), self.assertRaisesRegex(SchematicError, "d.xml: .*" + why):
                jmri_sml.read_discovered(ET.fromstring(body), "d.xml")


if __name__ == "__main__":
    unittest.main()
