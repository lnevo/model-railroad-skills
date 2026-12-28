"""The `mirror` preference (layer 3): everything beyond a named switch leg drawn mirrored, west for east.

    "mirror": {"20": "C"}                           # all that lies beyond leg C of switch 20
    "mirror": {"20": {"leg": "C", "to": "31"}}      # only as far as switch 31

The part is what is joined to that leg (A points, B straight, C diverging) without passing the switch itself. Every
switch, track end and turnback in it is drawn facing the other way, its rows unturned (what was above stays above), so
the part is the mirror image of the one the rules placed. The track on the leg then leaves the switch as before and
comes back to the part: it is drawn as a turnback, or, where it was one, straight on. The named switch stays.

With "to" the part ends at a second switch, which faces as before with everything beyond it: each track from the part
into that switch turns round too. What lies beyond it and is joined to the band by the part alone moves as one to rows
of its own; else it stays where it is. A part that joins back to the rest of the band can only be mirrored this way,
with a switch it joins at as "to".

The part moves as one to the rows, and the columns, that leave the fewest faults, the nearest rows on a tie
(layout.mirror_one); the rest of the band keeps its rows relative to each other. It is applied to the finished
drawing before `switch_side` and `row_offset`, which then read their switches on the mirrored drawing, so the fault
report, numbers, station bars and labels all see the result. As with other hints, a part that causes a fault (the track
round to it now crossing another) is reported, not refused.

Several keys are applied one after the other, in label order, each on the drawing the ones before it left. A part
inside another is mirrored twice, so it faces as the rules drew it.
"""
import heapq
import itertools

from .columns import hint_applies
from .core import JUNCTION, TAU, SchematicError, crossover_halves, three_way_parts
from .offsets import node_name, switches_named
from .orient import build, columns

LEGS = "ABC"
MOST_TRIED = 200        # arrangements of rows a mirrored part is tried on, at most; on a band of 25 switches or more
SHARE = 25              # half as many, of 50 a third, and so on: each takes longer to place there


class MirrorError(SchematicError):
    """A `mirror` that cannot be drawn: the message names the switch (and its value) at fault."""


def read(opts):
    """The `mirror` preference as {switch label: (leg, label of the switch it ends at or None)}, empty when absent, its
    shape checked."""
    got = opts.get("mirror")
    if got is None:
        return {}
    if not isinstance(got, dict):
        raise MirrorError(f"mirror must be an object of switch label to leg, as {{\"20\": \"C\"}}, not {got!r}")
    out = {}
    for label, leg in got.items():
        if not isinstance(label, str) or not label.strip():
            raise MirrorError(f"mirror: a switch label must be a non-empty string, not {label!r}")
        to = None
        if isinstance(leg, dict):
            if set(leg) != {"leg", "to"}:
                raise MirrorError(f"mirror for switch {label}: an object value holds \"leg\" and \"to\", both, as "
                                  f"{{\"leg\": \"C\", \"to\": \"31\"}}, not {sorted(map(str, leg))}")
            leg, to = leg["leg"], leg["to"]
            if not isinstance(to, str) or not to.strip():
                raise MirrorError(f"mirror for switch {label}: \"to\" must be a switch label, a non-empty string, not {to!r}")
        if not isinstance(leg, str) or leg not in tuple(LEGS):
            raise MirrorError(f"mirror for switch {label}: the leg must be \"A\" (points), \"B\" (straight) or \"C\" "
                              f"(diverging), not {leg!r}")
        out[label] = (leg, to)
    return out


def check_labels(nodes, opts, where):
    """Stop when a `mirror` key or its "to" names no switch of `nodes`, or two keys name one switch. `where` is the
    input's name, for the message."""
    seen = {}
    for label, (_, to) in read(opts).items():
        hits = switches_named(nodes, label)
        if not hits:
            raise MirrorError(f"{where}: mirror names switch {label}, which this input does not have (a switch number, "
                              "as drawn; a double crossover cannot be named)")
        if to is not None and not switches_named(nodes, to):
            raise MirrorError(f"{where}: mirror for switch {label} names switch {to} in \"to\", which this input does not "
                              "have (a switch number, as drawn; a double crossover cannot be named)")
        for n in hits:
            if seen.setdefault(n, label) != label:
                raise MirrorError(f"{where}: mirror names switch {label} and switch {seen[n]}, which are the same "
                                  "switch: keep one")


def on_band(nodes, opts):
    """The `mirror` keys that name a switch of `nodes`, in label order."""
    return [label for label in sorted(read(opts)) if switches_named(nodes, label)]


