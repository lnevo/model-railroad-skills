"""Checks that every mast a Layout Editor panel was asked for stands in the one slot that fits it.

    check_unplaced(P)                                           # le.panel's Panel: no mast was left without a slot
    check_masts(le.to_xml(P, "check"), masts, turnouts, "masts.csv")

The plugin puts a mast in the first slot that fits; these stop where a second one fits as well, so no mast stands on a
guess.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from .core import SchematicError
from .slots import Index


def check_masts(panel: ET.Element, masts: Mapping[str, Sequence[Mapping[str, Any]]],
                turnouts: Mapping[str, tuple[str | None, str]], listed_in: str) -> None:
    """Every band's masts against the <LayoutEditor> element `panel`. `masts`: {band key: the masts of that band's
    names, each with its kind of slot, facing and protected blocks and, for one of two masts on one turnout, its
    `leg`}. `turnouts`: {mast: (the turnout name its switch is bound by, or None, its kind of slot)}, from the file
    named `listed_in` in the messages.

    Stop when a mast is not on the panel or is bound in two slots; stands in a slot of another kind, or one JMRI does
    not resolve to its facing and protected blocks (a virtual mast at a buffer stop protects none); fits more than one
    slot of its kind with its blocks (on its switch's turnout and its leg, for a turnout mast); stands on another
    turnout than its switch's or on the other leg than its `leg`; or when the panel has a mast no band asks for."""
    ix = Index(panel)
    fits = defaultdict(list)
    for c in ix.candidates():
        f, pr = ix.blocks(*c)
        fits[(c[0], f, tuple(pr))].append(c)
    placed = {}
    for m in ix.masts():
        if m["mast"] in placed:
            raise SchematicError(f"mast {m['mast']} is bound in two slots of the new panel")
        placed[m["mast"]] = m
    asked, bad = {}, []
    for key, band_masts in masts.items():
        for m in band_masts:
            if m["mast"] in asked:
                bad.append(f"{m['mast']} is asked for on {asked[m['mast']][0]} and {key}")
            asked[m["mast"]] = (key, m)
    bad += [f"{name} was not asked for" for name in sorted(set(placed) - set(asked))]
    for name, (key, m) in asked.items():
        got = placed.get(name)
        if got is None:
            bad.append(f"{name} ({key}) is not on the panel")
            continue
        where = f"{name} ({key}) at {got['ident']} {got['slot']}"
        if (got["facing"], list(got["protects"])) != (m["facing"], list(m["protects"])):
            bad.append(f"{where} faces {got['facing']} and protects {got['protects']}, not {m['facing']} into "
                       f"{m['protects']}")
        if got["kind"] != m["kind"]:        # its turnout, leg and other slots mean nothing in a slot of another kind
            bad.append(f"{where} is in a {got['kind']} slot, not a {m['kind']} one")
            continue
        same = fits[(got["kind"], got["facing"], tuple(got["protects"]))]
        if m["kind"] == "turnout":
            want, kind = turnouts.get(name, (None, None))
            if kind is None:
                bad.append(f"{name} ({key}) is a turnout mast on the panel, but {listed_in} does not list it")
            elif want is None:
                bad.append(f"{name} ({key}) is a turnout mast on the panel, but {listed_in} gives it no switch (a "
                           f"{kind} mast there)")
            elif got.get("turnout") != want:
                bad.append(f"{name} ({key}) is on turnout {got.get('turnout')}, its switch's is {want} ({listed_in})")
            same = [c for c in same if ix.turnouts[c[1]].get("turnoutname") == want]
        if m.get("leg"):                    # a turnout mast (the plugin allows a leg on no other kind)
            def normal(c):
                return "B" if ix.turnouts[c[1]].get("continuing") == "2" else "C"
            if got["slot"] not in ("B", "C"):
                bad.append(f"{name} ({key}) has leg {m['leg']} but stands on leg {got['slot']} of {got['ident']}, not "
                           "B or C")
            elif (got["slot"] == normal((got["kind"], got["ident"]))) != (m["leg"] == "normal"):
                bad.append(f"{name} ({key}) is on leg {got['slot']} of {got['ident']}, not its {m['leg']} leg")
            same = [c for c in same if c[2] in ("B", "C") and (c[2] == normal(c)) == (m["leg"] == "normal")]
        if len(same) > 1:
            bad.append(f"{name} ({key}) fits {len(same)} slots ({', '.join(f'{c[1]} {c[2]}' for c in same)}): which "
                       "one is a guess")
    if bad:
        raise SchematicError("masts not placed for certain: " + "; ".join(bad))


def check_unplaced(P) -> list[str]:
    """Stop on any mast le.panel could not place; a note for each buffer-stop mast it moved to a helix join."""
    if P.unplaced:
        raise SchematicError("masts with no matching slot on the new panel: " +
                             "; ".join(f"{mast}: {why}" for _t, mast, why in P.unplaced))
    return [f"{mast}: {why}" for _t, mast, why in P.moved]
