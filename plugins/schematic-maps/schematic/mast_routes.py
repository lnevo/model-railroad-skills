"""The routes a train can take from a switch leg on a solved sheet: where they end and which points they meet facing.

route_ends() walks every route from a switch leg to the next mast or the end of track, legs_passed() gives the switch
legs such routes enter by, also past a helix, facing_on_route() lists the switches whose points a route meets facing
inside one interlocking, and approach_unsignalled() walks the main back from a mast to the signals before it.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping

from .core import JUNCTION, SchematicError, number_order, switch_number
from .plan_tracks import Band, Bands, Joined, Leg, LegKey, far_leg, strands_at

Posts = Mapping[int, set[Leg]]      # {band: {(node, leg)}} of the masts

# Where a train leaves a switch by, entering it at a leg: a plain switch's points (A) choose B or C, and B or C trail
# to A; a double crossover joins A to B and C, and D to C and B (through tracks A-B and D-C, and both diagonals).
EXITS = {"switch": {"A": "BC", "B": "A", "C": "A"}, "dx": {"A": "BC", "B": "AD", "C": "DA", "D": "CB"}}


def _far_end(bands: Bands, joined: Joined, b: int, n: str, x: str, through: Collection[str] = ("link",)) -> LegKey:
    """(band, node, port) a train reaches leaving node `n` of band `b` by its port `x`, on through any turnback and
    each track end that `joined` pairs and `through` has the kind of: a connector ("link"), a helix."""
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
        elif d["kind"] == "end" and d.get("sub") in through and (b, m) in joined:
            b, n = joined[(b, m)]
            x = next(iter(strands_at(bands[b][1]["nodes"][n])))
        else:
            return b, m, q


def route_ends(bands: Bands, start: LegKey, posts: Posts, joined: Joined) -> set[tuple[int, str]]:
    """{(band, buffer stop node)} a train entering a switch at `start` reaches before any other mast: every route is
    walked through switches, turnbacks and the connectors `joined` pairs, to a switch leg in `posts` that it enters by
    or the end of track."""
    return _walk(bands, start, posts, joined, ("link",))[1]


def legs_passed(bands: Bands, start: LegKey, posts: Posts, joined: Joined) -> set[LegKey]:
    """The switch legs a train entering a switch at `start` enters by before any other mast, `start` among them: the
    routes of route_ends, and on through the helix ends `joined` pairs."""
    return _walk(bands, start, posts, joined, ("link", "helix"))[0]


def _walk(bands: Bands, start: LegKey, posts: Posts, joined: Joined,
          through: Collection[str]) -> tuple[set[LegKey], set[tuple[int, str]]]:
    """(the switch legs entered, the buffer stops reached) on every route from `start` to a leg in `posts` or the end
    of track; `through` as _far_end has it."""
    todo, seen = [start], {start}
    bumpers: set[tuple[int, str]] = set()
    while todo:
        b, n, p = todo.pop()
        d = bands[b][1]["nodes"][n]
        if d["kind"] not in EXITS:
            raise SchematicError(f"a route on {bands[b][0]} starts at {d['kind']} node {n}, which is no switch")
        for x in EXITS[d["kind"]][p]:
            if x not in strands_at(d):
                continue
            here = _far_end(bands, joined, b, n, x, through)
            fb, m, q = here
            end = bands[fb][1]["nodes"][m]
            if end["kind"] not in EXITS:
                if end.get("sub") == "bumper":
                    bumpers.add((fb, m))
            elif here not in seen and (m, q) not in posts.get(fb, ()):
                seen.add(here)
                todo.append(here)
    return seen, bumpers


def approach_unsignalled(bands: Bands, start: LegKey, posts: Posts, ahead: Posts, joined: Joined) -> bool:
    """True when a train can come along the main to the mast at switch leg `start` with no signal before it: from off
    the drawing, or round again from that mast. The main is walked back from the mast, through switches, turnbacks,
    connectors and the helix ends `joined` pairs, to the mast before it: a switch leg in `posts`, or an intermediate
    that heads for a leg in `ahead`. A way on which the main starts, at a buffer stop or at a switch with no other main
    track, is one that leaves a yard or station, and needs none. A band that `posts` lacks is not judged."""
    todo, seen = [start], {start}
    while todo:
        b, n, x = todo.pop()
        if (n, x) in ahead.get(b, ()):
            continue
        b, n, p = _far_end(bands, joined, b, n, x, ("link", "helix"))
        if b not in posts:
            continue
        d, strands = bands[b][1]["nodes"][n], bands[b][1]["strands"]
        if d["kind"] not in EXITS:
            if d.get("sub") != "bumper":
                return True
            continue
        for y in EXITS[d["kind"]][p]:
            here = (b, n, y)
            if y not in strands_at(d) or not strands[strands_at(d)[y]]["main"]:
                continue
            if here == start:
                return True
            if here not in seen and (n, y) not in posts[b]:
                seen.add(here)
                todo.append(here)
    return False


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