def resolve(g, opts):
    """[(label, nodes of the part, its border)] of the `mirror` keys that name a switch of the band's graph `g`, by
    label order. The border is [(edge, node that stays, node of the part)], the track on the named leg first.
    MirrorError when a key does not say one part that can be mirrored."""
    nodes, out, first = g["nodes"], [], {}
    for label, (leg, to) in sorted(read(opts).items()):
        hits = switches_named(nodes, label)
        if not hits:
            continue
        ends = switches_named(nodes, to) if to is not None else []
        for what, ref, found in (("", label, hits), ("its \"to\", ", to, ends)):
            if len(found) > 1:
                raise MirrorError(f"mirror for switch {label}: {what}{len(found)} switches of this band have the number "
                                  f"{ref} (the halves of a crossover share one); it cannot say which is meant")
        if to is not None and not ends:
            raise MirrorError(f"mirror for switch {label}: switch {to}, its \"to\", is not on the same band")
        n, stop = hits[0], ends[0] if ends else None
        if n == stop:
            raise MirrorError(f"mirror for switch {label}: \"to\" names the same switch; it must be another one")
        part, border = beyond(g, n, label, leg, stop, to)
        e = border[0][0]
        if e["id"] in first:
            raise MirrorError(f"mirror names both ends of one track, switch {first[e['id']]} and switch {label}, which "
                              "would mirror everything on each side of it: keep one")
        first[e["id"]] = label
        out.append((label, part, border))
    return out


def reached(g, n, leg, stop):
    """(the edge on leg `leg` of switch `n`, the nodes joined to it without passing `n` or `stop`, whether they join
    back to `n`)."""
    at = {}
    for e in g["edges"]:
        for k in {e["u"], e["v"]}:
            at.setdefault(k, []).append(e)
    first = next(e for e in at[n] if (n, leg) in ((e["u"], e["up"]), (e["v"], e["vp"])))
    if first["u"] == first["v"]:
        return first, set(), True
    start = first["v"] if first["u"] == n else first["u"]
    part = {start} - {stop}
    todo, back = list(part), False
    while todo:
        k = todo.pop()
        for e in at[k]:
            o = e["v"] if e["u"] == k else e["u"]
            if o == n:
                back = back or e is not first
            elif o != stop and o not in part:
                part.add(o)
                todo.append(o)
    return first, part, back


def beyond(g, n, label, leg, stop, to):
    """(nodes, border) of the part beyond leg `leg` of switch `n`, ending at switch `stop` when it is not None."""
    nodes = g["nodes"]
    first, part, back = reached(g, n, leg, stop)
    inside = {k for k in part if nodes[k]["kind"] in JUNCTION}
    who = f"mirror for switch {label}: "
    if back:
        ways = [(len(got), node_name(nodes, t)) for t in sorted(inside) if nodes[t]["kind"] == "switch"
                and len(switches_named(nodes, node_name(nodes, t))) == 1
                for _, got, still in (reached(g, n, leg, t),)
                if not still and any(nodes[k]["kind"] in JUNCTION for k in got)]
        far = max(ways, key=lambda w: w[0])[1] if ways else None
        raise MirrorError(who + f"what lies beyond its leg {leg} joins back to it"
                          + (f" without passing switch {to}" if stop is not None else "")
                          + (f"; ending the part at a switch on the way may let it be mirrored, as {{\"{label}\": {{\"leg\": \"{leg}\", \"to\": "
                             f"\"{far}\"}}}}" if far else ", so there is no part of its own to mirror"))
    border = [(e, *((e["u"], e["v"]) if e["v"] in part else (e["v"], e["u"])))
              for e in g["edges"] if (e["u"] in part) != (e["v"] in part)]
    if stop is not None and part and not any(k == stop for _, k, _ in border):
        raise MirrorError(who + f"switch {to}, its \"to\", is not joined to its leg {leg}")
    if not inside:
        raise MirrorError(who + (f"no switch lies between its leg {leg} and switch {to}, so there is nothing to mirror"
                                 if stop is not None else
                                 f"its leg {leg} ends on this band (at a track end or a connector) with no switch beyond it to mirror"))
    return part, sorted(border, key=lambda b: (b[0] is not first, b[0]["id"]))


