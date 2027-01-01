"""cats_devices: bindings made from JMRI devices, in the form cats_bind takes."""
import unittest

import helpers
from schematic import cats_bind, cats_devices
from schematic.core import SchematicError
from test_xover_legs import two_halves


def band(labels, legs, extra=()):
    nodes, strands = two_halves(labels, legs, extra=extra)
    return {"nodes": nodes, "strands": strands}


class Specs(unittest.TestCase):
    def test_a_system_name_splits_after_its_type_letter(self):
        self.assertEqual([cats_devices.split_system_name(n) for n in ("IT7", "MTT20", "M2S12")],
                         [("IT", "7"), ("MT", "T20"), ("M2S", "12")])
        for bad in ("Switch 7", "", None):
            with self.assertRaisesRegex(SchematicError, "not a JMRI system name"):
                cats_devices.split_system_name(bad)

    def test_a_switch_and_a_block_bind(self):
        routes = cats_devices.turnout_routes("IT", "7", "Switch 7", "C", "B")
        self.assertEqual((routes["C"]["ROUTECOMMAND"]["command"], routes["B"]["SELECTEDREPORT"]["command"]),
                         ("close", "throw"))
        spec = cats_devices.occupancy_spec("IS", "4", "Yard lead")
        self.assertEqual((spec["occupied"]["command"], spec["unoccupied"]["command"]), ("close", "throw"))
        cats_bind.check_bindings({"switches": {"7": {"normal": "C", "routes": routes}}, "blocks": {"Lead": spec}})
        with self.assertRaisesRegex(SchematicError, "Switch 7: closed leg 'A' and thrown leg 'B'"):
            cats_devices.turnout_routes("IT", "7", "Switch 7", "A", "B")


class SwitchLegs(unittest.TestCase):
    def test_every_switch_of_the_example(self):
        for title, b, _o in helpers.build().bands:
            got = cats_devices.switch_legs(b)
            self.assertEqual(set(got), {n for n, d in b["nodes"].items() if d["kind"] in ("switch", "dx")}, title)

    def test_halves_are_thrown_on_the_leg_toward_each_other(self):
        self.assertEqual(sorted(cats_devices.switch_legs(band(("3A", "3B"), ("C", "B"))).values()),
                         [("B", "C"), ("C", "B")])

    def test_a_half_alone_on_its_band_leads_to_a_connector(self):
        b = band(("3A", "4"), ("C", "C"))
        with self.assertRaisesRegex(SchematicError, "switch 3A: a crossover half paired with no other half"):
            cats_devices.switch_legs(b)
        half = next(n for n, d in b["nodes"].items() if d["label"] == "3A")
        s = next(s for s in b["strands"].values() if (half, "C") in (s["src"], s["dst"]))
        s["src"], s["dst"] = (half, "C"), ("LINK:a", 0)
        self.assertEqual(cats_devices.switch_legs(b)[half], ("B", "C"))


if __name__ == "__main__":
    unittest.main()
