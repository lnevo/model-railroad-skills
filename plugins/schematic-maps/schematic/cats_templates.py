"""The CATS signal templates of the masts of signal_systems.SYSTEMS, for a panel made with no other CATS panel to copy
them from, and the choice of who works the signals, `signal_logic`:

    "jmri"  every template has HOLD_ONLY="true": CATS holds a mast and releases it, JMRI's Signal Mast Logic sets it
    "cats"  CATS sets each mast to the aspect its template names, and the tables hold no Signal Mast Logic

CATS works out an indication from two track speeds, that of the route up to the next signal and that of the route past
it (cats/layout/AspectMap.java, getRule; vitalLogic/FieldSignal.java). A SIGNALTEMPLATE gives for each indication the
JMRI aspect it sets on the mast (items/PhysicalSignal.java), and its ASPECTMAP the colour of each head, top first, with
| between them. ADVANCE="true" has CATS tell a next signal at Approach from one at Clear.

An aspect the mast's type lacks is refused by JMRI, and the mast would keep its last one. So every indication names an
aspect of the type: what JMRI's file of the type (xml/signals) gives for a next signal of that route speed where that
fits the route, else a more restrictive aspect it has. With no aspect for restricted speed that is Stop. CATS does not
say which aspect or mast type comes next, so before a one-head dwarf, or an SL-2A at Approach Medium (Diverging), the
aspect can be less restrictive than the one JMRI's logic gives (signal_systems, `cats_limit`).

With "jmri" the names also colour the signal on the CATS panel, and `held_names` changes some of them for that.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Collection, Mapping
from typing import NamedTuple

from .signal_systems import SYSTEMS

LOGICS = ("jmri", "cats")       # the first is the default
DIVERGING_SPEED = "Medium"      # the SPEED of a diverging track (cats_xml), one of items/Track.java's TrackSpeed

# {speed of the route: CATS's tags by what comes next: a route at normal, limited, medium or slow speed, a signal at
# Approach, a signal at Stop, and no signal or a train let in behind another (call-on)}
INDICATIONS = {
    "normal": ("R281", "R281B", "R282", "R284", "ADV_NORM", "R285", "RES_NORM"),
    "limited": ("R281C", "C412", "C413", "C414", "ADV_LIM", "R281D", "RES_LIM"),
    "medium": ("R283", "C417", "R283A", "R283B", "ADV_MED", "R286", "RES_MED"),
    "slow": ("R287", "C422", "C423", "C424", "ADV_SLO", "R288", "RES_SLO"),
}
STOPS = ("R291", "R292")        # stop and proceed, stop


class Template(NamedTuple):
    """`looks` {JMRI aspect: the colour of each head}, `shown` {speed of the route: an aspect for each of its
    INDICATIONS}, and whether CATS is to tell a next signal at Approach from one at Clear (`advance`)."""
    looks: Mapping[str, tuple[str, ...]]
    shown: Mapping[str, tuple[str, ...]]
    advance: bool = True


def _row(clear: str, diverging: str, advance: str, approach: str, restricting: str = "Stop",
         medium: str = "", slow: str = "") -> tuple[str, ...]:
    """The aspects of one speed. `diverging` is for a next route at limited speed; `medium` is the same when not given,
    and `slow` the same as `medium`."""
    medium = medium or diverging
    return clear, diverging, medium, slow or medium, advance, approach, restricting


def _any_speed(row: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    return dict.fromkeys(INDICATIONS, row)


_BASIC = _row("Clear", "Clear", "Approach", "Approach")
_BASIC_DIVERGING = _row("Diverging Clear", "Diverging Clear", "Diverging Approach", "Diverging Approach")
_CSX_LIMITED = _row("Limited Clear", "Limited Approach", "Limited Approach", "Limited Approach")
_BNSF_NEXT = ("Diverging Approach Medium", "Diverging Approach Medium")

# {template: its aspects}. A template is named by its JMRI mast type, those of `basic` by cats_devices.BASIC_TEMPLATES
TEMPLATES: dict[str, Template] = {
    "single": Template(
        {"Clear": ("green",), "Approach": ("yellow",), "Stop": ("red",)}, _any_speed(_BASIC), advance=False),
    "double": Template(
        {"Clear": ("green", "red"), "Approach": ("yellow", "red"), "Diverging Clear": ("red", "green"),
         "Diverging Approach": ("red", "yellow"), "Stop": ("red", "red")},
        {**_any_speed(_BASIC_DIVERGING), "normal": _BASIC}, advance=False),
    "CLS-3-hi": Template(
        {"Clear": ("green",), "Approach": ("yellow",), "Restricting": ("lunar",), "Stop": ("red",)},
        _any_speed(_row("Clear", "Clear", "Clear", "Approach", "Restricting", slow="Approach"))),
    "CLS-3-lo": Template(
        {"Slow Clear": ("green",), "Slow Approach": ("yellow",), "Restricting": ("lunar",), "Stop": ("red",)},
        _any_speed(_row("Slow Clear", "Slow Approach", "Slow Clear", "Slow Approach", "Restricting"))),
    "CLS-3-3-hi": Template(
        {"Clear": ("green", "red"), "Approach Limited": ("yellow", "flashing green"),
         "Limited Clear": ("red", "flashing green"), "Limited Approach": ("red", "flashing yellow"),
         "Approach Medium": ("yellow", "green"), "Advance Approach": ("yellow", "yellow"),
         "Medium Clear": ("red", "green"), "Approach": ("yellow", "red"), "Medium Approach": ("red", "yellow"),
         "Stop": ("red", "red")},
        {"normal": _row("Clear", "Approach Limited", "Advance Approach", "Approach", medium="Approach Medium",
                        slow="Approach"),
         "limited": _CSX_LIMITED,
         "medium": _row("Medium Clear", "Medium Approach", "Medium Approach", "Medium Approach"),
         "slow": _row("Stop", "Stop", "Stop", "Stop")}),
    "CLS-3-3-lo": Template(
        {"Clear": ("green", "green"), "Approach Limited": ("yellow", "flashing green"),
         "Limited Clear": ("red", "flashing green"), "Limited Approach": ("red", "flashing yellow"),
         "Approach Medium": ("yellow", "green"), "Medium Clear": ("red", "green"),
         "Medium Advance Approach": ("yellow", "yellow"), "Medium Approach": ("red", "yellow"),
         "Slow Clear": ("green", "red"), "Slow Approach": ("yellow", "red"), "Stop": ("red", "red")},
        {"normal": _row("Clear", "Approach Limited", "Medium Advance Approach", "Slow Approach",
                        medium="Approach Medium", slow="Slow Approach"),
         "limited": _CSX_LIMITED,
         "medium": _row("Medium Clear", "Medium Approach", "Medium Advance Approach", "Medium Approach"),
         "slow": _row("Slow Clear", "Slow Approach", "Slow Approach", "Slow Approach")}),
    "CLS-3-3-3-hi": Template(
        {"Clear": ("green", "red", "red"), "Approach Limited": ("yellow", "flashing green", "red"),
         "Limited Clear": ("red", "flashing green", "red"), "Limited Approach": ("red", "flashing yellow", "red"),
         "Approach Medium": ("yellow", "green", "red"), "Advance Approach": ("yellow", "yellow", "red"),
         "Medium Clear": ("red", "green", "red"), "Medium Approach Medium": ("red", "yellow", "flashing green"),
         "Medium Approach Slow": ("red", "yellow", "green"), "Medium Advance Approach": ("red", "yellow", "yellow"),
         "Approach Slow": ("yellow", "red", "green"), "Approach": ("yellow", "red", "red"),
         "Medium Approach": ("red", "yellow", "red"), "Slow Clear": ("red", "red", "green"),
         "Slow Approach": ("red", "red", "yellow"), "Stop": ("red", "red", "red")},
        {"normal": _row("Clear", "Approach Limited", "Advance Approach", "Approach", medium="Approach Medium",
                        slow="Approach Slow"),
         "limited": _CSX_LIMITED,
         "medium": _row("Medium Clear", "Medium Approach Medium", "Medium Advance Approach", "Medium Approach",
                        slow="Medium Approach Slow"),
         "slow": _row("Slow Clear", "Slow Approach", "Slow Approach", "Slow Approach")}),
    "SL-1A": Template(
        {"Clear": ("green",), "Approach Medium": ("flashing yellow",), "Approach": ("yellow",),
         "Restricting": ("flashing red",), "Stop": ("red",)},
        _any_speed(_row("Clear", "Clear", "Approach Medium", "Approach", "Restricting", medium="Approach Medium"))),
    "SL-2A": Template(
        {"Clear": ("green", "red"), "Approach Limited": ("yellow", "flashing green"),
         "Approach Medium": ("flashing yellow", "red"), "Approach Medium (Diverging)": ("yellow", "yellow"),
         "Approach": ("yellow", "red"), "Diverging Clear": ("red", "green"),
         "Diverging Clear (Medium)": ("red", "green"), "Diverging Clear (Slow)": ("red", "green"),
         "Diverging Approach Medium": ("red", "flashing yellow"), "Diverging Approach": ("red", "yellow"),
         "Diverging Approach (Slow)": ("red", "yellow"), "Restricting": ("flashing red", "red"),
         "Restricting (Diverging)": ("red", "flashing red"), "Stop": ("red", "red")},
        {"normal": _row("Clear", "Approach Limited", "Approach Medium", "Approach", "Restricting",
                        medium="Approach Medium (Diverging)"),
         "limited": _row("Diverging Clear", *_BNSF_NEXT, "Diverging Approach", "Restricting (Diverging)"),
         "medium": _row("Diverging Clear (Medium)", *_BNSF_NEXT, "Diverging Approach", "Restricting (Diverging)"),
         "slow": _row("Diverging Clear (Slow)", *_BNSF_NEXT, "Diverging Approach (Slow)", "Restricting (Diverging)")}),
}


def aspects(template: Template) -> dict[str, str]:
    """{CATS's tag of each indication: the aspect `template` shows for it}."""
    shown = {tag: aspect for speed, tags in INDICATIONS.items() for tag, aspect in zip(tags, template.shown[speed])}
    return shown | dict.fromkeys(STOPS, "Stop")


def held_names(template: Template, off: Collection[str] = ()) -> dict[str, str]:
    """{CATS's tag: the aspect to name for it} when JMRI sets the mast. CATS then looks up the aspect the mast shows and
    colours its signal as the first tag that names it (SignalTemplate.getAspectKey), and four tags of each speed are
    green. So no green tag may be the first to name an aspect for a next signal at Stop, which is yellow.

    CATS can still send a name to the mast, held or not: at start and on Refresh Layout (PhysicalSignal.refresh). So
    the name put there instead is Stop, once a red tag has named it, for else Stop would be drawn green; or
    Restricting, which JMRI's logic never sets on the one-head masts that need this. A type with neither gets no name:
    CATS's refresh then fails on that tag, which only a next route at Slow, a speed cats_xml never writes here, gives.

    `off` are the aspects turned off on the masts, which JMRI refuses with an exception that stops CATS's refresh half
    way. They are named Stop too.
    """
    shown, named = aspects(template), {}
    yellow = {row[5] for row in template.shown.values()}
    for tags in INDICATIONS.values():
        for tag in (*tags[:4], tags[6], *tags[4:6]):        # the order of AspectMap.IndicationNames
            aspect = "Stop" if shown[tag] in off else shown[tag]
            if tag in tags[:4] and aspect in yellow and aspect not in named.values():
                aspect = "Stop" if "Stop" in named.values() else "Restricting" if "Restricting" in template.looks else ""
            if aspect:
                named[tag] = aspect
    return {tag: named[tag] for tag in shown if tag in named} | dict.fromkeys(STOPS, "Stop")


def signal_templates(names: Collection[str], logic: str) -> list[ET.Element]:
    """The SIGNALTEMPLATE elements of the templates in `names` that TEMPLATES has, for `logic`, one of LOGICS."""
    out = []
    off = {made.name: made.off for system in SYSTEMS.values() for made in system.masts.values()}
    for name, template in TEMPLATES.items():
        if name not in names:
            continue
        shown = aspects(template)
        made = ET.Element("SIGNALTEMPLATE", TEMPLATEKIND="Lamp", TEMPLATEHEADS=str(len(template.looks["Stop"])),
                          TEMPLATENAME=name, **(held_names(template, off.get(name, ())) if logic == "jmri" else shown))
        colours = ET.SubElement(made, "ASPECTMAP", **{tag: "|".join(template.looks[a]) for tag, a in shown.items()})
        if template.advance:
            colours.set("ADVANCE", "true")
        if logic == "jmri":
            colours.set("HOLD_ONLY", "true")
        out.append(made)
    return out
