"""The form of a JMRI tables file, as a JMRI 5.16 Store writes it: its envelope, its sections, its beans, their order.

A tables file is one <layout-config> of sections, each with a tag and the class of the manager that reads it
(section_key). The constants name the sections every railroad has; a railroad adds those of its own connections.
block_beans, mast_bean and bean write beans, fill puts them into a section, and start_logixng adds a LogixNG that sets
sensors and turnouts when the file is loaded. jmri_sort puts every section in the order a Store writes, so a load and
Store gives the beans back in the same places, and finish indents the file. check_names and unbound find names given
twice and names a panel uses that no bean has. Names, comments and lengths are the caller's.
"""
from __future__ import annotations

import functools
import re
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, NamedTuple

from .core import SchematicError

PROLOG = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
          b'<?xml-stylesheet href="/xml/XSLT/panelfile-5-5-5.xsl" type="text/xsl"?>\n')
EPILOG = b"\n"
# the root's schema attribute as ElementTree reads it (it writes the xmlns:xsi declaration back from the name)
ROOT_ATTRS = {"{http://www.w3.org/2001/XMLSchema-instance}noNamespaceSchemaLocation":
              "http://jmri.org/xml/schema/layout-5-5-5.xsd"}

SectionKey = tuple[str, "str | None"]  # a section's (tag, class): section_key

LOGIXNG = "jmri.jmrit.logixng."
INTERNAL_SENSORS = ("sensors", "jmri.jmrix.internal.configurexml.InternalSensorManagerXml")
INTERNAL_TURNOUTS = ("turnouts", "jmri.jmrix.internal.configurexml.InternalTurnoutManagerXml")
MQTT_SENSORS = ("sensors", "jmri.jmrix.mqtt.configurexml.MqttSensorManagerXml")
MQTT_TURNOUTS = ("turnouts", "jmri.jmrix.mqtt.configurexml.MqttTurnoutManagerXml")
LCC_SENSORS = ("sensors", "jmri.jmrix.openlcb.configurexml.OlcbSensorManagerXml")
LCC_TURNOUTS = ("turnouts", "jmri.jmrix.openlcb.configurexml.OlcbTurnoutManagerXml")
MEMORIES = ("memories", "jmri.managers.configurexml.DefaultMemoryManagerXml")
HEADS = ("signalheads", "jmri.managers.configurexml.AbstractSignalHeadManagerXml")
MASTS = ("signalmasts", "jmri.managers.configurexml.DefaultSignalMastManagerXml")
BLOCKS = ("blocks", "jmri.configurexml.BlockManagerXml")
LAYOUT_BLOCKS = ("layoutblocks", "jmri.jmrit.display.layoutEditor.configurexml.LayoutBlockManagerXml")
LOGICS = ("signalmastlogics", "jmri.managers.configurexml.DefaultSignalMastLogicManagerXml")
TIMEBASE = ("timebase", "jmri.jmrit.simpleclock.configurexml.SimpleTimebaseXml")
LOGIXNGS = ("LogixNGs", LOGIXNG + "implementation.configurexml.DefaultLogixNGManagerXml")
CONDITIONALNGS = ("LogixNGConditionalNGs", LOGIXNG + "implementation.configurexml.DefaultConditionalNGManagerXml")
DIGITAL_ACTIONS = ("LogixNGDigitalActions", LOGIXNG + "implementation.configurexml.DefaultDigitalActionManagerXml")

VIRTUAL_HEAD_CLASS = "jmri.implementation.configurexml.VirtualSignalHeadXml"
MAST_CLASS = "jmri.implementation.configurexml.SignalHeadSignalMastXml"
VIRTUAL_MAST_CLASS = "jmri.implementation.configurexml.VirtualSignalMastXml"
ACTION_CLASS = {"sensor": ("ActionSensor", LOGIXNG + "actions.configurexml.ActionSensorXml"),
                "turnout": ("ActionTurnout", LOGIXNG + "actions.configurexml.ActionTurnoutXml")}


# ---------------------------------------------------------------- reading

def elements(el: ET.Element) -> Iterator[ET.Element]:
    """The child elements of `el`, without comments and processing instructions."""
    return (child for child in el if isinstance(child.tag, str))


def system_name(el: ET.Element) -> str:
    """A bean's system name: its <systemName>, else its systemName attribute."""
    return (el.findtext("systemName") or "").strip() or (el.get("systemName") or "").strip()


