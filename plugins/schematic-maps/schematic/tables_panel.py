"""The Layout Editor panel of a tables file, bound to its beans.

panel() draws the plan's solved bands with le, under the names names() works out: each switch's turnout and OS block,
a double crossover's corner blocks, each track's block and each mast with the blocks it stands between. It stops when
the panel uses a name that is no bean of the tables, and when a mast is not in the one slot its rule gives it. A label
or block contents icon with no room is left off and said, as the panel works without it.

The user names of the turnouts and the masts are spelled here, for the beans too; a block has the block layer's.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Mapping
from typing import Any, NamedTuple

from . import jmri_xml, le, le_prefs, mast_check
from .block_layer import Layer
from .core import JUNCTION, SchematicError, crossover_halves, switch_number, xover_names
from .draw import DEFAULTS, band_key
from .mast_plan import MastPlan
from .plan_tracks import Band, Bands
from .signal_systems import HIDDEN, System

GRID = 48                                       # px per grid column and row: room for the labels and high masts
INTERMEDIATE = "one-searchlight"                # an intermediate's kind (signal_systems.KINDS)
Names = dict[str, dict[str, Any]]               # le's names, by band title


class Drawing(NamedTuple):
    """What the panel is drawn from: the solved `bands`, their block `layer`, the sheet's options `page` and the
    panel's `title`."""
    bands: Bands
    layer: Layer
    page: Mapping[str, Any]
    title: str


def title_of(opts: Mapping[str, Any], name: str) -> str:
    """The panel's name: the first line of the sheet's title where the layer files give one, else the plan's `name`."""
    lines = opts.get("system_title") or opts["title"]
    return lines[0] if lines and lines != DEFAULTS["title"] else name


def switches(band: Band) -> dict[str, str]:
    """{switch node of `band`: its number}; the two halves of a single crossover have one."""
    return {n: switch_number(d.get("label") or n) for n, d in band["nodes"].items() if d["kind"] in JUNCTION}


def turnout_name(number: str) -> str:
    return f"Switch {number}"


def mast_name(name: str) -> str:
    """The user name of the home or intermediate mast `name`."""
    return f"Mast {name}"


def bumper_name(block: str) -> str:
    """The name of the hidden mast at the buffer stop of `block`."""
    return f"Bumper {block.removeprefix('Track ')}"


# ---------------------------------------------------------------- the names

def names(drawing: Drawing, masts: MastPlan, system: System) -> Names:
    """le's names for every band of `drawing`."""
    out: Names = {}
    for bi, (title, band, _o) in enumerate(drawing.bands):
        got = drawing.layer.bands[bi]
        corners = {n: {p: b for p, b in xover_names(d, n).items() if p != "X"}
                   for n, d in band["nodes"].items() if d["kind"] == "dx"}
        out[title] = {
            "turnouts": {n: turnout_name(number) for n, number in switches(band).items()},
            "os": {n: b for n, b in got["os"].items() if n not in corners},
            "xover_blocks": corners, "blocks": got["blocks"], "masts": _masts(drawing, bi, masts, system)}
    _share(drawing.bands, out)
    return out


def _share(bands: Bands, out: Names) -> None:
    """List the turnouts drawn twice: two switches of one number that are not one single crossover on one band."""
    drawn: Counter[str] = Counter()
    for title, band, _o in bands:
        turnouts = out[title]["turnouts"]
        second = {max(n, m) for n, (_leg, m, _sid) in crossover_halves(band["nodes"], band["strands"]).items()}
        drawn.update(t for n, t in turnouts.items() if n not in second)
    for given in out.values():
        given["shared_turnouts"] = sorted({t for t in given["turnouts"].values() if drawn[t] > 1})


def _masts(drawing: Drawing, bi: int, masts: MastPlan, system: System) -> list[dict[str, Any]]:
    """The masts of band `bi`, each with its kind of slot and the blocks it stands between."""
    _title, band, _o = drawing.bands[bi]
    got = drawing.layer.bands[bi]
    halves = crossover_halves(band["nodes"], band["strands"])

    def entry(name: str, slot: str, facing: str, protects: list[str], kind: str) -> dict[str, Any]:
        return {"mast": name, "kind": slot, "facing": facing, "protects": protects, "hidden": kind == HIDDEN,
                "icon": list(system.masts[kind].icon)}

    out = []
    for m in masts["home"]:
        if m["band"] != bi:
            continue
        node, leg = m["node"], m["leg"]
        track = got["blocks"][m["strand"]]
        facing = track[0] if band["strands"][m["strand"]]["src"] == (node, leg) else track[-1]
        mast = entry(mast_name(m["name"]), "turnout", facing, [m["protects"] or got["os"][node]], m["kind"])
        if leg in "BC" and band["nodes"][node]["kind"] == "switch" and node not in halves:
            mast["leg"] = "normal" if leg == "B" else "diverging"
        out.append(mast)
    out += [entry(mast_name(x["name"]), "anchor", x["facing"], [x["protects"]], INTERMEDIATE)
            for x in masts["intermediates"] if x["band"] == bi]
    return out + [entry(v["name"], "end bumper", v["facing"], [], HIDDEN) for v in masts["virtual"] if v["band"] == bi]


# ---------------------------------------------------------------- the panel

def _labels_may_go(bands: Bands, given: Names) -> Bands:
    """`bands` with le_labels that leave off a label or block contents icon with no room, the track names first; what
    the layer files say of these options stands."""
    out = []
    for title, band, o in bands:
        key = band_key(title)
        own = o.get("le_labels") or {}
        said = {*own, *(o.get("le_band_labels") or {}).get(key, {})}
        may_go = {"names_last": True, "faults_left_out": True,
                  "optional_block_contents": sorted(jmri_xml.band_blocks(given[title]))}
        out.append((title, band, dict(o, le_labels={**{k: v for k, v in may_go.items() if k not in said}, **own})))
    return out


def panel(root: ET.Element, drawing: Drawing, masts: MastPlan, system: System) -> tuple[ET.Element, list[str]]:
    """(the <LayoutEditor> element of `drawing`, every name it uses a bean of `root` and every mast in its slot; what
    le says of the drawing: how to wire it, what was left off, what was moved)."""
    given = names(drawing, masts, system)
    le.check_names(drawing.bands, given)
    drawn = le.panel(_labels_may_go(drawing.bands, given), given, GRID, le_prefs.row(drawing.page, GRID),
                     page=drawing.page)
    mast_check.check_unplaced(drawn)
    if lost := jmri_xml.unbound(root, given, drawn.blocks):
        raise SchematicError("the panel uses names the tables do not have: " + "; ".join(lost))
    element = le.to_xml(drawn, drawing.title)
    on_switch = {mast_name(m["name"]): (turnout_name(m["switch"]), "turnout") for m in masts["home"]}
    mast_check.check_masts(element, {key: band["masts"] for key, band in given.items()}, on_switch, "the mast plan")
    notes = [f"panel: {line}" for line in drawn.log]
    if close := [m["mast"] for m in drawn.masts if m["spot"][2] and not m["hidden"]]:
        notes.append(f"the panel has little room for the icon of {', '.join(close)}: move it in Layout Editor")
    return element, notes
