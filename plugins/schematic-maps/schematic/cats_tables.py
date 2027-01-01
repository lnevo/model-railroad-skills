"""The CATS bindings (cats_bind) of the tables file `schematic tables` writes, so a CATS panel of the same plan uses the
same turnouts, sensors and masts.

bindings() reads each device from the finished tables: a switch's turnout, a block's occupancy sensor, a mast. Where
they go comes from the plan they were made from: the block of every track (`tracks`) and the place of every mast
(`place`), by the plan's track ids, which a CATS panel of the same plan and layer files has too.

`signal_logic` in them says who works the signals, and each mast names its template (cats_templates).

`initial_refresh` has CATS read every device when it loads the panel. JMRI has the tables by then, and CATS otherwise
hears of a sensor or turnout only when it changes (IOSpec's DeviceMonitor): a train already in a block would not show,
and CATS could clear a signal into it.

Each route is reported by the turnout's own state in JMRI. That state is its feedback where the tables give it feedback
sensors, and the last command where not. CATS moves only the points that were clicked when a route has no report, so
without one a crossover's other half would stay as it was.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

from . import cats_templates, jmri_xml, tables_panel
from .cats_devices import BASIC_TEMPLATES, occupancy_spec, split_system_name, turnout_routes
from .core import crossover_halves, through_leg
from .mast_plan import MastPlan
from .plan_tracks import Band, strands_at
from .signal_systems import System


def bindings(root: ET.Element, drawing: tables_panel.Drawing, masts: MastPlan,
             system: System, signal_logic: str = cats_templates.LOGICS[0]) -> tuple[dict[str, Any], list[str]]:
    """(the bindings of the tables `root`, made from `drawing` and `masts`; what the owner must know of them)."""
    out: dict[str, Any] = {"signal_logic": signal_logic, "initial_refresh": True, "switches": {},
                           "blocks": _blocks(root), "tracks": {}, "masts": _masts(drawing, masts, system)}
    middles = []
    turnouts = {jmri_xml.user_name(t): jmri_xml.system_name(t) for t in jmri_xml.beans(root, "turnouts", "turnout")}
    for bi, (_title, band, _o) in enumerate(drawing.bands):
        got = drawing.layer.bands[bi]
        own = drawing.layer.tracks          # a track with a piece in a switch's block is drawn in its own
        out["tracks"].update({sid: next((b for b in blocks if b in own), blocks[0])
                              for sid, blocks in got["blocks"].items()})
        closed = _closed_legs(band)
        for n, number in tables_panel.switches(band).items():
            label = str(band["nodes"][n].get("label") or "")
            user = tables_panel.turnout_name(number)
            thrown = "C" if closed[n] == "B" else "B"
            entry = {"normal": closed[n],
                     "routes": turnout_routes(*split_system_name(turnouts[user]), user, closed[n], thrown)}
            if band["nodes"][n]["kind"] == "dx":        # its corners have their default names on both panels
                middles.append(f"OS {label} X")
            else:
                entry["block"] = got["os"][n]
            out["switches"][label] = entry
    notes = []
    if middles:
        notes.append(f"CATS bindings: {', '.join(middles)}, the middle of a double crossover, has no detector")
    return out, notes


def _closed_legs(band: Band) -> dict[str, str]:
    """{switch node: the leg its turnout is closed on}, as the Layout Editor panel has it: leg B, or a crossover half's
    leg that is not its link to the other half."""
    halves = crossover_halves(band["nodes"], band["strands"])
    return {n: through_leg(halves[n][0]) if n in halves else "B" for n in tables_panel.switches(band)}


def _blocks(root: ET.Element) -> dict[str, dict[str, Any]]:
    """{block: its occupied and unoccupied}, from the sensor of each block."""
    sensors = {jmri_xml.user_name(s): jmri_xml.system_name(s) for s in jmri_xml.beans(root, "sensors", "sensor")}
    users = {jmri_xml.user_name(b): b.findtext("occupancysensor") for b in jmri_xml.beans(root, "blocks", "block")
             if b.find("occupancysensor") is not None}
    return {name: occupancy_spec(*split_system_name(sensors[user]), user) for name, user in users.items()}


def _masts(drawing: tables_panel.Drawing, masts: MastPlan, system: System) -> dict[str, Any]:
    """{mast: its binding}. A hidden mast only ends a route in JMRI: it is left out."""
    out: dict[str, Any] = {}

    def add(name: str, kind: str, place: dict[str, str]) -> None:
        made = system.masts[kind]
        out[name] = {"name": tables_panel.mast_name(name), "place": {**place, "heads": made.heads},
                     "template": BASIC_TEMPLATES.get(made.name, made.name)}

    for m in masts["home"]:
        add(m["name"], m["kind"], {"track": m["strand"], "to": m["node"], "at": "near", "switch": m["switch"],
                                   "dir": m["dir"]})
    for x in masts["intermediates"]:
        node, leg = x["to"]
        strand = strands_at(drawing.bands[x["band"]][1]["nodes"][node])[leg]
        add(x["name"], tables_panel.INTERMEDIATE, {"track": strand, "to": node, "at": "far", "switch": x["toward"],
                                                   "dir": x["dir"]})
    return out