def user_name(el: ET.Element) -> str:
    return (el.findtext("userName") or "").strip()


def beans(root: ET.Element, section: str, *tags: str) -> list[ET.Element]:
    """The `tags` elements of every `section` of `root`, in file order (a file has one turnouts section for each
    connection)."""
    return [el for box in root.findall(section) for el in elements(box) if el.tag in tags]


def masts(root: ET.Element) -> list[ET.Element]:
    """Every signal mast, the virtual ones too."""
    return beans(root, "signalmasts", "signalmast", "virtualsignalmast")


def section_key(el: ET.Element) -> SectionKey:
    """A section's (tag, class)."""
    return el.tag, el.get("class")


def bean_names(root: ET.Element) -> set[str]:
    """Every system and user name of a bean in `root`."""
    return {n for sec in elements(root) for el in elements(sec) for n in (system_name(el), user_name(el)) if n}


# ---------------------------------------------------------------- order and indent

def _alphanum(a: str, b: str) -> int:
    """jmri.util.AlphanumComparator: digit runs compare as numbers, everything else as text, a prefix first."""
    for x, y in zip(re.findall(r"\d+|\D+", a), re.findall(r"\d+|\D+", b)):
        d = int(x) - int(y) if x.isdigit() and y.isdigit() else (x > y) - (x < y)
        if d:
            return d
    return len(a) - len(b)


alphanum_key: Callable[[str], Any] = functools.cmp_to_key(_alphanum)  # a sort key: the order of system names in JMRI


def by_name(els: Iterable[ET.Element]) -> list[ET.Element]:
    """Beans in the order a JMRI manager keeps them: by system name (alphanum_key)."""
    return sorted(els, key=lambda el: alphanum_key(system_name(el)))


def sort_group(el: ET.Element) -> str:
    """The run of beans a JMRI manager writes and sorts on its own: a block's names-only pass apart from its full pass
    (BlockManagerXml writes every block twice), one group for every other bean of a section."""
    if el.tag == "block":
        return "block-names" if {c.tag for c in elements(el)} <= {"systemName", "userName"} else "block"
    return "bean"


def jmri_sort(root: ET.Element) -> None:
    """Put every section's beans in the order a Store writes them (edited in place): within each group of a section
    (sort_group) the beans take the group's places by system name. Settings and other children (Thread, Clipboard,
    defaultspeed ...) keep their places. Signal Mast Logic has no system name and keeps discovery's order."""
    for sec in elements(root):
        kids = list(sec)
        groups: dict[str, list[int]] = {}
        for i, el in enumerate(kids):
            if isinstance(el.tag, str) and system_name(el):
                groups.setdefault(sort_group(el), []).append(i)
        for slots in groups.values():
            for i, el in zip(slots, by_name([kids[i] for i in slots])):
                kids[i] = el
        if groups:
            sec[:] = kids


def finish(root: ET.Element) -> None:
    """Indent `root` as JMRI writes it: two spaces a level, one element a line."""
    ET.indent(root, space="  ")


# ---------------------------------------------------------------- writing beans

