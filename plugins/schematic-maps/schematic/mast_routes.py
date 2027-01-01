"""The routes a train can take from a switch leg on a solved sheet: where they end and which points they meet facing.

route_ends() walks every route from a switch leg to the next mast or the end of track, reaches_signal() says whether
one of them reaches another signal, and facing_on_route() lists the switches whose points a route meets facing inside
one interlocking.
"""
from __future__ import annotations

from collections.abc import Mapping

from .core import JUNCTION, SchematicError, number_order, switch_number
from .plan_tracks import Band, Bands, Joined, Leg, LegKey, far_leg, strands_at

Posts = Mapping[int, set[Leg]]      # {band: {(node, leg)}} of the masts

# Where a train leaves a switch by, entering it at a leg: a plain switch's points (A) choose B or C, and B or C trail
# to A; a double crossover joins A to B and C, and D to C and B (through tracks A-B and D-C, and both diagonals).
EXITS = {"switch": {"A": "BC", "B": "A", "C": "A"}, "dx": {"A": "BC", "B": "AD", "C": "DA", "D": "CB"}}


def reaches_signal(bands: Bands, start: LegKey, posts: Posts, joined: Joined) -> bool:
    """True when some route of a train entering a switch at `start` reaches another signal: a switch leg in `posts`
    that it enters by, other than the one it starts at, or an end where the track runs on, a helix end (its signals
    are the other level's) or an open end (off the drawing). A connector that `joined` pairs is followed to the other
    band, and is a bumper when it is not paired. Every route is walked through switches and turnbacks to the next mast
    or the end of track."""
    return route_ends(bands, start, posts, joined)[0]


def _far_end(bands: Bands, joined: Joined, b: int, n: str, x: str) -> LegKey:
    """(band, node, port) a train reaches leaving node `n` of band `b` by its port `x`, on through any turnback and
    joined connector."""
    while True:
        nodes, strands = bands[b][1]["nodes"], bands[b][1]["strands"]
        s = strands[strands_at(nodes[n])[x]]
        m, q = s["dst"] if tuple(s["src"]) == (n, x) else s["src"]
        d = nodes[m]
        if d["kind"].startswith("turn"):
            onward = [k for k in strands_at(d) if k != q]
            if len(onward) != 1:
                raise SchematicError(f"turnback {m} on {bands[b][0]} has {len(onward) + 1} tracks, not two")
            n, x = m, onward[0]
        elif d["kind"] == "end" and d.get("sub") == "link" and (b, m) in joined:
            b, n = joined[(b, m)]
            x = next(iter(strands_at(bands[b][1]["nodes"][n])))
        else:
            return b, m, q


def route_ends(bands: Bands, start: LegKey, posts: Posts, joined: Joined) -> tuple[bool, set[tuple[int, str]]]:
    """(reaches a signal, {(band, buffer stop node)} reached before any mast) over every route of a train entering a
    switch at `start`, walked as reaches_signal says: a route that reaches a signal stops there, the others run on."""
    todo, seen, signal = [start], {start}, False
    bumpers: set[tuple[int, str]] = set()
    while todo:
        b, n, p = todo.pop()
        d = bands[b][1]["nodes"][n]
        if d["kind"] not in EXITS:
            raise SchematicError(f"a route on {bands[b][0]} starts at {d['kind']} node {n}, which is no switch")
        for x in EXITS[d["kind"]][p]:
            if x not in strands_at(d):
                continue
            here = _far_end(bands, joined, b, n, x)
            fb, m, q = here
            end = bands[fb][1]["nodes"][m]
            if end["kind"] not in EXITS:
                if end.get("sub") in ("helix", "open"):
                    signal = True
                elif end.get("sub") == "bumper":
                    bumpers.add((fb, m))
            elif here != start and (m, q) in posts.get(fb, ()):
                signal = True
            elif here not in seen:
                seen.add(here)
                todo.append(here)
    return signal, bumpers


def facing_on_route(band: Band, node: str, leg: str, cp_of: Mapping[str, str], long_cm: float) -> list[str]:
    """The switch numbers whose points a train meets facing, on any route from entering switch `node` at `leg`, inside
    the interlocking that switch is in (`cp_of`, {switch number: interlocking}), before it leaves it or reaches the
    next signal: a track longer than `long_cm` inside the interlocking holds signals of its own, so the walk stops
    there. Turnbacks are followed. A home mast with one of these on a route it governs needs its diverging aspects."""
    nodes, strands = band["nodes"], band["strands"]
    cp = cp_of.get(switch_number(nodes[node].get("label") or node))
    out: set[str] = set()
    seen: set[str] = set()
    todo: list[Leg] = [(node, leg)]
    while todo:
        n, p = todo.pop()
        d = nodes[n]
        at = strands_at(d)
        if d["kind"] in JUNCTION:
            number = switch_number(d.get("label") or n)
            if cp_of.get(number) != cp:
                continue
            if d["kind"] == "dx":       # a choice from every leg
                out.add(number)
                continue
            if p == "A" and "B" in at and "C" in at:
                out.add(number)
            ways = [at[x] for x in EXITS["switch"][p] if x in at]
        elif d["kind"].startswith("turn"):
            ways = list(at.values())
        else:
            continue
        for sid in ways:
            if sid not in seen:
                seen.add(sid)
                if strands[sid]["cm"] <= long_cm:
                    todo.append(far_leg(strands[sid], n))
    return sorted(out, key=number_order)
