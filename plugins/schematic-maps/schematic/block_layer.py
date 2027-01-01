"""The blocks of a solved sheet, by rule, with the owner's exceptions.

layer() makes them for the bands of the levels it is given, which are one plan input (one set of edge ids):
- an OS block per switch, "OS <n>". A single crossover is one OS block, or two when the overrides give each half its
  own. A double crossover's four corner blocks are given (`corners`); its node keeps "OS <n>".
- a block per track, by its name (name_tracks). A balloon loop, and a track the overrides split, is two blocks parted
  at its turnback (loop_halves), each named by its strand's given name when the two differ, else "<track> <half>".
- a link, a track between two switches shorter than `link_cm`, is part of the lower-numbered switch's OS block: at a
  double crossover, the corner block of the leg it leaves. Where a home mast at a switch's points faces the link
  (`posts`), the boundary is at the mast and the link is part of the OS block at its other end. A link cut by a
  connector stops: its pieces are on two bands, and no one OS block holds both.
- a track, or its piece at one end, is part of another OS block where the overrides say so (block_overrides). A
  piece at one end is named "<track> at <switch>".

A part (Layer.parts) is a piece of track inside another block. The layer is checked before it is returned: every track
strand is in a block, every part's block is an OS block of its level, and no name is two things on one level (a helix
track is one block across levels). SchematicError names every fault.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple, TypedDict

from .block_overrides import Overrides, Resolved, resolve, split_edges
from .block_pieces import Gift, Problems, end_blocks, given_pieces, is_link, link_block
from .core import JUNCTION, SchematicError, crossover_halves, number_order, switch_number
from .plan_tracks import Band, Bands, LegKey, Levels, Track, edge_key, entry_key, runs, track_names

LINK_CM = 50.0                                  # a shorter track between two switches is part of an OS block
LOOP_HALF = {"B": 1, "C": 2}                    # a balloon loop's half by the switch leg it leaves from


def given_name(t: Track, bi: int, sid: str) -> str:
    """The caller's name of strand `sid` of band `bi`, a strand of track `t` ("" when it has none)."""
    return t.get("names", {}).get((bi, sid), "")


def name_tracks(found: Sequence[Track]) -> None:
    """Fill `name` in each track entry: "Track <given name>" when its strands have one given name between them, else
    the end-switch rule (plan_tracks.track_names). A track whose strands have two keeps the end-switch name, and must
    be split into halves, each named by its own."""
    rest = []
    for t in found:
        names = {given_name(t, t["band"], sid) for sid in t["strands"]} - {""}
        if len(names) == 1:
            t["name"] = f"Track {names.pop()}"
        else:
            rest.append(t)
    track_names(rest)


def half_name(track: str, half: int | None) -> str:
    """One half of a balloon loop or split track ("Track 7 Loop" -> "Track 7 Loop 1"); any other track's name
    unchanged."""
    return track if half is None else f"{track} {half}"


def _half_block(bi: int, t: Track, sid: str, h: int | None, halves: Mapping[str, int]) -> str:
    """The block name of strand `sid` (on band `bi`) of track `t`, or of its half `h`."""
    if h is not None:
        names = {halves[x]: given_name(t, bi, x) for x in t["strands"] if x in halves}
        if names.get(h) and len(set(names.values())) == len(names) == 2:
            return f"Track {names[h]}"
    return half_name(t["name"], h)


