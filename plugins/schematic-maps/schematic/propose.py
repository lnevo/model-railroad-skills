"""A proposed main line and proposed interlockings for one plan graph, in the form the other layers take them, so the
owner can save them in the plan overrides, correct them and run this again.

`main_route` is the overrides' own, where they give one. Else it is the track the plan marks as main, in running order,
or, between two ends the owner names, the shortest way a train can take (way). Any way through a switch's diverging leg
counts as a train longer than it is, because a main line runs straight through its switches where it can: a siding is
often a little shorter than the main beside it.

`interlockings` {switch number: name} is the overrides' own, where they give one. Else the switches on the main that
lie within a train's length of each other along a way a train can take are one interlocking, with any switch between
them (members), and every other switch on the main is one of its own. mast_rule.interlockings draws the line between
two groups, so a track that holds a train parts them here as it does where the masts are placed. A switch off the main
is in none, unless it lies between two on it.
"""
from __future__ import annotations

import heapq
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from . import edits, sheet
from .core import JUNCTION, TAU, SchematicError, number_order, switch_number
from .mast_routes import EXITS
from .mast_rule import Rules, Stretch, interlockings
from .plan_tracks import End, Leg

Graph = dict[str, Any]                  # a plan graph (plan_reader)
Edge = dict[str, Any]                   # one of its tracks
Step = tuple[Leg, Edge, Leg]            # a track as a train runs it: the leg it leaves by and the leg it comes to
STRAIGHT = {"switch": ({"A", "B"},), "dx": ({"A", "B"}, {"C", "D"})}


class Proposal(NamedTuple):
    """`main_route` and `interlockings` as the plan overrides hold them, and `log`, where each came from."""
    main_route: list[list[str]]
    interlockings: dict[str, str]
    log: list[str]


class Plan:
    """A prepared plan graph (sheet.prepare) by its switch legs."""

    def __init__(self, g: Graph) -> None:
        self.g, self.nodes = g, g["nodes"]
        self.at: dict[Leg, Edge] = {}
        for e in g["edges"]:
            self.at[(e["u"], e["up"])] = self.at[(e["v"], e["vp"])] = e

    def number(self, n: str) -> str:
        return switch_number(self.nodes[n].get("label") or n)

    def switch(self, n: str) -> bool:
        return self.nodes[n]["kind"] in JUNCTION

    def helix(self, e: Edge) -> bool:
        return any(self.nodes[n].get("sub") == "helix" for n in (e["u"], e["v"]))

    def legs(self, n: str) -> list[Leg]:
        return [(n, p) for p in "ABCDE" if (n, p) in self.at]

    def onward(self, leg: Leg) -> list[Leg]:
        """The legs a train that comes to `leg` can leave by, the straight way through the switch first."""
        n, p = leg
        out = EXITS[self.nodes[n]["kind"]][p] if self.switch(n) else ""
        return sorted(((n, x) for x in out if (n, x) in self.at), key=lambda x: self.diverges(leg, x))

    def diverges(self, into: Leg, out: Leg) -> bool:
        return {into[1], out[1]} not in STRAIGHT[self.nodes[into[0]]["kind"]]

    def step(self, leg: Leg) -> Step:
        e = self.at[leg]
        return leg, e, edits.far(e, *leg)

    def ref(self, n: str) -> str | None:
        """What a route calls node `n`: the first of its label, "label@track", "label@neighbour" and its part id that
        finds it and no other; None when nothing does (a track end with no name)."""
        d, mine = self.nodes[n], [self.at[leg] for leg in self.legs(n)]
        names = [name for e in mine for name in e["names"] if name]
        label = d.get("label") or ""
        if self.switch(n):
            others = [self.nodes[m].get("label") or "" for e in mine for m in (e["u"], e["v"]) if m != n]
            tries = [label, *(f"{label}@{x}" for x in names + others if x), n]
        else:
            tries = [*names, label]
        for ref in filter(None, tries):
            try:
                if edits.node_ref(self.g, ref) == n:
                    return ref
            except SchematicError:
                continue
        return None

    def called(self, n: str) -> str:
        """What a message calls node `n`. A helix track can have an end of its name on each level."""
        names = [name for leg in self.legs(n) for name in self.at[leg]["names"] if name]
        return self.ref(n) or (n if self.switch(n) else names[0] if names else "a track end with no name")

    def text(self, e: Edge) -> str:
        """How a message names a track: by its ends' switch legs."""
        return " to ".join(self.called(n) + (p if self.switch(n) else "")
                           for n, p in ((e["u"], e["up"]), (e["v"], e["vp"])))


