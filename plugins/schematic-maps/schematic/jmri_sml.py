"""Signal Mast Logic kept apart from the tables it is for.

JMRI's own discovery writes the logic, from the panel and the masts. discovered_from_store takes it out of a Store made
after a discovery, as a document of its own; merge_discovered puts it into tables built again without it. So the
tables can be built from their sources, and discovery is run again only when the track or the masts change.
missing_logic names the masts a discovery left out or has not seen.
"""
from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping

from .core import SchematicError
from .jmri_xml import beans, elements, finish, masts, sub, system_name, user_name

DISCOVERED_ROOT = "discovered-sml"
DISCOVERED_PROLOG = b'<?xml version="1.0" encoding="UTF-8"?>\n'


def _logics(root: ET.Element) -> list[ET.Element]:
    return beans(root, "signalmastlogics", "signalmastlogic")


def _destinations(logics: Iterable[ET.Element]) -> set[str]:
    return {d.get("destination") or "" for logic in logics for d in logic.findall("destinationMast")}


def discovered_from_store(store: ET.Element) -> ET.Element:
    """The discovered document of a Store's root: its <signalmastlogic> elements in the order stored, and a
    <mastproperties mast="user name"> with each mast's <properties> (discovery sets intermediateSignal)."""
    logics = _logics(store)
    if not logics:
        raise SchematicError("the Store holds no Signal Mast Logic: discovery found nothing, or this is not its Store")
    out = ET.Element(DISCOVERED_ROOT)
    for m in masts(store):
        props = m.find("properties")
        if props is not None:
            sub(out, "mastproperties", mast=user_name(m) or system_name(m)).append(copy.deepcopy(props))
    for logic in logics:
        if not logic.get("source"):
            raise SchematicError("a stored <signalmastlogic> has no source attribute")
        out.append(copy.deepcopy(logic))
    finish(out)
    return out


def read_discovered(root: ET.Element, where: str) -> tuple[list[ET.Element], dict[str, ET.Element]]:
    """([<signalmastlogic>, ...], {mast: <properties>}) of a discovered document; `where` names it in an error."""
    if root.tag != DISCOVERED_ROOT:
        raise SchematicError(f"{where}: the root is <{root.tag}>, not <{DISCOVERED_ROOT}>")
    logics: list[ET.Element] = []
    props: dict[str, ET.Element] = {}
    bad, sources = [], set()
    for el in elements(root):
        if el.tag == "signalmastlogic":
            src = el.get("source") or ""
            if not src or src in sources:
                bad.append(f"a logic with source {src!r} (empty or given twice)")
            sources.add(src)
            logics.append(el)
        elif el.tag == "mastproperties":
            kids = list(elements(el))
            mast = el.get("mast") or ""
            if not mast or mast in props or len(kids) != 1 or kids[0].tag != "properties":
                bad.append(f"mastproperties {mast!r}: needs a mast, given once, and exactly one <properties>")
                continue
            props[mast] = kids[0]
        else:
            bad.append(f"<{el.tag}> is neither signalmastlogic nor mastproperties")
    if bad:
        raise SchematicError(f"{where}: " + "; ".join(bad))
    return logics, props


def merge_discovered(root: ET.Element, logics: Iterable[ET.Element], props: Mapping[str, ET.Element]) -> None:
    """Put the discovered logic into `root`'s <signalmastlogics> after its settings, and each mast's properties into
    that mast before <unlit>. Stops when the logic names a mast the tables do not hold, which means the masts changed
    since discovery ran, and when the tables hold logic already."""
    box = root.find("signalmastlogics")
    if box is None or _logics(root):
        raise SchematicError("the tables have no <signalmastlogics>, or hold logic already")
    logics = list(logics)
    held = {n: m for m in masts(root) for n in (user_name(m), system_name(m)) if n}
    named = sorted({logic.get("source") or "" for logic in logics} | _destinations(logics))
    gone = [n for n in [*named, *props] if n not in held]
    if gone:
        raise SchematicError(f"the discovered logic names masts the tables do not hold ({', '.join(gone[:8])}): run "
                             "discovery again")
    box.extend(copy.deepcopy(logic) for logic in logics)
    for mast, p in props.items():
        el = held[mast]
        if el.find("properties") is not None:
            raise SchematicError(f"mast {mast!r} has properties already")
        unlit = el.find("unlit")
        el.insert(list(el).index(unlit) if unlit is not None else len(el), copy.deepcopy(p))


def missing_logic(root: ET.Element) -> list[str]:
    """The masts of `root` without the logic they need: a mast with heads that is no logic's source, or a virtual mast
    (the end of a route at a buffer stop) that no logic names. Discovery gives every one of them logic, so a gap is a
    mast added or renamed since it ran."""
    logics = _logics(root)
    sources = {logic.get("source") or "" for logic in logics}
    named = sources | _destinations(logics)
    return [user_name(m) or system_name(m) for m in masts(root)
            if (user_name(m) or system_name(m)) not in (sources if m.tag == "signalmast" else named)]