def loop_halves(band: Band, split: Mapping[str, str], where: str) -> dict[str, int]:
    """{strand id: 1 or 2} for each balloon loop of `band` (a run that leaves a switch and comes back to it), by the
    leg its strand leaves the switch from (LOOP_HALF), and for each track `split` names ({plan edge: track name},
    block_overrides.split_edges, from the overrides `where`): half 1 the strand at its lower-numbered switch. Stops on
    one not drawn as two strands joined by one turnback, and on a loop not on legs B and C: its halves would be
    ambiguous."""
    nodes, strands = band["nodes"], band["strands"]
    edge_of = {sid: re.sub(r"\.\d+$", "", s["edge"]) for sid, s in strands.items()}
    out: dict[str, int] = {}
    parted: set[str] = set()
    for start, chain, end in runs(band):
        first, last = chain[0][0], chain[-1][0]
        edges = {edge_of[sid] for sid, _ in chain}
        if start[0] == end[0]:
            if nodes[start[0]]["kind"] not in JUNCTION:
                continue
            if len(chain) != 2 or {start[1], end[1]} != set(LOOP_HALF):
                raise SchematicError(
                    f"the balloon loop at switch {nodes[start[0]].get('label')} is drawn as {len(chain)} track(s) on "
                    f"legs {start[1]} and {end[1]}; its halves need two tracks joined by one turnback, on legs B and C")
            out[first], out[last] = LOOP_HALF[start[1]], LOOP_HALF[end[1]]
        elif len(edges) == 1 and edges <= set(split):
            edge, = edges
            parted.add(edge)
            if len(chain) != 2:
                raise SchematicError(f"{split[edge]} is drawn as {len(chain)} track(s); a split track needs two "
                                     "joined by one turnback")
            a, b = (number_order(switch_number(nodes[n].get("label") or n)) for n, _p in (start, end))
            out[first], out[last] = (1, 2) if a <= b else (2, 1)
    stale = sorted(set(split) & set(edge_of.values()) - parted)
    if stale:                                   # the edge is on this band but not a track between two switches
        raise SchematicError(f"{where}: {', '.join(f'{e} ({split[e]})' for e in stale)} is not a track folded at its "
                             "turnback on this band; give the plan edge the track is drawn on")
    return out


class BandBlocks(TypedDict):
    """One band's blocks: `os` {switch node: OS block}, `blocks` {strand: [block, ...] from the strand's first end} (a
    part counts as the block it is part of)."""
    os: dict[str, str]
    blocks: dict[str, list[str]]


class Part(TypedDict):
    """A piece of track inside another block: the block it is part of, its level, its track, length and why."""
    part_of: str
    level: int
    track: Track
    cm: float
    why: str


@dataclass
class Layer:
    """The blocks of the bands of some levels. `bands`: {band index: BandBlocks}; `rows`: {band index: {strand: [name,
    ...]}}, the blocks with a part's own name; `cm`: {block: cm} (an OS block 0: its boundary is at the switch's leg);
    `parts`: {part name: Part}; `tracks`: {block: (track, half)} of the tracks' own blocks; `inside`: {piece name: its
    OS block} of the pieces the overrides keep inside (no part, no block of their own)."""
    bands: dict[int, BandBlocks] = field(default_factory=dict)
    rows: dict[int, dict[str, list[str]]] = field(default_factory=dict)
    cm: dict[str, float] = field(default_factory=dict)
    parts: dict[str, Part] = field(default_factory=dict)
    tracks: dict[str, tuple[Track, int | None]] = field(default_factory=dict)
    inside: dict[str, str] = field(default_factory=dict)


@dataclass
class _Build:
    """What layer() is given, the layer it fills and the problems it finds as it walks the bands."""
    where: str
    given: Resolved
    corners: Mapping[str, Mapping[str, str]]
    posts: Mapping[LegKey, str]
    link_cm: float
    os_prefix: str
    out: Layer = field(default_factory=Layer)
    bad: list[str] = field(default_factory=list)


class _OnBand(NamedTuple):
    bi: int
    title: str
    nodes: Mapping[str, Any]
    level: int
    os_: dict[str, str]
    halves: Mapping[str, int]


Strand = tuple[list[str], list[str]]            # a strand's (blocks, names), from its first end


