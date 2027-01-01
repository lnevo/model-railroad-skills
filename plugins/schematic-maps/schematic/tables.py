"""The JMRI tables and panel of one plan: its blocks, turnouts, sensors, signal heads and masts, from the plan and the
owner's facts.

read_plan() solves the plan and runs the block and mast rules on it. tables() names the beans, writes them with jmri_xml
and adds the Layout Editor panel bound to them (tables_panel). The facts are keys of the plan overrides:

    "train_cm": 150                                 the longest train, in cm of the plan; always needed
    "interlockings": {"1": "West", ...}             left out, propose's
    "direction_breaks": [["4B", "9A"]]              the tracks that turn a train back, by the switch legs at their ends;
                                                    left out, those that leave a switch and come back to it
    "signal_system": "basic"                        an entry of signal_systems.SYSTEMS
    "signal_logic": "jmri"                          who works a CATS panel's signals: JMRI's Signal Mast Logic, or
                                                    with "cats" CATS, and then there is no Signal Mast Logic
    "connections": {"M2": "mqtt", "L": "lcc"}       each JMRI connection's prefix and kind (CONNECTIONS)
    "devices": {"turnouts": {"6": "M2T60"},         system names as JMRI has them, by switch number
                "feedback": {"6": ["M2S61", "M2S62"]},  the sensor active when it is thrown, then the one when closed
                "sensors": {"OS 6a": "M2S100"}}     occupancy, by block
    "exceptions": [{"no_mast": "Mast 7LB", "reason": ".."}]     to the block and mast rules, as the module exceptions has

A turnout or occupancy sensor with no name given is internal. Nothing reports an internal one, and a block whose sensor
is unknown holds its signals at Stop, so a LogixNG sets each internal occupancy sensor inactive and each internal turnout
closed when the file is loaded. It sets nothing on a connection.

Every system name comes from a switch number, a block or a mast, so it stays when something else is added; a hidden
mast's is its place in their order. A switch whose double crossover has a block at each corner has none of its own.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from . import (block_layer, cats_tables, direction_breaks, exceptions, jmri_sml, jmri_xml, le, mast_plan, mileposts,
               plan_tracks, propose, sheet, tables_panel)
from .block_overrides import mast_exceptions, split_edges
from .cats_devices import split_system_name
from .cats_templates import LOGICS
from .core import SchematicError, number_order, xover_names
from .jmri_xml import SectionKey, sub
from .mast_rule import Drawn, Rules, home_posts
from .signal_systems import HIDDEN, SYSTEMS, System

CONNECTIONS: dict[str, dict[str, SectionKey]] = {       # {kind: {a system name's type letter: its section}}
    "internal": {"S": jmri_xml.INTERNAL_SENSORS, "T": jmri_xml.INTERNAL_TURNOUTS},
    "mqtt": {"S": jmri_xml.MQTT_SENSORS, "T": jmri_xml.MQTT_TURNOUTS},
    "lcc": {"S": jmri_xml.LCC_SENSORS, "T": jmri_xml.LCC_TURNOUTS},
}
TYPES = {"S": "sensor", "T": "turnout"}
LOOK = {"occupiedsense": "2", "trackcolor": "gray", "occupiedcolor": "red", "extracolor": "white"}
STARTUP = jmri_xml.StartNames("IQ$Start", "IQC$Start", "IQDA$Start", "Internal sensors and turnouts at start",
                              re.compile(r"IQ(?:C|DA)?\$Start"))
HO = 87.1
Beans = dict[SectionKey, list[ET.Element]]


class Facts(NamedTuple):
    """The owner's facts: `prefixes` {connection prefix: kind}, and the system names of `turnouts` and their `feedback`
    by switch number and of the occupancy `sensors` by block."""
    system: System
    signal_logic: str
    prefixes: Mapping[str, str]
    turnouts: Mapping[str, str]
    feedback: Mapping[str, Sequence[str]]
    sensors: Mapping[str, str]


class Plan(NamedTuple):
    """A solved plan: its `switches` by number, its `blocks` {name: cm}, its `masts`, the `log` of what was
    proposed and what could not be drawn, and the `drawing` its panel is made from."""
    switches: list[str]
    blocks: dict[str, float]
    masts: mast_plan.MastPlan
    log: list[str]
    drawing: tables_panel.Drawing


# ---------------------------------------------------------------- the plan

def _name_helixes(drawn: Drawn, between: Mapping[str, float]) -> None:
    """Make one block of a helix track drawn on two bands: both its pieces take its name, and its whole length, with the
    inches `between` them by its name in upper case."""
    ends: dict[str, list[plan_tracks.Track]] = {}
    for t in drawn.found:
        nodes, strands = (drawn.bands[t["band"]][1][k] for k in ("nodes", "strands"))
        for n, _leg in t["legs"]:
            if nodes[n].get("sub") == "helix" and (t["band"], n) in drawn.joined:
                name = strands[next(iter(plan_tracks.strands_at(nodes[n]).values()))]["name"]
                t["names"] = {(t["band"], sid): name for sid in t["strands"]}
                ends.setdefault(name, []).append(t)
    for name, pieces in ends.items():
        whole = round(sum(t["cm"] for t in pieces) + between.get(name.upper(), 0.0) * 2.54, 1)
        for t in pieces:
            t["cm"] = whole


def _with_mileposts(bands: plan_tracks.Bands, g: Mapping[str, Any], opts: Mapping[str, Any]) -> plan_tracks.Bands:
    """`bands` with the milepost count, which the intermediate masts are numbered from, whether or not the sheet shows it. Without a `milepost_origin` they have none."""
    if not opts.get("milepost_origin"):
        return bands
    count = mileposts.compute([g], [dict(opts, scale_ratio=opts.get("scale_ratio") or HO)])[0]["edges"]
    return [(title, dict(band, mp=count), o) for title, band, o in bands]


def _rails(g: Mapping[str, Any], opts: Mapping[str, Any], bands: plan_tracks.Bands,
           guessed: bool) -> dict[int, direction_breaks.Rail]:
    breaks = opts.get("direction_breaks")
    if breaks is None:
        breaks = [direction_breaks.edge_legs(g["nodes"], e) for e in direction_breaks.switch_tracks(g)
                  if e["u"] == e["v"]]
    rail = direction_breaks.solve(g, opts, [tuple(b) for b in breaks], "direction_breaks", guessed)
    return {bi: direction_breaks.band_rail(title, band, rail) for bi, (title, band, _o) in enumerate(bands)}


def train_cm(opts: Mapping[str, Any]) -> float:
    cm = opts.get("train_cm")
    if isinstance(cm, bool) or not isinstance(cm, (int, float)) or not cm > 0:
        raise SchematicError('the plan overrides need the longest train in cm, above 0: "train_cm": 150, not '
                             f"{cm!r}")
    return float(cm)


def read_plan(graph: str | Path, name: str, data: str | Path) -> Plan:
    """The blocks and masts of plan graph `graph`, whose layer files in `data` are `name`'s."""
    opts = sheet.options(name, data, preferences=False)
    long_cm = train_cm(opts)
    rows = exceptions.read(opts)
    asked = propose.propose(graph, opts, long_cm)
    guessed = not opts.get("main_route")
    opts["main_route"] = asked.main_route
    g = sheet.prepare(graph, dict(opts), [])
    drawing = sheet.build([(graph, name)], data)
    lost = [f"{line}; its blocks and switches are not in the tables" for line in drawing.log if ": not drawn, " in line]
    bands = _with_mileposts(drawing.bands, g, opts)
    levels = {title: level for level, (title, _b, _o) in enumerate(bands, 1)}
    joined = le.partners(bands)
    found = plan_tracks.tracks(bands, joined, dict.fromkeys(levels.values(), "Helix"), levels)
    drawn = Drawn(bands, joined, found, levels, _rails(g, opts, bands, guessed))
    _name_helixes(drawn, mileposts.helix_lengths([g], opts.get("helix_length_in"))[1])
    block_layer.name_tracks(found)
    numbers = [tables_panel.switches(band) for _t, band, _o in bands]
    corners = {number: {leg: b for leg, b in xover_names(band["nodes"][n], n).items() if leg != "X"}
               for (_t, band, _o), got in zip(bands, numbers) for n, number in got.items()
               if band["nodes"][n]["kind"] == "dx"}
    given = exceptions.overrides(rows, found, corners)
    rules = Rules(asked.interlockings, long_cm, corners, frozenset(split_edges(found, levels, given).values()),
                  given=mast_exceptions(found, levels, given))
    home = exceptions.home_masts(rows, drawn, rules)
    layer = block_layer.layer(bands, found, levels, given, corners=corners, posts=home_posts(home))
    exceptions.check_buffer_stops(rows, drawn, home)
    naming = mast_plan.Naming(dict.fromkeys(levels.values(), mast_plan.Line()), opts.get("scale_ratio") or HO,
                              tables_panel.bumper_name)
    masts = mast_plan.plan(drawn, rules, layer, naming, home=home)
    blocks = {b: cm for b, cm in layer.cm.items() if b.removeprefix("OS ") not in corners}
    for part in layer.parts.values():
        blocks[part["part_of"]] += part["cm"]
    panel = tables_panel.Drawing(drawing.bands, layer, drawing.opts, tables_panel.title_of(drawing.opts, name))
    return Plan(sorted({number for got in numbers for number in got.values()}, key=number_order), blocks, masts,
                [*asked.log, *lost], panel)