def way(plan: Plan, a: str, b: str, train_cm: float) -> list[Step]:
    """The shortest way a train can take from node `a` to node `b`, a diverging leg counted as `train_cm` more."""
    heap: list[tuple[float, int, Leg]] = []
    best: dict[Leg, float] = {}
    came: dict[Leg, Leg | None] = {}        # a leg a train leaves by: the one it left the switch before by

    def reach(leg: Leg, cost: float, before: Leg | None) -> None:
        if cost < best.get(leg, float("inf")):
            best[leg], came[leg] = cost, before
            heapq.heappush(heap, (cost + plan.at[leg]["cm"], len(came), leg))

    for leg in plan.legs(a):
        reach(leg, 0.0, None)
    while heap:
        cost, _, leg = heapq.heappop(heap)
        if cost > best[leg] + plan.at[leg]["cm"]:
            continue
        here = plan.step(leg)[2]
        if here[0] == b:
            steps = []
            at: Leg | None = leg
            while at is not None:
                steps.append(plan.step(at))
                at = came[at]
            return steps[::-1]
        for out in plan.onward(here):
            reach(out, cost + train_cm * plan.diverges(here, out), leg)
    raise SchematicError(f"no train can run from {plan.called(a)} to {plan.called(b)} without turning back")


def marked(plan: Plan, ids: set[str]) -> list[list[Step]]:
    """The tracks in `ids` as lines a train can run, each from where no other of them leads in. A line begins at its
    west end: the way the lines before it ran, else the left of the plan."""
    left = set(ids)
    east: dict[str, int] = {}               # a switch on a line: the side (TAU) of the legs that lead east
    lines = []

    def open_to(leg: Leg) -> list[Leg]:
        return [x for x in plan.onward(leg) if plan.at[x]["id"] in left]

    def order(leg: Leg) -> tuple[bool, bool, float]:
        n, p = leg
        return bool(open_to(leg)), n in east and east[n] != TAU[p], plan.nodes[n].get("xy", (0.0, 0.0))[0]

    while left:
        line: list[Step] = []
        ways = [min((leg for leg, e in plan.at.items() if e["id"] in left), key=order)]
        while ways:
            leg, e, to = plan.step(ways[0])
            left.discard(e["id"])
            line.append((leg, e, to))
            for (n, p), sign in ((leg, 1), (to, -1)):
                if plan.switch(n):
                    east.setdefault(n, sign * TAU[p])
            ways = open_to(to)
        lines.append(line)
    return lines


def hops(plan: Plan, steps: Iterable[Step]) -> list[list[str]]:
    """`steps` as main_route's pairs: "direct" where every track between the two is on the route, so that a shorter way
    round is not taken. A step to a track end no route can name is left out: a helix track is main without it, and
    propose says so of any other."""
    steps = list(steps)
    on = {e["id"] for _leg, e, _to in steps}
    out = []
    for (a, _p), e, (b, _q) in steps:
        pair = [plan.ref(a), plan.ref(b)]
        beside = {x["id"] for x in plan.g["edges"] if {x["u"], x["v"]} == {a, b}}
        hop = [x for x in pair if x] + ["direct"] * (beside <= on)
        if None not in pair and hop not in out:
            out.append(hop)
    return out


def members(plan: Plan, train_cm: float) -> set[str]:
    """The numbers of the switches on the main, and of each switch between two of them that a train can run through and
    that lie no farther apart than `train_cm`."""
    main = {plan.number(n) for e in plan.g["edges"] if e["main"] for n in (e["u"], e["v"]) if plan.switch(n)}
    out = set(main)

    def walk(leg: Leg, cm: float, between: frozenset[str]) -> None:
        _leg, e, to = plan.step(leg)
        cm += e["cm"]
        if cm > train_cm or not plan.switch(to[0]):
            return
        if plan.number(to[0]) in main:
            out.update(plan.number(n) for n in between)
        elif to[0] not in between:
            for onward in plan.onward(to):
                walk(onward, cm, between | {to[0]})

    for n in plan.nodes:
        if plan.switch(n) and plan.number(n) in main:
            for leg in plan.legs(n):
                walk(leg, 0.0, frozenset())
    return out


