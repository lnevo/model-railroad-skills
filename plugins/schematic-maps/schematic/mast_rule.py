"""The home masts of a solved sheet, by rule.

home_masts() puts a home mast where each track that enters an interlocking meets one of its switches, unless the track
ends at a bumper and is too short to hold a train. A track that holds a train is never inside an interlocking: one
between two switches of the owner's list splits them into two interlockings (49 CFR 236.753: the limits are the opposing
home signals), or leaves the interlocking and comes back to it where a shorter way joins them too. The owner's
exceptions (block_overrides.mast_exceptions) leave a home mast out, or put an exit dwarf on a spur.

A mast is named by its switch number plus one and L or R: L where it is read by a westbound train, R by an eastbound
one. Two of one number and letter take A and B in the plan order of the tracks they face (plan_tracks.letter_order). It
has two heads where a route it governs can still diverge inside the interlocking, or past a mast left out that would
have two, and is high (searchlight) on running track, a dwarf (low) elsewhere. Running track is the main route, a track
that joins two interlockings (running_tracks), and what the owner adds. `kind` is the JMRI `basic` appearance: only the
two-head ones show a diverging aspect there.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple, NotRequired, TypedDict

from .block_layer import LOOP_HALF, half_name
from .block_overrides import MastExceptions
from .core import JUNCTION, TAU, SchematicError, number_order, switch_number
from .mast_routes import facing_on_route, legs_passed
from .plan_tracks import (Band, Bands, End, Joined, Leg, LegKey, Levels, Track, TrackEnd, by_leg, far_leg, leg_ends,
                          leg_keys, letter_order, strands_at)


class Drawn(NamedTuple):
    """The solved sheet as the mast rules read it: its `bands` and `joined` connectors (le.partners), the named tracks
    `found` of the bands in `levels`, and `rails` {band: {switch node: +1 or -1}}, which way each switch faces
    (direction_breaks.band_rail)."""
    bands: Bands
    joined: Joined
    found: Sequence[Track]
    levels: Levels
    rails: Mapping[int, Mapping[str, int]]


class Stretch(TypedDict):
    """What decides whether a track parts an interlocking: its ends and its length. A Track is one."""
    ends: tuple[End, End]
    cm: float


class Rules(NamedTuple):
    """The owner's facts the masts are placed by: `cp_of` {switch number: interlocking}; `long_cm`, what a track must
    be longer than to hold a train; `corners` {double crossover: {leg: corner block}}; `split`, the names of the tracks
    parted in two blocks; `no_train`, the tracks that hold no train however long, by their two switches, so they split
    no interlocking; `given`, the owner's other mast exceptions."""
    cp_of: Mapping[str, str]
    long_cm: float
    corners: Mapping[str, Mapping[str, str]] = {}
    split: frozenset[str] = frozenset()
    no_train: frozenset[frozenset[str]] = frozenset()
    given: MastExceptions = MastExceptions()


class HomeMast(TypedDict):
    """A home mast at leg `leg` of switch node `node`, at strand `strand` on row `row` of band `band`: `cp` its
    interlocking as the owner lists it ("" in none), `dir` the way it looks, `track` the block it faces,
    `half` that block's half of a balloon loop (0 on any other track), `protects` a double crossover's corner block (""
    at any other switch). `facing` and `id` are the caller's to fill."""
    level: int
    cp: str
    switch: str
    number: int
    letter: str
    dir: str
    protects: str
    heads: int
    row: int
    track: str
    band: int
    half: int
    node: str
    leg: str
    strand: str
    running: bool
    kind: NotRequired[str]
    name: NotRequired[str]
    facing: NotRequired[str]
    id: NotRequired[str]


LetterOrder = tuple[Any, ...]                   # letter_order of a mast's track


class LegSpot(NamedTuple):
    """Leg `leg` of switch node `node` on band `band`, where a mast may stand; `eastward`: a train that leaves the
    switch by this leg runs east."""
    level: int
    band: int
    node: str
    leg: str
    strand: str
    row: int
    eastward: bool


def holds_train(t: Stretch, rules: Rules) -> bool:
    """Whether track `t` is longer than a train, unless the owner says it holds none."""
    return t["cm"] > rules.long_cm and frozenset(v for _k, v in t["ends"]) not in rules.no_train


def interlockings(found: Sequence[Stretch], rules: Rules) -> dict[str, tuple[str, str]]:
    """{switch number: its interlocking}, the owner's (`rules.cp_of`) split at each track that holds a train: the
    owner's name and the lowest of its switches that shorter tracks inside it join to that one."""
    near: defaultdict[str, set[str]] = defaultdict(set)
    for t in found:
        ends = [v for k, v in t["ends"] if k == "sw" and v is not None]
        if (len(ends) == 2 and rules.cp_of.get(ends[0]) == rules.cp_of.get(ends[1])
                and not holds_train(t, rules)):
            near[ends[0]].add(ends[1])
            near[ends[1]].add(ends[0])
    out: dict[str, tuple[str, str]] = {}
    for first in sorted(rules.cp_of, key=number_order):
        group, todo = {first}, [first]
        while todo:
            todo += (new := near[todo.pop()] - group)
            group |= new
        for s in group:
            out.setdefault(s, (rules.cp_of[s], first))
    return out