def layer(bands: Bands, found: Sequence[Track], levels: Levels, overrides: Overrides = Overrides(), *,
          corners: Mapping[str, Mapping[str, str]] | None = None, posts: Mapping[LegKey, str] | None = None,
          link_cm: float = LINK_CM, os_prefix: str = "OS ") -> Layer:
    """The Layer (see the module text) of the bands whose level `levels` holds, from their tracks `found` (named) and
    the owner's `overrides`. `corners`: {double crossover: {leg: corner block}}; `posts`: {(band, switch node, leg):
    the home mast that stands there, facing the track on that leg}; `os_prefix`: what an OS block's name puts before
    the switch number."""
    split = split_edges(found, levels, overrides)
    b = _Build(overrides.where, resolve(bands, found, levels, overrides), corners or {}, posts or {}, link_cm,
               os_prefix)
    track_of = {edge_key(bands[t["band"]][1]["strands"][sid]["edge"]): t for t in found for sid in t["strands"]}
    for bi, (title, band, _o) in enumerate(bands):
        if title not in levels:
            continue
        on = _OnBand(bi, title, band["nodes"], levels[title], _os_blocks(b, bi, band, levels[title]),
                     loop_halves(band, split, b.where))
        got: dict[str, Strand] = {}
        for sid, st in band["strands"].items():
            t = track_of.get(edge_key(st["edge"]))
            strand = _crossover_strand(b, on, sid, st) if t is None else _track_strand(b, on, sid, st, t)
            if strand is not None:
                got[sid] = strand
        b.out.bands[bi] = {"os": on.os_, "blocks": {sid: blocks for sid, (blocks, _names) in got.items()}}
        b.out.rows[bi] = {sid: names for sid, (_blocks, names) in got.items()}
    _check(b, bands, levels, found)
    if b.bad:
        raise SchematicError("; ".join(b.bad))
    return b.out


def _os_blocks(b: _Build, bi: int, band: Band, level: int) -> dict[str, str]:
    """{switch node: OS block} of band `bi`, each at 0 cm, a double crossover's corner blocks too; a single crossover
    with only one half given is a problem."""
    nodes, given = band["nodes"], b.given.halves
    os_: dict[str, str] = {}
    for n, d in nodes.items():
        if d["kind"] in JUNCTION:
            number = switch_number(d.get("label") or n)
            os_[n] = given[(bi, n)].block if (bi, n) in given else f"{b.os_prefix}{number}"
            b.out.cm[os_[n]] = 0.0
            if d["kind"] == "dx":
                b.out.cm.update(dict.fromkeys(b.corners.get(number, {}).values(), 0.0))
    for n, (_leg, m, _sid) in crossover_halves(nodes, band["strands"]).items():
        if n < m and ((bi, n) in given or (bi, m) in given) and (
                (bi, n) not in given or (bi, m) not in given or os_[n] == os_[m]):
            b.bad.append(f"level {level}: crossover {switch_number(nodes[n]['label'])}: give both halves an OS block "
                         f"of their own in {b.where}, or neither")
    return os_


def _crossover_strand(b: _Build, on: _OnBand, sid: str, st: Mapping[str, Any]) -> Strand | None:
    """A strand on no track lies inside a crossover, in its OS block, or in none between two halves with blocks of
    their own; anything else is a problem."""
    nodes, os_ = on.nodes, on.os_
    ends = [n for n, _p in (st["src"], st["dst"]) if nodes[n]["kind"] in JUNCTION]
    links = [n for n, _p in (st["src"], st["dst"]) if nodes[n].get("sub") == "link"]
    if not ends or len(ends) + len(links) != 2 or len({switch_number(nodes[n].get("label")) for n in ends}) != 1:
        b.bad.append(f"level {on.level}: strand {sid} ({st['edge']}) on {on.title!r} is on no track and inside no "
                     "crossover")
        return None
    if len({os_[n] for n in ends}) == 2:
        return None
    return [os_[ends[0]]], [os_[ends[0]]]


def _track_strand(b: _Build, on: _OnBand, sid: str, st: Mapping[str, Any], t: Track) -> Strand | None:
    """The blocks of strand `sid` of track `t`: the track's own, the OS blocks the overrides give its pieces, or the OS
    block a link is part of. None, with the problem added, when the strand cannot be placed."""
    out, h = b.out, on.halves.get(sid)
    name = _half_block(on.bi, t, sid, h, on.halves)
    held = out.tracks.get(name)
    if held is not None and held != (t, h) and held[0]["level"] == t["level"]:
        b.bad.append(f"level {on.level}: {name} names two blocks ({', '.join(held[0]['trial'])} and "
                     f"{', '.join(t['trial'])})")
        return None
    gifts = b.given.tracks.get(entry_key(t))
    if gifts:
        if h:
            b.bad.append(f"level {on.level}: {t['name']} is split in halves and given to OS blocks in {b.where} "
                         f"(lines {', '.join(str(g.line) for g in gifts.values())}): one or the other")
            return None
        return _given_strand(b, on, st, t, gifts)
    if is_link(t, b.link_cm):
        return _link_strand(b, on, t)
    out.tracks[name] = (t, h)
    out.cm[name] = round(t["cm"] / 2, 1) if h else t["cm"]
    return [name], [name]


