"""The CATS signal templates of JMRI's `basic` signal system, for a panel made with no other CATS panel to copy them from.

A SIGNALTEMPLATE gives, for each indication CATS works out, the JMRI aspect it sets on the mast; its ASPECTMAP gives the
colour of each head, top first, with | between them (cats/layout/SignalTemplate.java, AspectMap.java). The aspects and
colours are those of JMRI's xml/signals/basic: one head has Clear, Approach and Stop, two also have the diverging ones.
It has no restricting aspect, so every restricting indication is Stop.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Collection

# {what an indication means: CATS's tags for it}; `diverging` ones are for a route at limited, medium or slow speed
INDICATIONS = {
    "clear": ("R281", "R281B", "R282", "R284"),
    "approach": ("ADV_NORM", "R285"),
    "diverging clear": ("R281C", "C412", "C413", "C414", "R283", "C417", "R283A", "R283B", "R287", "C422", "C423", "C424"),
    "diverging approach": ("ADV_LIM", "R281D", "ADV_MED", "R286", "ADV_SLO", "R288"),
    "stop": ("RES_NORM", "RES_LIM", "RES_MED", "RES_SLO", "R291", "R292"),
}
# {template (cats_devices.BASIC_TEMPLATES): {meaning: (JMRI aspect, the colour of each head)}}
BASIC = {
    "single": {"clear": ("Clear", "green"), "approach": ("Approach", "yellow"), "diverging clear": ("Clear", "green"),
               "diverging approach": ("Approach", "yellow"), "stop": ("Stop", "red")},
    "double": {"clear": ("Clear", "green", "red"), "approach": ("Approach", "yellow", "red"),
               "diverging clear": ("Diverging Clear", "red", "green"),
               "diverging approach": ("Diverging Approach", "red", "yellow"), "stop": ("Stop", "red", "red")},
}


def basic_templates(names: Collection[str]) -> list[ET.Element]:
    """The SIGNALTEMPLATE elements of the templates in `names` that BASIC has."""
    out = []
    for name, looks in BASIC.items():
        if name not in names:
            continue
        shown = {tag: looks[meaning] for meaning, tags in INDICATIONS.items() for tag in tags}
        made = ET.Element("SIGNALTEMPLATE", TEMPLATEKIND="Lamp", TEMPLATEHEADS=str(len(looks["stop"]) - 1),
                          TEMPLATENAME=name, **{tag: look[0] for tag, look in shown.items()})
        ET.SubElement(made, "ASPECTMAP", **{tag: "|".join(look[1:]) for tag, look in shown.items()})
        out.append(made)
    return out