def running_names(drawn: Drawn, rules: Rules) -> set[str]:
    """The names of the tracks off the main route that count as running track."""
    return running_tracks(drawn.bands, drawn.found, interlockings(drawn.found, rules)) | rules.given.running


def through_leg(band: Band, node: str, leg: str) -> str | None:
    """The leg a train leaves a single crossover's half `node` by when it enters at `leg` and keeps to the half's
    through route (the points, A, and the leg that does not join the other half). None where `node` is no crossover
    half (no leg joins a switch of the same number) and where `leg` is the leg into the other half."""
    nodes, strands = band["nodes"], band["strands"]
    number = switch_number(nodes[node].get("label"))
    legs = strands_at(nodes[node])
    cross = []
    for p, sid in legs.items():
        other, _port = far_leg(strands[sid], node)
        d = nodes[other]
        if other != node and d["kind"] == "switch" and switch_number(d.get("label")) == number:
            cross.append(p)
    if len(cross) != 1 or leg == cross[0] or len(legs) != 3:
        return None
    rest, = (p for p in legs if p not in (cross[0], leg))
    return rest if "A" in (leg, rest) else None


def running_tracks(bands: Bands, found: Sequence[Track], cp_of: Mapping[str, Any]) -> set[str]:
    """The names of the tracks off the main route that join two different interlockings (`cp_of`, interlockings): a
    chain of them that runs from one to the other, and may run on along the through route of a crossover half in no
    interlocking (through_leg). A passing siding between two interlockings is one; a spur, a loop, a track up a
    helix or one that ends in a yard is not."""
    legs = by_leg(found)

    def walk(at: LegKey, chain: dict[int, Track]) -> Any:
        """The interlocking a chain reaches leaving a track at its end `at`, or None; `chain` collects its tracks."""
        while True:
            bi, n, p = at
            band = bands[bi][1]
            d = band["nodes"][n]
            if d["kind"] not in JUNCTION:
                return None
            number = switch_number(d["label"])
            if number in cp_of:
                return cp_of[number]
            out_leg = through_leg(band, n, p)
            nxt = legs.get((bi, n, out_leg)) if out_leg else None
            if nxt is None or nxt["main"] or nxt["loop"] or id(nxt) in chain:
                return None
            chain[id(nxt)] = nxt
            a, b = leg_keys(nxt)
            at = b if a == (bi, n, out_leg) else a

    out: set[str] = set()
    for t in found:
        if t["main"] or t["loop"] or any(k != "sw" for k, _v in t["ends"]):
            continue
        chain = {id(t): t}
        ends = [walk(at, chain) for at in leg_keys(t)]
        if ends[0] and ends[1] and ends[0] != ends[1]:
            out |= {u["name"] for u in chain.values()}
    return out


def home_masts(drawn: Drawn, rules: Rules) -> list[HomeMast]:
    """The home masts of the bands in `drawn.levels` (see the module text), named, in the order of the bands and their
    switches."""
    bands = drawn.bands
    ends = leg_ends(drawn.found)
    running = running_names(drawn, rules)
    out: list[HomeMast] = []
    left_out: list[HomeMast] = []
    order: dict[LegKey, LetterOrder] = {}
    for bi, (title, band, _o) in enumerate(bands):
        if title not in drawn.levels:
            continue
        rail, srow = rail_of(drawn, bi), band["R"]["srow"]
        for n, d in band["nodes"].items():
            if d["kind"] not in JUNCTION or n not in rail:
                continue
            for p, sid in sorted(strands_at(d).items()):
                if (bi, n, p) not in ends:
                    continue
                spot = LegSpot(drawn.levels[title], bi, n, p, sid, srow.get(sid, 0), TAU[p] * rail[n] == 1)
                got = leg_mast(spot, d, ends[(bi, n, p)], rules, running)
                if got is None:
                    continue
                if (ends[(bi, n, p)][0]["name"], got[0]["switch"]) in rules.given.no_home:
                    left_out.append(got[0])
                else:
                    out.append(got[0])
                    order[(bi, n, p)] = got[1]
    letter_masts(out, order)
    for m in (*out, *left_out):
        if m["heads"] == 1 and facing_on_route(bands[m["band"]][1], m["node"], m["leg"], rules.cp_of, rules.long_cm):
            m["heads"] = 2
    diverging = {(m["band"], m["node"], m["leg"]) for m in left_out if m["heads"] == 2}
    posts = mast_legs(out)
    for m in out:
        if m["heads"] == 1 and diverging and diverging & legs_passed(bands, (m["band"], m["node"], m["leg"]), posts,
                                                                     drawn.joined):
            m["heads"] = 2
        m["kind"] = f"{'two' if m['heads'] == 2 else 'one'}-{'searchlight' if m['running'] else 'low'}"
    return out


