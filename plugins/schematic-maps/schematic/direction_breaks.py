"""Which way every switch of a plan faces, main route or not, from the plan and the owner's list of breaks.

A train that runs east along a track between two switches runs east past both, except on a track that turns it back:
a break. solve() takes each group of connected switches, gives its switches one sense that agrees along every track but
the breaks, and sets which sense is east: the main route's where it reaches the group (direction.east), else the track
end named by `left_end` is west. The answer does not depend on where the drawing turns a track back. A switch's sense
is +1 or -1, and TAU[leg] times it is +1 for a train that leaves by that leg eastward.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from . import direction, edits, orient
from .core import JUNCTION, TAU, SchematicError
from .layout import west_end_node
from .plan_tracks import Band, end_order

Graph = dict[str, Any]                          # one input's prepared plan graph (sheet.prepare)
Rail = dict[str, int]                           # {switch node: +1 or -1}
Break = tuple[str, str]                         # the switch legs at a track's ends, in either order: ("4B", "9A")


def switch_tracks(g: Graph) -> list[dict[str, Any]]:
    """The plan edges of `g` between two switches (a balloon loop on a through route split as the drawing splits it)."""
    g, _notes = orient.split_through_loops(g)
    return [e for e in g["edges"] if all(g["nodes"][n]["kind"] in JUNCTION for n in (e["u"], e["v"]))]


def edge_legs(nodes: Mapping[str, Any], e: Mapping[str, Any]) -> Break:
    """The switch legs at the ends of plan edge `e`, by label and leg, lower first: ("4B", "9A")."""
    return _in_order(f"{(nodes[n].get('label') or n).rstrip('*')}{leg}" for n, leg in ((e["u"], e["up"]),
                                                                                       (e["v"], e["vp"])))


def _in_order(legs) -> Break:
    low, high = sorted(legs, key=end_order)
    return low, high


def _shown(runs) -> str:
    return ", ".join("-".join(r) for r in runs)


def break_edges(g: Graph, breaks: Sequence[Break], where: str) -> set[str]:
    """The plan edge ids of `breaks` (from the list `where`). It stops on one that names no track between two
    switches, or more than one."""
    edges: defaultdict[Break, list[str]] = defaultdict(list)
    for e in switch_tracks(g):
        edges[edge_legs(g["nodes"], e)].append(e["id"])
    wanted = [_in_order(b) for b in breaks]
    if missing := [b for b in wanted if b not in edges]:
        raise SchematicError(f"{where}: {_shown(missing)} names no track between two switches of the plan "
                             f"(tracks there: {_shown(sorted(edges))})")
    if twice := [b for b in wanted if len(edges[b]) > 1]:
        raise SchematicError(f"{where}: {_shown(twice)} is two tracks of the plan; a break names one")
    return {edges[b][0] for b in wanted}


def solve(g: Graph, opts: Mapping[str, Any], breaks: Sequence[Break], where: str,
          guessed: bool = False) -> Rail:
    """The sense of every switch of `g`, with the input's options `opts` (`main_route`, `left_end`) and the owner's
    `breaks`, from the list `where`. It stops when a loop has no direction with these breaks, when they disagree with
    the main route, and on switches that neither the main route nor `left_end` reaches. `guessed`: nobody gave that main
    route, and it may run on through a break: `left_end` goes before it, and without one it must not."""
    tracks = switch_tracks(g)
    sense = orient.colour(g, tracks, break_edges(g, breaks, where))
    if sense is None:
        raise SchematicError(f"{where}: a loop of the plan has no direction with the breaks "
                             f"{_shown(breaks) or 'none'} (it turns back an odd number of times where it should not, "
                             "or the reverse); add or remove a break on it")
    east, west = _main_east(g, opts), _west_leg(g, opts)
    out: Rail = {}
    for group in _groups(g, tracks):
        sign = _sign(group, sense, east, west, where, guessed)
        out.update({n: sign * sense[n] for n in group})
    return out


def band_rail(title: str, band: Band, rail: Rail) -> Rail:
    """The senses of `rail` (solve) for the switches drawn on `band`. It stops on a switch `rail` does not have."""
    drawn = [n for n, d in band["nodes"].items() if d["kind"] in JUNCTION]
    if lost := sorted(n for n in drawn if n not in rail):
        raise SchematicError(f"{title}: switches {lost} are drawn but not in the plan the directions come from")
    return {n: rail[n] for n in drawn}


def _groups(g: Graph, tracks: Sequence[Mapping[str, Any]]) -> list[list[str]]:
    """The switches of `g`, grouped by the `tracks` that connect them."""
    beside: defaultdict[str, set[str]] = defaultdict(set)
    for e in tracks:
        beside[e["u"]].add(e["v"])
        beside[e["v"]].add(e["u"])
    seen: set[str] = set()
    out = []
    for start, d in g["nodes"].items():
        if d["kind"] not in JUNCTION or start in seen:
            continue
        group, todo = [], [start]
        seen.add(start)
        while todo:
            n = todo.pop()
            group.append(n)
            todo += beside[n] - seen
            seen |= beside[n]
        out.append(group)
    return out


def _main_east(g: Graph, opts: Mapping[str, Any]) -> Rail:
    """The senses the main route gives (direction.east) the switches it names; {} with no main route. East
    is carried to the others by the nearest way, which may cross a break."""
    if not opts.get("main_route"):
        return {}
    rail, _conflicts = direction.east(g, opts["main_route"], lambda ref: edits.by_label(g, ref))
    named = set()
    for ref in (r for hop in opts["main_route"] for r in hop[:2]):
        try:
            named.add(edits.by_label(g, ref))
        except SchematicError:              # a track or helix, not a switch
            continue
    return {n: way for n, way in rail.items() if n in named}


def _west_leg(g: Graph, opts: Mapping[str, Any]) -> tuple[str, str] | None:
    """The (switch, leg) that the track from the west end `left_end` names meets, or None with no such end."""
    west = west_end_node(g, opts)
    for e in g["edges"] if west is not None else ():
        if west in (e["u"], e["v"]):
            return (e["v"], e["vp"]) if e["u"] == west else (e["u"], e["up"])
    return None


def _sign(group: Sequence[str], sense: Rail, east: Rail, west: tuple[str, str] | None, where: str,
          guessed: bool) -> int:
    """+1 when the group's `sense` has east the railroad's way, -1 when it is the other way round."""
    votes = {n: sense[n] == east[n] for n in group if n in east}
    if guessed and west is not None and west[0] in group:
        votes = {}
    if len(set(votes.values())) > 1:
        if guessed:
            raise SchematicError(f"{where}: the main line found in the plan turns back at a break, so it does not say which "
                                 "way is east: give left_end, a named track end on the west, or main_route")
        most = sum(votes.values()) * 2 > len(votes)
        odd = sorted(n for n, v in votes.items() if v != most)
        raise SchematicError(f"{where}: the breaks and the main route disagree on the direction at {odd[:8]}: move a "
                             "break so every switch the main route reaches faces its way")
    if votes:
        return 1 if all(votes.values()) else -1
    if west is not None and west[0] in group:
        return 1 if sense[west[0]] * TAU[west[1]] == -1 else -1
    raise SchematicError(f"{where}: switches {sorted(group)[:5]} have no direction: no main route reaches them and "
                         "left_end is not among them")