def check_border(band, label, border, opts, kept):
    """Stop where a track that the mirroring would turn into a turnback, or out of one, must stay as it is. `kept`: the
    edges the `turnbacks` preference names."""
    nodes, strands = band["nodes"], band["strands"]
    who = f"mirror for switch {label}: "
    links = {sid for _, _, sid in crossover_halves(nodes, strands).values()}
    threes = [set(pair) for pair in three_way_parts(nodes).values()]
    for e, p, q in border:
        between = f"the track between switch {node_name(nodes, p)} and {node_name(nodes, q)}"
        if e["id"] in links:
            raise MirrorError(who + f"{between} is a crossover's diagonal, which cannot turn back")
        if {p, q} in threes:
            raise MirrorError(who + f"{between} is inside one three-way switch, which cannot turn back")
        if e["id"] not in strands:
            if e["id"] in kept:
                raise MirrorError(who + f"{between} is named in turnbacks, but the mirrored part is reached straight on: "
                                  "drop one of the two")
            continue
        for hint in opts.get("shorten") or ():
            if hint_applies("shorten", hint, e["id"], strands[e["id"]], nodes):
                raise MirrorError(who + f"{between} is named in shorten, but it is drawn as a turnback to reach the "
                                  "mirrored part, which cannot be short: drop one of the two")


def next_to(band, t):
    """The nodes that the tracks at node `t` lead to."""
    d = band["nodes"][t]
    return {n for sid in (*d["ins"].values(), *d["outs"].values())
            for n in (band["strands"][sid]["src"][0], band["strands"][sid]["dst"][0])} - {t}


def tail_of(g, part, border):
    """The nodes that only the part joins to the named switch: what lies beyond the "to" switch, itself included, when
    no other track leads there."""
    at = {}
    for e in g["edges"]:
        for a, b in ((e["u"], e["v"]), (e["v"], e["u"])):
            at.setdefault(a, []).append(b)
    near, todo = {border[0][1]}, [border[0][1]]
    while todo:
        for o in at[todo.pop()]:
            if o not in near and o not in part:
                near.add(o)
                todo.append(o)
    return set(g["nodes"]) - near - part


def flipped(band, g, label, part, border):
    """(graph, nodes, strands, away): the part's switches facing the other way and what follows from that. `away`: the
    ids of the nodes and strands that are in the part or on its border, turnbacks included. The hand turns with the
    facing, so each switch keeps its upper and its lower leg."""
    g = dict(g, nodes={n: dict(d, hand=-d["hand"]) if n in part and "hand" in d else d for n, d in g["nodes"].items()})
    sig = {n: band["nodes"][n]["sig"] * (-1 if n in part else 1) for n, d in g["nodes"].items() if d["kind"] in JUNCTION}
    nodes, strands = build(g, sig, None)
    if columns(nodes, strands) is None:
        raise MirrorError(f"mirror for switch {label}: with the part mirrored, a track would have to run round in a ring "
                          "from left to right, so the band cannot be drawn")
    edges = {e["id"] for e, _, _ in border} | {e["id"] for e in g["edges"] if e["u"] in part}
    away = part | {sid for sid, s in strands.items() if s["edge"] in edges}
    away |= {t for t, d in nodes.items()
             if d["kind"].startswith("turn") and {*d["ins"].values(), *d["outs"].values()} <= away}
    return g, nodes, strands, away


def sign(v):
    return (v > 0) - (v < 0)


def end_of(R, strands, e, n, o):
    """(row of switch `n`, row of the run of edge `e` next to it, -1, 0 or 1 as that run is above, level with or below
    the switch) as drawn; `o` is the node at the edge's other end. A double crossover is level with its tracks."""
    sid = e["id"] if e["id"] in strands else e["id"] + (".0" if e["u"] == n else ".1")
    row = R["nrow"].get(n)
    if sid in R["diag"]:
        side = sign(R["nrow"][o] - row)
        return row, row + side, side
    run = R["srow"][sid]
    return (run, run, 0) if row is None else (row, run, sign(run - row))


def border_rows(R, strands, border, shift, tail, slip):
    """For each border track, the ways to give it rows with the part `shift` rows down and the `tail` `slip` rows down:
    [({strand: row}, cost)]. A track level at a switch stays level there and a sloped one keeps its side, so every switch
    keeps its look; the cost is how far the track goes up or down."""
    out = []
    for e, p, q in border:
        (np, rp, sp), (nq, rq, sq) = end_of(R, strands, e, p, q), end_of(R, strands, e, q, p)
        if p in tail:
            np, rp = np + slip, rp + slip
        nq, rq, ways = nq + shift, rq + shift, []
        if e["id"] in strands:              # it was one run and is now a turnback: a run at each end, on two rows
            near, far = (".0", ".1") if e["u"] == p else (".1", ".0")
            for a, b in itertools.product(sorted({rp, np + sp}), sorted({rq, nq + sq})):
                if a != b:
                    ways.append(({e["id"] + near: a, e["id"] + far: b}, abs(a - np) + abs(b - nq) + abs(a - b)))
        else:                               # it was a turnback and is now one run
            for r in sorted({rp, rq}):
                if sign(r - np) == sp and sign(r - nq) == sq:
                    ways.append(({e["id"]: r}, abs(r - np) + abs(r - nq)))
        out.append(ways)
    return out