def rail_of(drawn: Drawn, bi: int) -> Mapping[str, int]:
    """Which way each switch of band `bi` faces."""
    if bi not in drawn.rails:
        raise SchematicError(f"{drawn.bands[bi][0]}: no switch directions (direction_breaks) for this band")
    return drawn.rails[bi]


def leg_mast(spot: LegSpot, d: Mapping[str, Any], hit: TrackEnd, rules: Rules,
             running: set[str]) -> tuple[HomeMast, LetterOrder] | None:
    """The home mast at switch leg `spot` (switch node `d`, the track `hit` leaving it) with its letter order, or None
    where the rule puts none; one the owner leaves out is given too. `running`: running_names'."""
    t, (kind, far) = hit
    number, p = switch_number(d["label"]), spot.leg
    cp = rules.cp_of.get(number)
    if t["name"] in rules.given.exit_dwarfs:
        return (_home_mast(spot, cp or "", number, 1, track=t["name"], protects=_corner(d, number, p, rules)),
                letter_order(t, 0, p))
    if cp is None:
        return None
    loop = t["loop"] and (kind, far) == ("sw", number)          # comes back to this switch
    inside = kind == "sw" and far is not None and rules.cp_of.get(far) == cp and not loop
    if (kind == "bumper" or inside) and not holds_train(t, rules):
        return None
    if t["loop"] and p not in LOOP_HALF:
        raise SchematicError(f"Switch {number}: balloon loop {t['name']} leaves from leg {p}; a loop's halves leave "
                             f"from legs {' and '.join(LOOP_HALF)}")
    half = LOOP_HALF[p] if t["loop"] else 0
    split_half = 0
    if t["name"] in rules.split:                # half 1 at the lower-numbered switch, as block_layer.loop_halves
        low = min((v for k, v in t["ends"] if k == "sw" and v is not None), key=number_order)
        split_half = 1 if number == low else 2
    mast = _home_mast(spot, cp, number, 2 if p == "A" or d["kind"] == "dx" else 1,
                      track=half_name(t["name"], half or split_half or None), half=half,
                      protects=_corner(d, number, p, rules), running=t["main"] or t["name"] in running)
    return mast, letter_order(t, half, p)


def _corner(d: Mapping[str, Any], number: str, leg: str, rules: Rules) -> str:
    """The corner block at leg `leg` of switch node `d`, numbered `number`: "" where it is no double crossover."""
    if d["kind"] != "dx":
        return ""
    if not (corner := rules.corners.get(number, {}).get(leg, "")):
        raise SchematicError(f"double crossover {number}: no corner block given for leg {leg}")
    return corner


def _home_mast(spot: LegSpot, cp: str, switch: str, heads: int, *, track: str, half: int = 0, protects: str = "",
               running: bool = False) -> HomeMast:
    if not switch.isdecimal():
        raise SchematicError(f"switch {switch}: a home mast is numbered one above its switch, which needs a number")
    letter, way = ("L", "west") if spot.eastward else ("R", "east")
    return HomeMast(level=spot.level, cp=cp, switch=switch, number=int(switch) + 1, letter=letter, dir=way,
                    protects=protects, heads=heads, row=spot.row, track=track, band=spot.band, half=half,
                    node=spot.node, leg=spot.leg, strand=spot.strand, running=running)


def mast_legs(masts: Iterable[HomeMast]) -> dict[int, set[Leg]]:
    """{band: {(switch node, leg)}} of `masts`, the posts mast_routes walks to."""
    out: defaultdict[int, set[Leg]] = defaultdict(set)
    for m in masts:
        out[m["band"]].add((m["node"], m["leg"]))
    return out


def letter_masts(masts: Iterable[HomeMast], order: Mapping[LegKey, LetterOrder]) -> None:
    """Name each of `masts`, in place, with A and B where two share a number and letter, by `order`: a balloon loop's A
    mast faces its half 1 (leg B), its B mast half 2. It stops on three."""
    groups: defaultdict[tuple[int, str], list[HomeMast]] = defaultdict(list)
    for m in masts:
        groups[(m["number"], m["letter"])].append(m)
    for (number, letter), ms in groups.items():
        if len(ms) > 2:
            raise SchematicError(f"switch {number - 1}: {len(ms)} masts for direction {letter}; there are names for "
                                 "two (A and B)")
        ms.sort(key=lambda m: order[(m["band"], m["node"], m["leg"])])
        for i, m in enumerate(ms):
            m["name"] = f"{number}{letter}" + ("AB"[i] if len(ms) == 2 else "")


def home_posts(masts: Iterable[HomeMast]) -> dict[LegKey, str]:
    """{(band, switch node, leg): mast name} of home masts, for block_layer.layer's `posts`: a short link that a mast
    faces from its own switch is part of the OS block at its other end, so the block boundary is at the mast."""
    return {(m["band"], m["node"], m["leg"]): m["name"] for m in masts}