def _given_strand(b: _Build, on: _OnBand, st: Mapping[str, Any], t: Track, gifts: Mapping[str, Gift]) -> Strand | None:
    """The blocks of a track the overrides give to OS blocks (given_pieces), its parts and `inside` pieces recorded."""
    out, problems = b.out, Problems(on.level, b.where, b.bad)
    ends = end_blocks(t, on.nodes, on.os_, b.corners, problems)
    pieces = given_pieces(t, gifts, t["name"], ends, problems)
    if pieces is None:
        return None
    low = min(ends, key=number_order)
    if st["src"][0] != next(n for (n, _p), end in zip(t["legs"], t["ends"]) if end == ("sw", low)):
        pieces = pieces[::-1]                   # from the strand's first end
    for name, block, line, cm in pieces:
        if line in b.given.inside:
            out.inside[name] = block
        elif line:
            out.parts[name] = Part(part_of=block, level=on.level, track=t, cm=cm, why=f"{b.where} line {line}")
        else:                                   # the rest of the track, its own block
            out.tracks[name], out.cm[name] = (t, None), cm
    return [p.block for p in pieces], [p.block if p.line in b.given.inside else p.name for p in pieces]


def _link_strand(b: _Build, on: _OnBand, t: Track) -> Strand | None:
    """The OS block link `t` is part of (link_block), recorded as a part; None, with the problem added, when it has
    none."""
    if any(k == "sw" and n not in on.os_ for (n, _p), (k, _v) in zip(t["legs"], t["ends"])):
        b.bad.append(f"level {on.level}: {t['name']} is under {b.link_cm:g} cm, a link, and cut by a connector on "
                     f"{on.title!r}: no one OS block holds both its pieces")
        return None
    masts = {str(v): b.posts[(on.bi, *leg)] for leg, (k, v) in zip(t["legs"], t["ends"])
             if k == "sw" and (on.bi, *leg) in b.posts}
    problems = Problems(on.level, b.where, b.bad)
    ends = end_blocks(t, on.nodes, on.os_, b.corners, problems)
    block, why = link_block(t, ends, masts, problems)
    if block is None:
        return None
    b.out.parts[t["name"]] = Part(part_of=block, level=on.level, track=t, cm=t["cm"],
                                  why=f"the rule: under {b.link_cm:g} cm between two switches, so in the {why}")
    return [block], [t["name"]]


def _check(b: _Build, bands: Bands, levels: Levels, found: Sequence[Track]) -> None:
    """Add each fault of the finished layer to the problems."""
    lay = b.out
    os_of_level: dict[int, set[str]] = {}
    for bi, got in lay.bands.items():
        title, band, _o = bands[bi]
        here = os_of_level.setdefault(levels[title], set())
        here.update(got["os"].values())
        for n, d in band["nodes"].items():
            if d["kind"] == "dx":
                here.update(b.corners.get(switch_number(d.get("label") or n), {}).values())
        on_track = {sid for t in found if t["band"] == bi for sid in t["strands"]}
        b.bad += [f"level {levels[title]}: strand {sid} of a track is in no block" for sid in band["strands"]
                  if sid in on_track and sid not in got["blocks"]]
    for t, h in lay.tracks.values():
        names = {given_name(t, t["band"], sid) for sid in t["strands"]} - {""}
        if len(names) > 1 and h is None:
            b.bad.append(f"level {t['level']}: {t['name']} carries names {sorted(names)} but is one block: name one of "
                         f"them, or split it in {b.where}")
    for name, p in lay.parts.items():
        if p["part_of"] not in os_of_level.get(p["level"], ()):
            b.bad.append(f"level {p['level']}: part {name} names {p['part_of']}, no OS block of its level")
        if name in lay.tracks or name in os_of_level.get(p["level"], ()):
            b.bad.append(f"level {p['level']}: {name} is a part and a block")