def rows_to_try(band, strands, part, border, tail):
    """The rows of the band with the part on each place it can take, from clear above the rest to clear below it, and
    with the tail (tail_of) on each of its own; the nearest first (the border tracks going up or down least, then the
    smallest moves), MOST_TRIED at most (SHARE), as (them, how many there are in all). `strands`: the mirrored ones."""
    R, old = band["R"], band["strands"]
    ends = {e["id"] + k for e, _, _ in border for k in ("", ".0", ".1")}
    inside, beyond_ = ({k for k, s in old.items() if k not in ends and {s["src"][0], s["dst"][0]} & of}
                       for of in (part, tail))
    span = lambda ids, ns: [r for of, keys in ((R["srow"], ids), (R["nrow"], ns)) for k, r in of.items() if k in keys]
    mine, far = span(inside, part), span(beyond_, tail)
    rest = span(set(old) - inside - beyond_ - ends, set(band["nodes"]) - part - tail) or [0]
    moves = lambda rows: range(min(rest) - max(rows) - 2, max(rest) - min(rows) + 3)
    slips = range(min(moves(far).start, 1 - len(set(mine)) - 3), max(moves(far).stop, len(set(mine)) + 3)) if tail else (0,)
    out = []
    for shift, slip in itertools.product(moves(mine), slips):
        for pick in itertools.product(*border_rows(R, old, border, shift, tail, slip)):
            out.append((sum(cost for _, cost in pick), abs(shift) + abs(slip), shift, slip, len(out),
                        [ways for ways, _ in pick]))
    most = MOST_TRIED // (1 + sum(d["kind"] in JUNCTION for d in band["nodes"].values()) // SHARE)
    tried = []
    for _, _, shift, slip, _, ways in sorted(out, key=lambda t: t[:5])[:most]:
        srow = {k: r + (shift if k in inside else slip if k in beyond_ else 0) for k, r in R["srow"].items() if k in strands}
        nrow = {k: r + (shift if k in part else slip if k in tail else 0) for k, r in R["nrow"].items()}
        for w in ways:
            srow.update(w)
        low = min(srow.values())
        tried.append(dict(R, srow={k: r - low for k, r in srow.items()}, nrow={k: r - low for k, r in nrow.items()},
                          diag={k for k in R["diag"] if k in strands}))
    return tried, len(out)


def left_to_right(nodes, strands, x, part, border):
    """{node: its place in an order that every track runs along}: as near as can be to the columns `x` of the drawing
    before, the part's reflected about its border, and each track end and turnback next to its switch."""
    e, p, q = border[0]
    out = nodes[p]["sig"] * TAU[e["up"] if e["u"] == p else e["vp"]]        # which way the border track leaves p
    guess = {n: v for n, v in x.items() if n not in part}
    guess.update({n: x[p] + x[q] - x[n] + (0 if e["id"] not in strands else 2 * out) for n in part})
    for n, d in nodes.items():              # an end stays by its switch, so a stub may slide clear of a slope beside it
        if n not in guess or d["kind"] not in JUNCTION:
            ends = [guess[k] for sid in (*d["ins"].values(), *d["outs"].values())
                    for k in (strands[sid]["src"][0], strands[sid]["dst"][0]) if nodes[k]["kind"] in JUNCTION]
            guess[n] = max(ends) + 0.5 if d["ins"] else min(ends) - 0.5
    wait = {n: len(d["ins"]) for n, d in nodes.items()}
    ready = [(guess[n], n) for n, k in wait.items() if not k]
    heapq.heapify(ready)
    order = {}
    while ready:
        _, n = heapq.heappop(ready)
        order[n] = len(order)
        for sid in nodes[n]["outs"].values():
            m = strands[sid]["dst"][0]
            wait[m] -= 1
            if not wait[m]:
                heapq.heappush(ready, (guess[m], m))
    return order


def reflected(rules, part):
    """The column rules (a, b, columns) that lie wholly in the part, turned round, and those wholly outside it."""
    return {(b, a, w) if a in part else (a, b, w) for a, b, w in rules if (a in part) == (b in part)}