def sub(el: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    """A child `tag` of `el` with `attrs` and, when given, `text`."""
    child = ET.SubElement(el, tag, attrs)
    if text is not None:
        child.text = text
    return child


def bean(tag: str, attrs: Mapping[str, str], system: str, user: str, comment: str) -> ET.Element:
    """A bean with its names and comment, the children JMRI writes first."""
    el = ET.Element(tag, dict(attrs))
    sub(el, "systemName", system)
    sub(el, "userName", user)
    sub(el, "comment", comment)
    return el


def block_beans(system: str, layout_system: str, user: str, comment: str, length_mm: float, sensor: str | None,
                look: Mapping[str, str]) -> tuple[ET.Element, ET.Element, ET.Element]:
    """A block's names-only element, its full one and its layout block `layout_system`, both on occupancy sensor
    `sensor` (a user name) when it has one. `look` is the layout block's sense and colours (occupiedsense,
    trackcolor, occupiedcolor, extracolor)."""
    names_only = ET.Element("block", {"systemName": system})
    sub(names_only, "systemName", system)
    sub(names_only, "userName", user)
    full = bean("block", {"systemName": system, "length": f"{length_mm:.1f}", "curve": "0"}, system, user, comment)
    sub(full, "permissive", "no")
    occupied = {}
    if sensor:
        sub(full, "occupancysensor", sensor)
        occupied = {"occupancysensor": sensor}
    layout = ET.Element("layoutblock", {"systemName": layout_system, **occupied, **look})
    sub(layout, "systemName", layout_system)
    sub(layout, "userName", user)
    return names_only, full, layout


def turnout_bean(system: str, user: str, comment: str, feedback: Sequence[str] = ()) -> ET.Element:
    """A turnout's bean. `feedback` names the sensors that report it: none (DIRECT: it is where it was last sent), one
    that is active when it is thrown (ONESENSOR), or two, active when it is thrown and when it is closed (TWOSENSOR)."""
    mode = ("DIRECT", "ONESENSOR", "TWOSENSOR")[len(feedback)]
    sensors = {f"sensor{i}": name for i, name in enumerate(feedback, 1)}
    return bean("turnout", {"feedback": mode, **sensors, "inverted": "false", "automate": "Off"}, system, user, comment)


def mast_bean(system: str, user: str, comment: str, off: Iterable[str] = ()) -> ET.Element:
    """A mast's bean by its system name: a mast on signal heads (IF$shsm:, never unlit) or a virtual one (IF$vsm:,
    which may be unlit). `off`: the aspects it must not show."""
    if system.startswith("IF$vsm:"):
        el = bean("virtualsignalmast", {"class": VIRTUAL_MAST_CLASS}, system, user, comment)
        sub(el, "unlit", allowed="yes")
    elif system.startswith("IF$shsm:"):
        el = bean("signalmast", {"class": MAST_CLASS}, system, user, comment)
        sub(el, "unlit", allowed="no")
    else:
        raise SchematicError(f"mast {user!r}: system name {system!r} is neither a head mast (IF$shsm:) nor a virtual "
                             "one (IF$vsm:)")
    if off := list(off):
        box = sub(el, "disabledAspects")
        for aspect in off:
            sub(box, "disabledAspect", aspect)
    return el


def fill(section: ET.Element, new: Iterable[ET.Element], full_pass: Iterable[ET.Element] = ()) -> None:
    """Put the beans `new` into `section` after its settings and with its own beans, all in JMRI's order. For blocks
    `new` is their names-only elements and `full_pass` their full ones, which follow."""
    held = list(elements(section))
    settings = [el for el in held if not system_name(el)]
    section[:] = settings + by_name([el for el in held if system_name(el)] + list(new)) + by_name(full_pass)


# ---------------------------------------------------------------- a LogixNG that sets beans when the file is loaded

class StartNames(NamedTuple):
    """The names of the startup LogixNG's parts: the system names of the LogixNG, its ConditionalNG and the
    DigitalMany that holds the actions, their user name, and `reserved`, the pattern of every system name kept for
    it, its actions' too."""
    logixng: str
    conditional: str
    many: str
    user: str
    reserved: re.Pattern[str]


def _male_socket(el: ET.Element) -> None:
    """The <MaleSocket> JMRI stores under a digital action."""
    m = sub(el, "MaleSocket")
    sub(m, "AbstractDebuggerMaleSocket",
        **{"class": LOGIXNG + "tools.debugger.configurexml.DebuggerMaleDigitalActionSocketXml"})
    a = sub(m, "AbstractMaleSocket", enabled="yes", locked="no", system="no", catchAbortExecution="no",
            **{"class": LOGIXNG + "implementation.configurexml.DefaultMaleDigitalActionSocketXml"})
    sub(a, "errorHandling", "Default")


def start_action(kind: str, name: str, target: str, state: str) -> ET.Element:
    """The action `name` that sets `target`, a "sensor" or "turnout" (`kind`), to `state` (Active, Inactive, Closed or
    Thrown)."""
    tag, cls = ACTION_CLASS[kind]
    a = ET.Element(tag, {"class": cls})
    sub(a, "systemName", name)
    for part, field, value in (("namedBean", "name", target), ("state", "enum", state)):
        el = sub(a, part)
        sub(el, "addressing", "Direct")
        sub(el, field, value)
        sub(el, "listenToMemory", "no")
    _male_socket(a)
    return a


def start_logixng(root: ET.Element, actions: Sequence[ET.Element], names: StartNames) -> None:
    """Add to `root` the LogixNG that runs `actions` (start_action) once when the file is loaded, in their order: a
    LogixNG after those the file has, its ConditionalNG, and a DigitalMany whose sockets A1, A2, ... name the actions.
    JMRI runs a ConditionalNG at startup unless told not to (DefaultLogixNG.execute), so a block whose sensor has no
    hardware does not stay UNKNOWN and hold the masts at Stop. Stops when `root` lacks a LogixNG section or holds a
    reserved name."""
    found = {section_key(s): s for s in reversed(list(elements(root)))}  # the first of a kind
    gone = [k[0] for k in (LOGIXNGS, CONDITIONALNGS, DIGITAL_ACTIONS) if k not in found]
    if gone:
        raise SchematicError(f"the tables have no {', '.join(gone)} section for the startup LogixNG")
    logixngs, conditionals, digital = found[LOGIXNGS], found[CONDITIONALNGS], found[DIGITAL_ACTIONS]
    if any(names.reserved.match(system_name(e)) for sec in (logixngs, conditionals, digital) for e in elements(sec)):
        raise SchematicError("the tables hold the startup LogixNG's names already")
    lx = ET.Element("LogixNG", {"enabled": "yes", "inline": "no"})
    sub(lx, "systemName", names.logixng)
    sub(lx, "userName", names.user)
    sub(sub(lx, "ConditionalNGs"), "systemName", names.conditional)
    last = max((i for i, e in enumerate(logixngs, 1) if e.tag == "LogixNG"), default=len(logixngs))
    logixngs.insert(last, lx)
    cn = sub(conditionals, "ConditionalNG", enabled="yes")
    sub(cn, "systemName", names.conditional)
    sub(cn, "userName", names.user)
    sub(cn, "thread", "0")
    sock = sub(cn, "Socket")
    sub(sock, "socketName", "A")
    sub(sock, "systemName", names.many)
    many = sub(digital, "DigitalMany", **{"class": LOGIXNG + "actions.configurexml.DigitalManyXml"})
    sub(many, "systemName", names.many)
    acts = sub(many, "Actions")
    for i, a in enumerate(actions, 1):
        s = sub(acts, "Socket")
        sub(s, "socketName", f"A{i}")
        sub(s, "systemName", system_name(a))
    _male_socket(many)
    digital.extend(actions)


# ---------------------------------------------------------------- checks

def check_names(root: ET.Element) -> None:
    """Stop when two beans of one kind share a system or user name: JMRI would load only one of them."""
    kinds = {
        "turnout": beans(root, "turnouts", "turnout"),
        "sensor": beans(root, "sensors", "sensor"),
        "head": beans(root, "signalheads", "signalhead"),
        "mast": masts(root),
        "block": [b for b in beans(root, "blocks", "block") if sort_group(b) == "block"],
        "layout block": beans(root, "layoutblocks", "layoutblock"),
        "memory": beans(root, "memories", "memory"),
    }
    bad = [f"{kind} {n!r} x{k}" for kind, els in kinds.items() for name in (system_name, user_name)
           for n, k in Counter(map(name, els)).items() if n and k > 1]
    if bad:
        raise SchematicError("names given twice: " + ", ".join(sorted(bad)[:10]))


def band_blocks(names: Mapping[str, Any]) -> set[str]:
    """Every block one band's Layout Editor names (le) give its track: its OS blocks, a double crossover's corner
    blocks and each track's blocks."""
    return (set(names.get("os", {}).values())
            | {b for v in names.get("xover_blocks", {}).values() if isinstance(v, dict) for b in v.values()}
            | {b for v in names.get("blocks", {}).values() for b in v})


def unbound(root: ET.Element, names: Mapping[str, Mapping[str, Any]], drawn: Iterable[str]) -> list[str]:
    """What a panel uses that is no bean of tables `root`, a line for each band and one for the panel: the turnouts,
    blocks and masts each band's names bind (`names`: {band key: names}) and the blocks the panel draws (`drawn`).
    JMRI finds a turnout or mast by either name and a layout block by its user name."""
    turnouts, have_masts = ({n for el in els for n in (system_name(el), user_name(el)) if n}
                            for els in (beans(root, "turnouts", "turnout"), masts(root)))
    blocks = {user_name(b) for b in beans(root, "layoutblocks", "layoutblock")}
    out = []
    for key, band in names.items():
        lost = {"turnouts": set(band.get("turnouts", {}).values()) - turnouts,
                "blocks": band_blocks(band) - blocks,
                "masts": {m["mast"] for m in band.get("masts", [])} - have_masts}
        if any(lost.values()):
            out.append(f"{key}: " + ", ".join(f"{what} {sorted(n)}" for what, n in lost.items() if n))
    stray = sorted(set(drawn) - blocks)
    return out + ([f"the panel draws blocks {stray}"] if stray else [])