def groups(plan: Plan, train_cm: float) -> dict[str, str]:
    """{switch number: its proposed interlocking}, each named by the lowest of its switches."""
    def end(n: str) -> End:
        return ("sw", plan.number(n)) if plan.switch(n) else ("end", None)

    found = [Stretch(ends=(end(e["u"]), end(e["v"])), cm=e["cm"]) for e in plan.g["edges"]]
    one = dict.fromkeys(members(plan, train_cm), "")        # as one interlocking, which mast_rule splits
    return {s: f"Interlocking {first}" for s, (_cp, first) in
            sorted(interlockings(found, Rules(one, train_cm)).items(), key=lambda kv: number_order(kv[0]))}


def given_interlockings(plan: Plan, given: Any) -> dict[str, str]:
    """The overrides' `interlockings`, checked."""
    if not isinstance(given, dict) or not all(isinstance(v, str) and v.strip() for v in given.values()):
        raise SchematicError("interlockings is an object of switch number to the name of its interlocking, not "
                             f"{given!r}")
    unknown = sorted(set(given) - {plan.number(n) for n in plan.nodes if plan.switch(n)}, key=number_order)
    if unknown:
        raise SchematicError(f"interlockings names switch {', '.join(unknown)}, which the plan does not have")
    return given


def propose(graph: Graph | str | Path, opts: Mapping[str, Any], train_cm: float,
            ends: Sequence[str] = ()) -> Proposal:
    """The Proposal for `graph`, a plan graph or its file, with its layer 1 options `opts` (sheet.options). `train_cm`
    is the longest train; `ends` the main line's two ends, west first, each a switch or a track end as main_route names
    them."""
    if not train_cm > 0:
        raise SchematicError(f"the longest train must be above 0 cm, not {train_cm:g}")
    opts = dict(opts)
    route = opts.pop("main_route", None)
    log: list[str] = []
    lines: list[list[Step]] = []
    if route and ends:
        raise SchematicError("the overrides have a main_route and two ends are given too; use one")
    if route:
        log.append(f"main line: the overrides' main_route, {len(route)} hops")
    else:
        plan = Plan(sheet.prepare(graph, dict(opts), []))
        if ends:
            a, b = (edits.node_ref(plan.g, ref) for ref in ends)
            if a == b:
                raise SchematicError(f"the main line's two ends are one place, {ends[0]}")
            lines = [way(plan, a, b, train_cm)]
            log.append("main line: the shortest way between the two ends")
        else:
            ids = {e["id"] for e in plan.g["edges"] if e["main"]}
            if all(plan.helix(e) for e in plan.g["edges"] if e["id"] in ids):
                raise SchematicError("the plan marks no track as main; name the main line's two ends, west first")
            lines = marked(plan, ids)
            log.append(f"main line: the {len(ids)} tracks the plan marks as main")
        for line in lines:
            stops = [line[0][0][0], *(to[0] for _leg, _e, to in line)]
            log.append("  " + " - ".join(plan.called(n) for n in stops))
        route = hops(plan, [s for line in lines for s in line])
    plan = Plan(sheet.prepare(graph, dict(opts, main_route=route), []))
    if lines:                                   # what the route marks is what was proposed
        want = {e["id"] for line in lines for _leg, e, _to in line}
        for e in plan.g["edges"]:
            if e["id"] in want and not e["main"]:
                log.append(f"  not in main_route, which cannot name it alone: {plan.text(e)}; name its track end "
                           "with an `end` edit, or mark it main with a `name` edit")
            elif e["main"] and e["id"] not in want and not plan.helix(e):
                log.append(f"  main as well, by the overrides: {plan.text(e)}")
    if "interlockings" in opts:
        cp_of = given_interlockings(plan, opts["interlockings"])
        log.append("interlockings: the overrides'")
        if rest := sorted(groups(plan, train_cm).keys() - cp_of.keys(), key=number_order):
            log.append(f"  proposed but in none of them: switch {', '.join(rest)}")
    else:
        cp_of = groups(plan, train_cm)
        log.append(f"interlockings: switches on the main within {train_cm:g} cm of each other")
    for name in dict.fromkeys(cp_of.values()):
        log.append(f"  {name}: switch {', '.join(s for s, cp in cp_of.items() if cp == name)}")
    return Proposal(route, cp_of, log)
