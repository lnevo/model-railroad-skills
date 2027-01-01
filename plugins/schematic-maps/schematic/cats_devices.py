"""The parts of a CATS panel's bindings (cats_bind) that come from JMRI devices: IOSPECs from a system name, a switch's
routes from its turnout, a block's two from its sensor, and the signal template of a mast.

    closed, thrown = switch_legs(band)[node]
    prefix, addr = split_system_name("IT7")
    {"normal": closed, "routes": turnout_routes(prefix, addr, "Switch 7", closed, thrown)}
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .core import HALF_LETTER, SchematicError, crossover_halves

# A system name: the connection's letter and digits and the type letter (the JMRIPREFIX), then the rest (the DECADDR).
_SYSTEM_NAME = re.compile(r"([A-Z]\d*[A-Z])(.+)")

# JMRI `basic` mast type -> CATS signal template. One head shows Clear, Approach and Stop ("single"), two add the
# diverging aspects ("double"); a dwarf shows what its high twin does.
BASIC_TEMPLATES = {"one-low": "single", "one-searchlight": "single", "two-searchlight": "double", "two-low": "double"}


def split_system_name(system: str | None) -> tuple[str, str]:
    """(JMRIPREFIX, DECADDR) of a JMRI system name: "IT7" -> ("IT", "7"), "M2T12" -> ("M2T", "12")."""
    m = _SYSTEM_NAME.fullmatch(system or "")
    if not m:
        raise SchematicError(f"{system!r} is not a JMRI system name (connection letter and digits, type letter, name)")
    return m.group(1), m.group(2)


def turnout_routes(prefix: str, addr: str, user: str, closed: str, thrown: str) -> dict[str, dict[str, dict[str, str]]]:
    """The routes of a switch whose leg `closed` the turnout's closed state sets and leg `thrown` its thrown state:
    each leg's SELECTEDREPORT and ROUTECOMMAND, the turnout `prefix` + `addr` (user name `user`)."""
    if {closed, thrown} != {"B", "C"}:
        raise SchematicError(f"{user}: closed leg {closed!r} and thrown leg {thrown!r} must be legs B and C, one each")

    def io(command):
        return {"DECADDR": addr, "JMRIPREFIX": prefix, "USER_NAME": user, "command": command}
    return {
        closed: {"SELECTEDREPORT": io("close"), "ROUTECOMMAND": io("close")},
        thrown: {"SELECTEDREPORT": io("throw"), "ROUTECOMMAND": io("throw")},
    }


def occupancy_spec(prefix: str, addr: str, user: str) -> dict[str, dict[str, str]]:
    """The `occupied` and `unoccupied` of a block bound to sensor `prefix` + `addr` (user name `user`): occupied when it
    closes, unoccupied when it throws."""
    return {
        "occupied": {"DECADDR": addr, "JMRIPREFIX": prefix, "USER_NAME": user, "command": "close"},
        "unoccupied": {"DECADDR": addr, "JMRIPREFIX": prefix, "command": "throw"},
    }


def switch_legs(band: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
    """{node: (closed leg, thrown leg)} of a band's switches and double crossovers: closed on leg B and thrown on leg C
    (a double crossover: B along its through tracks, C into the X). A crossover's halves share one turnout, so each is
    thrown on its link to the other half (core.crossover_halves) and closed on its other leg. A lettered half with no
    other half on the band has it on another one: its leg C must lead to the connector between them."""
    nodes, why = band["nodes"], []
    links = {n: got[0] for n, got in crossover_halves(nodes, band["strands"], why).items()}
    out = {}
    for n, d in sorted(nodes.items()):
        if d["kind"] not in ("switch", "dx"):
            continue
        label = str(d.get("label") or "")
        if n not in links and HALF_LETTER.fullmatch(label.rstrip("*")) and not _leads_off(band, n, d):
            raise SchematicError(f"switch {label}: a crossover half paired with no other half, and its leg C does not "
                                 "lead to a connector" + (f" ({'; '.join(why)})" if why else ""))
        thrown = links.get(n, "C")
        out[n] = ("C" if thrown == "B" else "B", thrown)
    return out


def _leads_off(band, n, d):
    """Whether leg C of switch `n` leads to a connector to another band."""
    s = band["strands"].get((d["ins"] | d["outs"]).get("C"))
    return bool(s) and (s["dst"][0] if s["src"][0] == n else s["src"][0]).startswith("LINK:")
