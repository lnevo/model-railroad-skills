"""The signal systems a railroad can choose from, as data: which JMRI mast type stands for each kind of mast the rules
place, and what JMRI must be told for the system to work.

A system is one entry of SYSTEMS. Its `folder` is JMRI's (xml/signals/<folder>); `masts` has a MastType for each kind of
mast_rule's masts and for HIDDEN, the virtual mast at a buffer stop; `thrown` is the speed JMRI gives a thrown turnout by
default, which its logic picks the aspects by; `limit` says what the system cannot show when JMRI's Signal Mast Logic sets
it, and `cats_limit` when CATS does. To add another of JMRI's systems, add an entry: the mast types are the
appearance-<name>.xml files of its folder, and each needs its template in cats_templates.TEMPLATES.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

HIDDEN = "hidden"
KINDS = ("one-searchlight", "one-low", "two-searchlight", "two-low", HIDDEN)   # mast_rule's `kind`, and the hidden one


class MastType(NamedTuple):
    """A mast type of a JMRI signal system: its `name`, how many signal `heads` it is built on, its `icon` as JMRI
    draws it upright (width, height in px), and the aspects that must be turned `off` on every mast of it."""
    name: str
    heads: int
    icon: tuple[int, int]
    off: tuple[str, ...] = ()


class System(NamedTuple):
    folder: str
    masts: Mapping[str, MastType]
    thrown: str
    limit: str
    cats_limit: str


def _masts(high: MastType, dwarf: MastType, high_two: MastType, dwarf_two: MastType) -> dict[str, MastType]:
    """The five kinds, with a hidden mast of the one-head dwarf's type."""
    return dict(zip(KINDS, (high, dwarf, high_two, dwarf_two, dwarf)))


# left on, a diverging route to a clear signal shows Restricting
_SL_1A = MastType("SL-1A", 1, (12, 47), ("Restricting",))
_SL_2A = MastType("SL-2A", 2, (12, 47))

_NO_WARNING = "A signal gives no warning that the next one shows Approach or a diverging route."
_NO_RESTRICTING = ("A mast with no Restricting aspect stays at Stop for a route with no signal beyond it, such as one to a "
                   "buffer stop, and for a call-on.")
_DWARF = ("A two-head dwarf has no Approach or Advance Approach: a straight route shows Slow Approach or Medium Advance "
          "Approach instead. ")
_SPEED_ONLY = ("CATS tells a signal the speed of the route past the next one, not the next one's aspect. So before a "
               "one-head dwarf, which shows only Slow aspects, a mast can show Clear or a Medium aspect where JMRI's "
               "logic gives a slower one. ")
_GREEN = " CATS may draw a signal that is not at a control point green when it shows yellow."

SYSTEMS: dict[str, System] = {
    "basic": System(
        "basic",
        _masts(MastType("one-searchlight", 1, (12, 40)), MastType("one-low", 1, (12, 17)),
               MastType("two-searchlight", 2, (12, 40)), MastType("two-low", 2, (12, 28))),
        "Restricted",
        _NO_WARNING,
        _NO_WARNING + " " + _NO_RESTRICTING),
    "CSX-1998": System(
        "CSX-1998",
        _masts(MastType("CLS-3-hi", 1, (12, 48)), MastType("CLS-3-lo", 1, (12, 25)),
               MastType("CLS-3-3-hi", 2, (12, 60)), MastType("CLS-3-3-lo", 2, (12, 46))),
        "Medium",
        "On two heads a diverging route can show an aspect for a straight one, depending on the next signal. On a "
        "two-head dwarf a straight route up to a Stop shows a diverging aspect.",
        "On two heads a diverging route shows Medium Approach when the next signal is at Stop and when its route diverges "
        "too, and on a high mast also when it is at Approach. " + _DWARF + _SPEED_ONLY + _NO_RESTRICTING + _GREEN),
    "CSX-1998-three-heads": System(
        "CSX-1998",
        _masts(MastType("CLS-3-hi", 1, (12, 48)), MastType("CLS-3-lo", 1, (12, 25)),
               MastType("CLS-3-3-3-hi", 3, (12, 70)), MastType("CLS-3-3-lo", 2, (12, 46))),
        "Medium",
        "High masts have three heads where a route can diverge. Dwarfs have two, and these can show a diverging route "
        "an aspect for a straight one, and a straight route up to a Stop a diverging one.",
        "On a two-head dwarf a diverging route shows Medium Approach when the next signal is at Stop and when its route "
        "diverges too. " + _DWARF + _SPEED_ONLY + _NO_RESTRICTING + _GREEN),
    "BNSF-1996": System(
        "BNSF-1996",
        _masts(_SL_1A, _SL_1A, _SL_2A, _SL_2A),
        "Medium",
        "JMRI has no dwarf of this system, so a dwarf is drawn as a high signal. Two of its aspects flash, so the "
        "signal heads must be able to.",
        "JMRI has no dwarf of this system, so a dwarf is drawn as a high signal. Some of its aspects flash, so the "
        "signal heads must be able to. CATS tells a signal the speed of the route past the next one, not the next one's "
        "aspect, so a mast shows Clear before a two-head one at Approach Medium (Diverging), where JMRI's logic gives "
        "Approach Medium."),
}
