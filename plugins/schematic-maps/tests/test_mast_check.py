"""mast_check: each mast once, in the one slot of its kind that resolves to its blocks, on its switch's turnout and leg."""
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import helpers  # noqa: F401  puts the plugin on the path
from schematic import mast_check
from schematic.core import SchematicError
from test_slots import leg_tracks, point, seg, turnout


def panel(*parts):
    return ET.fromstring("<LayoutEditor>" + "".join(parts) + "</LayoutEditor>")


def line(blocks="WE", **masts):
    """A track of two blocks from bumper to bumper, parted by anchor A1."""
    w, e = blocks
    return panel(point("EB1", "END_BUMPER", 0, 0, "T1"), point("A1", "ANCHOR", 100, 0, "T1", "T2", **masts),
                 point("EB2", "END_BUMPER", 200, 0, "T2"), seg("T1", w, "EB1", "A1"), seg("T2", e, "A1", "EB2"))


def switch(continuing=2, tracks="XYY", **masts):
    """Switch 1 with a track on each leg; B and C lead to one block, so only its leg tells two masts there apart."""
    to = turnout("RH_TURNOUT", ["OS 1"], "ABC", **masts).replace(" ver=", f' continuing="{continuing}" ver=')
    return panel(to, *leg_tracks(tracks, "ABC"))


def mast(kind, facing, *protects, **kw):
    return dict(mast="M", kind=kind, facing=facing, protects=list(protects), **kw)


class CheckMasts(unittest.TestCase):
    def check(self, el, *masts, turnouts=None):
        mast_check.check_masts(el, {"Main": list(masts)}, turnouts or {}, "list.csv")

    def stops(self, message, *args, **kw):
        with self.assertRaisesRegex(SchematicError, message):
            self.check(*args, **kw)

    def test_each_mast_once_and_only_those_asked_for(self):
        el, m = line(eastboundsignalmast="M"), mast("anchor", "W", "E")
        self.check(el, m)
        self.stops(r"N \(Main\) is not on the panel", el, m, dict(m, mast="N"))
        self.stops("M was not asked for", el)
        self.stops("M is asked for on Main and Main", el, m, m)
        self.stops("mast M is bound in two slots", line(eastboundsignalmast="M", westboundsignalmast="M"), m)

    def test_its_slot_has_its_blocks_and_kind(self):
        el = line(eastboundsignalmast="M")
        self.stops(r"M \(Main\) at A1 east faces W and protects \['E'\], not W into \['F'\]", el,
                   mast("anchor", "W", "F"))
        self.stops("is in a anchor slot, not a turnout one", el, mast("turnout", "W", "E", leg="normal"))

    def test_a_second_slot_that_fits_stops(self):
        el = line(eastboundsignalmast="M")
        el.extend(line())       # the same blocks meet again further on
        el.findall("positionablepoint")[4].set("ident", "A2")
        self.stops(r"fits 2 slots \(A1 east, A2 east\)", el, mast("anchor", "W", "E"))

    def test_a_turnout_mast_stands_on_its_switch(self):
        el, m = switch(A="M"), mast("turnout", "X", "OS 1")
        self.check(el, m, turnouts={"M": ("Switch 1", "turnout")})
        self.stops("is on turnout Switch 1, its switch's is Switch 2 .list.csv", el, m,
                   turnouts={"M": ("Switch 2", "turnout")})
        self.stops("list.csv does not list it", el, m)
        self.stops("gives it no switch .a end bumper mast there", el, m, turnouts={"M": (None, "end bumper")})

    def test_a_turnout_mast_stands_on_its_leg(self):
        m, on = mast("turnout", "Y", "OS 1"), {"M": ("Switch 1", "turnout")}
        self.check(switch(B="M"), dict(m, leg="normal"), turnouts=on)
        self.check(switch(C="M"), dict(m, leg="diverging"), turnouts=on)
        self.check(switch(continuing=4, C="M"), dict(m, leg="normal"), turnouts=on)
        self.stops("is on leg C of TO1, not its normal leg", switch(C="M"), dict(m, leg="normal"), turnouts=on)
        self.stops(r"fits 2 slots \(TO1 B, TO1 C\)", switch(B="M"), m, turnouts=on)
        self.stops("has leg normal but stands on leg A of TO1", switch(A="M"),
                   mast("turnout", "X", "OS 1", leg="normal"), turnouts=on)

    def test_unplaced_masts_stop_and_moved_ones_are_noted(self):
        P = SimpleNamespace(unplaced=[], moved=[("Main", "M", "moved to the join")])
        self.assertEqual(mast_check.check_unplaced(P), ["M: moved to the join"])
        P.unplaced = [("Main", "N", "no slot")]
        with self.assertRaisesRegex(SchematicError, "N: no slot"):
            mast_check.check_unplaced(P)


if __name__ == "__main__":
    unittest.main()