# ---------------------------------------------------------------- the owner's facts

def _object(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SchematicError(f"{what} must be an object, not {value!r}")
    return value


def read_signal_logic(opts: Mapping[str, Any]) -> str:
    """Who works the signals, one of cats_templates.LOGICS."""
    logic = opts.get("signal_logic", LOGICS[0])
    if logic not in LOGICS:
        raise SchematicError(f"signal_logic {logic!r} is none of {', '.join(LOGICS)}")
    return logic


def read_facts(opts: Mapping[str, Any], plan: Plan) -> Facts:
    """The Facts of the plan overrides `opts`, checked against the plan they are for."""
    system = opts.get("signal_system", "basic")
    if system not in SYSTEMS:
        raise SchematicError(f"signal_system {system!r} is none of {', '.join(SYSTEMS)}")
    prefixes = {"I": "internal", **_object(opts.get("connections", {}), "connections")}
    for prefix, kind in prefixes.items():
        if not re.fullmatch(r"[A-Z]\d*", prefix) or kind not in CONNECTIONS:
            raise SchematicError(f"connections: {prefix!r}: {kind!r} is not a JMRI connection prefix (a capital letter "
                                 f"and any number) with one of {', '.join(CONNECTIONS)}")
    devices = _object(opts.get("devices", {}), "devices")
    if unknown := sorted(set(devices) - {"turnouts", "feedback", "sensors"}):
        raise SchematicError(f"devices holds turnouts, feedback and sensors, not {', '.join(unknown)}")
    got = {k: _object(devices.get(k, {}), f"devices {k}") for k in ("turnouts", "feedback", "sensors")}
    for key, have, what in (("turnouts", plan.switches, "switch"), ("feedback", plan.switches, "switch"),
                            ("sensors", plan.blocks, "block")):
        if lost := sorted(set(got[key]) - set(have), key=number_order):
            raise SchematicError(f"devices {key}: the plan has no {what} {', '.join(lost)} (it has "
                                 f"{', '.join(sorted(have, key=number_order))})")
    for number, names in got["feedback"].items():
        if not isinstance(names, list) or len(names) not in (1, 2):
            raise SchematicError(f"devices feedback {number}: give a list of one sensor, active when thrown, or two, "
                                 f"thrown then closed, not {names!r}")
        if len(names) == 2 and names[0] == names[1]:
            raise SchematicError(f"devices feedback {number}: {names[0]!r} is given for both thrown and closed")
        if both := [n for n in names if n in got["sensors"].values()]:
            raise SchematicError(f"devices feedback {number}: {both[0]!r} is also the occupancy sensor of a block")
    return Facts(SYSTEMS[system], read_signal_logic(opts), prefixes, got["turnouts"], got["feedback"], got["sensors"])


def section_of(name: Any, letter: str, prefixes: Mapping[str, str], what: str) -> SectionKey:
    """The section of the system name `name` of a sensor ("S") or turnout ("T"), by its connection's prefix."""
    start, address = split_system_name(name) if isinstance(name, str) else ("", "")
    if start[-1:] != letter or start[:-1] not in prefixes or not address:
        raise SchematicError(f"{what}: {name!r} is not the system name of a {TYPES[letter]} (prefix, {letter}, address) "
                             f"on a connection given ({', '.join(prefixes)})")
    kind = prefixes[start[:-1]]
    if kind == "lcc" and not re.fullmatch(r"[^;]+;[^;]+|[TS]\d+", address):
        raise SchematicError(f"{what}: {name!r} needs the two events of an LCC {TYPES[letter]}, with ; between them")
    return CONNECTIONS[kind][letter]


# ---------------------------------------------------------------- the beans

def key_of(name: str) -> str:
    """`name` as a part of a system name: "Track 11 Spur" -> "TRACK-11-SPUR"."""
    return re.sub(r"[^A-Z0-9]+", "-", name.upper()).strip("-")


class _Sensors:
    """The sensors, each written once under the first user name it is given."""

    def __init__(self, beans: Beans, facts: Facts) -> None:
        self.beans, self.facts, self.users = beans, facts, dict[str, str]()

    def add(self, system: str, user: str, comment: str, what: str) -> str:
        """The user name of sensor `system`, added as `user` when it is new."""
        if system not in self.users:
            section = section_of(system, "S", self.facts.prefixes, what)
            self.beans.setdefault(section, []).append(
                jmri_xml.bean("sensor", {"inverted": "false"}, system, user, comment))
            self.users[system] = user
        return self.users[system]


def _turnouts(plan: Plan, facts: Facts, beans: Beans, sensors: _Sensors) -> None:
    for number in plan.switches:
        system, user = facts.turnouts.get(number, f"IT:SWITCH:{key_of(number)}"), tables_panel.turnout_name(number)
        feedback = [sensors.add(name, f"{user} {state}", f"Active when switch {number} is {state}",
                                f"devices feedback {number}")
                    for name, state in zip(facts.feedback.get(number, ()), ("thrown", "closed"))]
        section = section_of(system, "T", facts.prefixes, f"devices turnouts {number}")
        beans.setdefault(section, []).append(jmri_xml.turnout_bean(system, user, f"Plan switch {number}", feedback))


def _blocks(plan: Plan, facts: Facts, beans: Beans, sensors: _Sensors) -> list[ET.Element]:
    """Add the blocks' sensors, full elements and layout blocks; their names-only elements are returned."""
    names_only = []
    for name, cm in plan.blocks.items():
        key = key_of(name)
        sensor = sensors.add(facts.sensors.get(name, f"IS:BLOCK:{key}"), f"{name} occupied",
                             f"Active when {name} is occupied", f"devices sensors {name}")
        first, full, layout = jmri_xml.block_beans(f"IB:{key}", f"ILB:{key}", name, f"{cm:.1f} cm on the plan", cm * 10,
                                                   sensor, LOOK)
        names_only.append(first)
        beans.setdefault(jmri_xml.BLOCKS, []).append(full)
        beans.setdefault(jmri_xml.LAYOUT_BLOCKS, []).append(layout)
    return names_only


def _masts(masts: mast_plan.MastPlan, facts: Facts, beans: Beans) -> None:
    """The masts of the signal system, those a train reads on virtual signal heads and the hidden ones without. Aspects
    are turned off for Signal Mast Logic only: CATS shows no aspect but those its templates name."""
    system = facts.system
    off = {kind: made.off if facts.signal_logic == "jmri" else () for kind, made in system.masts.items()}

    def signal(mast: str, kind: str, comment: str) -> None:
        kind_of = system.masts[kind]
        heads = [f"IH:{mast}" + (f":{i}" if kind_of.heads > 1 else "") for i in range(1, kind_of.heads + 1)]
        for i, head in enumerate(heads, 1):
            user = f"Head {mast}" + (f" {i}" if kind_of.heads > 1 else "")
            beans.setdefault(jmri_xml.HEADS, []).append(
                jmri_xml.bean("signalhead", {"class": jmri_xml.VIRTUAL_HEAD_CLASS}, head, user,
                              f"On {tables_panel.mast_name(mast)}"))
        name = f"IF$shsm:{system.folder}:{kind_of.name}" + "".join(f"({h})" for h in heads)
        beans.setdefault(jmri_xml.MASTS, []).append(
            jmri_xml.mast_bean(name, tables_panel.mast_name(mast), comment, off[kind]))

    for m in masts["home"]:
        signal(m["name"], m["kind"], f"Home signal at switch {m['switch']}, {m['cp'] or 'spur'}; read {m['dir']}bound, "
                                     f"from {m['track']}")
    for x in masts["intermediates"]:
        signal(x["name"], tables_panel.INTERMEDIATE,
               f"Intermediate at milepost {x['milepost']:.2f}; read {x['dir']}bound, from {x['facing']}")
    hidden = system.masts[HIDDEN]
    for i, v in enumerate(masts["virtual"], 1):
        beans.setdefault(jmri_xml.MASTS, []).append(jmri_xml.mast_bean(
            f"IF$vsm:{system.folder}:{hidden.name}(${i:04})", v["name"],
            f"Hidden, at the buffer stop of {v['facing']}: a route ends here", off[HIDDEN]))


def _start_actions(beans: Beans) -> list[ET.Element]:
    """Each internal occupancy sensor set inactive, then each internal turnout closed. An internal feedback sensor is
    not set: its turnout would read a state nothing gave it."""
    occupied = {b.findtext("occupancysensor") for b in beans[jmri_xml.BLOCKS]}
    out = []
    for section, kind, state in ((jmri_xml.INTERNAL_SENSORS, "sensor", "Inactive"),
                                 (jmri_xml.INTERNAL_TURNOUTS, "turnout", "Closed")):
        for el in jmri_xml.by_name(beans.get(section, [])):
            if kind == "turnout" or jmri_xml.user_name(el) in occupied:
                system = jmri_xml.system_name(el)
                out.append(jmri_xml.start_action(kind, f"{STARTUP.many}:{system}", system, state))
    return out


# ---------------------------------------------------------------- the file

def _document(sections: Iterable[SectionKey], thrown: str) -> ET.Element:
    """A tables file with no beans: its version, `sections` and their settings."""
    root = ET.Element("layout-config", jmri_xml.ROOT_ATTRS)
    version = sub(root, "jmriversion")
    for tag, value in (("major", "5"), ("minor", "16"), ("test", "0"), ("modifier", "")):
        sub(version, tag, value)
    for tag, cls in sections:
        sec = sub(root, tag, **{"class": str(cls)})
        if tag == "turnouts":
            sub(sec, "defaultclosedspeed", "Normal")
            sub(sec, "defaultthrownspeed", thrown)
        elif (tag, cls) == jmri_xml.BLOCKS:
            sub(sec, "defaultspeed", "Normal")
        elif (tag, cls) == jmri_xml.LAYOUT_BLOCKS:
            sec.set("blockrouting", "yes")          # Signal Mast Logic is discovered through the block routes
        elif (tag, cls) == jmri_xml.LOGICS:
            sub(sec, "logicDelay", "500")
        elif (tag, cls) == jmri_xml.LOGIXNGS:
            thread = sub(sec, "Thread")
            sub(thread, "id", "0")
            sub(thread, "name", "LogixNG thread")
    return root


def tables(plan: Plan, facts: Facts) -> tuple[ET.Element, list[str]]:
    """(the root of the tables file of `plan`: its beans and its panel, no Signal Mast Logic; notes on the panel)."""
    beans: Beans = {}
    sensors = _Sensors(beans, facts)
    _turnouts(plan, facts, beans, sensors)
    names_only = _blocks(plan, facts, beans, sensors)
    _masts(plan.masts, facts, beans)
    used = [CONNECTIONS[k][letter] for letter in TYPES for k in CONNECTIONS if k in facts.prefixes.values()]
    root = _document([*used, jmri_xml.HEADS, jmri_xml.MASTS, jmri_xml.BLOCKS, jmri_xml.LAYOUT_BLOCKS, jmri_xml.LOGICS,
                      jmri_xml.LOGIXNGS, jmri_xml.CONDITIONALNGS, jmri_xml.DIGITAL_ACTIONS], facts.system.thrown)
    for section in jmri_xml.elements(root):
        made = beans.get(jmri_xml.section_key(section), [])
        if section.tag == "blocks":
            jmri_xml.fill(section, names_only, made)
        else:
            jmri_xml.fill(section, made)
    if actions := _start_actions(beans):
        jmri_xml.start_logixng(root, actions, STARTUP)
    jmri_xml.check_names(root)
    panel, notes = tables_panel.panel(root, plan.drawing, plan.masts, facts.system)
    root.append(panel)
    return root, notes


def merge_logic(root: ET.Element, path: str | Path) -> list[str]:
    """Put the Signal Mast Logic of `path`, a JMRI Store or the document jmri_sml took from one, into `root`. Returns
    the masts it has none for."""
    try:
        given = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise SchematicError(f"{path}: cannot read the Signal Mast Logic ({exc})") from None
    if given.tag == "layout-config":
        given = jmri_sml.discovered_from_store(given)
    jmri_sml.merge_discovered(root, *jmri_sml.read_discovered(given, str(path)))
    return jmri_sml.missing_logic(root)


def text(root: ET.Element) -> bytes:
    """The file of `root`, its beans in the order JMRI stores them."""
    jmri_xml.jmri_sort(root)
    jmri_xml.finish(root)
    return jmri_xml.PROLOG + ET.tostring(root, encoding="unicode").encode() + jmri_xml.EPILOG


def summary(root: ET.Element) -> str:
    """How many beans of each kind `root` holds, and its panel."""
    masts = jmri_xml.masts(root)
    hidden = sum(m.tag == "virtualsignalmast" for m in masts)
    counts = [(len(jmri_xml.beans(root, f"{kind}s", kind)), kind) for kind in ("turnout", "sensor", "layoutblock",
                                                                            "signalhead", "signalmastlogic")]
    given = ", ".join(f"{n} {kind}s" for n, kind in counts)
    return (f"{given.replace('layoutblock', 'block')}, {len(masts)} signalmasts ({hidden} hidden), panel "
            f"{root.find('LayoutEditor').get('name')!r}")


def write(graph: str | Path, name: str, data: str | Path, out: str | Path, logic: str | Path | None = None,
          cats_bindings: str | Path | None = None) -> list[str]:
    """Write the tables of a plan to `out`, with the Signal Mast Logic of `logic` when given, and the bindings of a CATS
    panel to the same devices to `cats_bindings` when given. Returns what to tell the owner."""
    opts = sheet.options(name, data, preferences=False)
    if read_signal_logic(opts) == "cats" and logic:
        raise SchematicError("signal_logic is cats in the plan overrides, so CATS sets the signals and the tables hold no "
                             "Signal Mast Logic: a mast has one owner. Leave out --logic, or set signal_logic to jmri")
    plan = read_plan(graph, name, data)
    facts = read_facts(opts, plan)
    root, notes = tables(plan, facts)
    log = [*plan.log, *notes]
    if logic:
        if gaps := merge_logic(root, logic):
            log.append(f"no Signal Mast Logic for {', '.join(gaps)}: run JMRI's discovery again")
    files = [(out, "tables", text(root))]
    wrote = [f"wrote {out}: {summary(root)}"]
    if cats_bindings:
        given, said = cats_tables.bindings(root, plan.drawing, plan.masts, facts.system, facts.signal_logic)
        log += said
        files.append((cats_bindings, "CATS bindings", (json.dumps(given, indent=1) + "\n").encode()))
        wrote.append(f"wrote {cats_bindings}: CATS bindings of " +
                     ", ".join(f"{len(given[k])} {k}" for k in ("switches", "blocks", "masts")))
    for path, what, made in files:
        try:
            Path(path).write_bytes(made)
        except OSError as exc:
            raise SchematicError(f"{path}: cannot write the {what} ({exc.strerror})") from None
    by, limit = (("CATS", facts.system.cats_limit) if facts.signal_logic == "cats" else
                 ("JMRI's Signal Mast Logic", facts.system.limit))
    return [*log, f"signals: {facts.system.folder}, set by {by}. {limit}", *wrote]
