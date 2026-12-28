"""The `column_offset` preference (layer 3): a switch, and what hangs off it, drawn further along its run.

    "column_offset": {"20": 3}              # three columns to the right; -3 is three to the left
    "column_offset": {"20": "right"}        # to the right end of its run: next to the switch there

A switch's run is the track at its points and the track on its level leg. The switch slides along it: one track grows
and the other shrinks. What only the sloped leg joins to the band hangs off the switch and moves with it as one; a
sloped leg that joins the band again further on (a siding) grows or shrinks as the run does. The other half of a
crossover drawn as one diagonal, or of a three-way switch, cannot be parted from it, so it slides along its own run by
as many columns.

With a number the switch moves exactly so many columns. What is in its way, on any row, is pushed along only as far as
it must go: the spare columns of the tracks ahead are used up first, and the band grows wider when they run out.
"right" and "left" push nothing: the switch goes as far as the tracks as drawn leave room. The tracks it slides along
keep the columns their names, their slopes and the `min_cells` hints need, not the ones that show a long track as long.

It is applied last, to the finished columns, after `mirror`, `switch_side` and `row_offset`: columns are counted on the
drawing those left. No row changes, and what lies on each row keeps its order from left to right (row_order), so a
drawing without faults gets none. One that has a fault keeps it, and may get another beside it: both are reported, not
refused. The fault report, numbers, station bars and labels all see the result.

Several numbers act together: a switch that hangs off another named one moves by both. Two that each move the other (the
halves of one crossover) cannot both be named. The switches sent to an end go
after them, the one furthest along first, so two on one run end up side by side.
"""
import collections
import itertools
import math

from .columns import node_text, run_cells
from .core import SchematicError, other_end, three_way_parts
from .offsets import node_name, part_beyond, switches_named
from .rules import ladder_switches
from .sides import sloped_leg

MAX_COLUMN_OFFSET = 50      # columns: further than this is more than a run on a sheet is meant to have
ENDS = {"left": -1, "right": 1}


class ColumnOffsetError(SchematicError):
    """A `column_offset` that cannot be drawn: the message names the switch (and its value) at fault."""


def read(opts):
    """The `column_offset` preference as {switch label: columns, or "left" or "right"}, empty when absent, its shape
    checked."""
    got = opts.get("column_offset")
    if got is None:
        return {}
    if not isinstance(got, dict):
        raise ColumnOffsetError("column_offset must be an object of switch label to columns, as {\"20\": 3} or "
                                f"{{\"20\": \"right\"}}, not {got!r}")
    for label, by in got.items():
        if not isinstance(label, str) or not label.strip():
            raise ColumnOffsetError(f"column_offset: a switch label must be a non-empty string, not {label!r}")
        if isinstance(by, str) and by in ENDS:
            continue
        if isinstance(by, bool) or not isinstance(by, int):
            raise ColumnOffsetError(f"column_offset for switch {label}: the value must be a whole number of columns (to "
                                    f"the right, or to the left when negative), \"left\" or \"right\", not {by!r}")
        if not 1 <= abs(by) <= MAX_COLUMN_OFFSET:
            raise ColumnOffsetError(f"column_offset for switch {label}: columns must be 1 to {MAX_COLUMN_OFFSET}, or -1 "
                                    f"to -{MAX_COLUMN_OFFSET} to the left, not {by}")
    return dict(got)


def check_labels(nodes, opts, where):
    """Stop when a `column_offset` key names no switch of `nodes`, or two keys name one switch. `where` is the input's
    name, for the message."""
    seen = {}
    for label in read(opts):
        hits = switches_named(nodes, label)
        if not hits:
            raise ColumnOffsetError(f"{where}: column_offset names switch {label}, which this input does not have "
                                    "(a switch number, as drawn; a double crossover cannot be named)")
        for n in hits:
            if seen.setdefault(n, label) != label:
                raise ColumnOffsetError(f"{where}: column_offset names switch {label} and switch {seen[n]}, which are "
                                        "the same switch: keep one")


def on_band(nodes, opts):
    """The `column_offset` keys that name a switch of `nodes`, in label order."""
    return [label for label in sorted(read(opts)) if switches_named(nodes, label)]


def resolve(nodes, opts):
    """[(switch node, label, value)] of the `column_offset` keys that name a switch of this band, by label order. A
    label that names several switches of the band is an error."""
    out = []
    for label, by in sorted(read(opts).items()):
        hits = switches_named(nodes, label)
        if len(hits) > 1:
            raise ColumnOffsetError(f"column_offset for switch {label}: {len(hits)} switches of this band have that "
                                    "number (the halves of a crossover share one); it cannot say which to move")
        out += [(n, label, by) for n in hits]
    return out


def called(nodes, strands, n):
    """A node as a message calls it."""
    kind = {"switch": "switch ", "dx": "double crossover "}.get(nodes[n]["kind"], "")
    if nodes[n].get("sub") == "link" and nodes[n].get("label"):
        kind = "connector "
    return kind + (node_name(nodes, n) if kind else node_text(nodes, strands, n))


def moving(R, nodes, strands, n, label):
    """(the nodes that move with switch `n`, itself included; the other halves that slide along with it)."""
    beside = {k: [*d["ins"].values(), *d["outs"].values()] for k, d in nodes.items()}
    leg = sloped_leg(R, nodes, strands, n)
    if leg is None:
        raise ColumnOffsetError(f"column_offset for switch {label}: it is not drawn with one leg level and one sloped, "
                                "so it has no run to move along")
    for sid in beside[n]:
        if sid in R["diag"] and sid != leg[1]:
            m = other_end(strands, sid, n)
            raise ColumnOffsetError(f"column_offset for switch {label}: the track at its points is one diagonal from "
                                    f"{called(nodes, strands, m)}, which cannot be drawn longer, so it has no run of its "
                                    f"own; it moves with {called(nodes, strands, m)}")
    threes = [set(pair) for pair in three_way_parts(nodes).values()]
    out, halves, todo = {n}, [], [n]
    while todo:
        c = todo.pop()
        leg = sloped_leg(R, nodes, strands, c)
        for sid in beside[c]:
            o = other_end(strands, sid, c)
            if o in out:
                continue
            rigid = sid in R["diag"]
            if rigid or (leg and leg[1] == sid):
                part, sids = part_beyond(strands, o, sid) if o != c else (set(), set())
                if out.isdisjoint(part):        # nothing but this track joins it to the switches that move
                    out |= part
                    continue
            if rigid or {c, o} in threes:
                out.add(o)
                halves.append(o)
                todo.append(o)
    return out, halves


def rules(R, nodes, strands, x, need, enclosed):
    """[(left node, right node, least columns between them, why)] that the drawing `x` keeps and a move must keep too:
    each track's own need, the tracks a turnback is drawn round (as columns.place has them), the order on each row
    (row_order), and the full length of what never stretches: a diagonal, the link in a three-way switch, a stub on
    a sloped leg. `why` is (the tracks or turnbacks concerned). One that `x` itself does not keep (a relaxed or faulty
    drawing) is held at what it has."""
    out = [(s["src"][0], s["dst"][0], need[sid][2], (sid,)) for sid, s in strands.items()]
    for t, inside in enclosed.items():
        for sid in inside:
            n = strands[sid]["dst"][0]
            out.append((n, t, 4 if nodes[n].get("sub") == "helix" else 1, (sid, t)))
    out += row_order(R, nodes, strands, x, need)
    threes = [set(pair) for pair in three_way_parts(nodes).values()]
    sloped = {leg[1] for n, d in nodes.items() if d["kind"] == "switch" for leg in (sloped_leg(R, nodes, strands, n),) if leg}
    for sid, s in strands.items():
        u, v = s["src"][0], s["dst"][0]
        stub = sid in sloped and "end" in (nodes[u]["kind"], nodes[v]["kind"])
        if sid in R["diag"] or {u, v} in threes or stub:
            out += [(u, v, x[v] - x[u], (sid,)), (v, u, x[u] - x[v], (sid,))]
    return [(u, v, min(w, x[v] - x[u]), why) for u, v, w, why in out if u != v]


def halves(a, b):
    """The rows from `a` up to `b`, without `b`, and the places halfway between them."""
    return [a + i / 2 for i in range(int(2 * (b - a)))]


def row_order(R, nodes, strands, x, need):
    """Rules that keep every two things next to each other on a row in their order, a column apart (or as near as they
    are): level runs, with room for a connector's circle, and the places where slopes and turnbacks pass the row. Halfway
    between two rows counts as one, so two tracks that join the same two switches a row apart, one sloping at each end,
    are not drawn as one line."""
    nrow, srow = R["nrow"], R["srow"]
    circle = lambda n: 1 if nodes[n].get("sub") in ("link", "helix") else 0
    at, turns = collections.defaultdict(list), collections.defaultdict(list)    # row: [(left node, + columns, right node, + columns, id)]
    for sid, s in strands.items():
        u, v = s["src"][0], s["dst"][0]
        if sid in R["diag"]:
            down = nrow[v] - nrow[u]
            for i in halves(0, abs(down)) + [abs(down)]:
                off = i * (x[v] - x[u]) / abs(down) if down else 0
                at[nrow[u] + (i if down > 0 else -i)].append((u, off, u, off, sid))
            continue
        su, sv, _ = need[sid]
        r = srow[sid]
        for n, k, way in ((u, su, 1), (v, sv, -1)):
            for i in halves(0, k):                                              # the slope at that end
                at[nrow[n] + (i if r > nrow[n] else -i)].append((n, way * i, n, way * i, sid))
        at[r].append((u, su - circle(u), v, circle(v) - sv, sid))
        for n in (u, v):
            if nodes[n]["kind"].startswith("turn"):
                turns[n].append(r)
    for t, (r1, r2) in ((t, sorted(rs)) for t, rs in turns.items() if len(rs) == 2):
        off = 0.5 if nodes[t]["kind"] == "turnR" else -0.5
        for r in halves(r1, r2)[1:]:
            at[r].append((t, off, t, off, t))
    out = []
    for things in at.values():
        things.sort(key=lambda a: (x[a[0]] + a[1], x[a[2]] + a[3], a[4]))
        far = None                                              # of those so far, the one that reaches furthest right
        for a, b in zip([None] + things, things):
            for left in ([a, far] if far is not a else [a]) if a else ():
                gap = x[b[0]] + b[1] - x[left[2]] - left[3]
                out.append((left[2], b[0], math.ceil(min(gap, 1) + left[3] - b[1]), (left[4], b[4])))
            if far is None or x[b[2]] + b[3] > x[far[2]] + far[3]:
                far = b
    return out


def cleared(x, way, held):
    """The columns `x` with every node moved on to the right (`way` 1) or the left (-1), as little as the rules `held`
    ask, so that all of them hold."""
    out, after = dict(x), collections.defaultdict(list)
    for u, v, w, _ in held:
        after[u if way > 0 else v].append((v if way > 0 else u, w))
    todo = collections.deque(sorted(out))
    while todo:
        a = todo.popleft()
        for b, w in after[a]:
            if way * (out[b] - out[a]) < w:
                out[b] = out[a] + way * w
                todo.append(b)
    return out


def pushed(x, pins, held):
    """(columns, None): `x`, which keeps the rules `held`, with the nodes `pins` at their columns and every other node as
    near its own as the rules allow; or (None, (pinned node, pinned node, columns short)) when two pins are too near each other."""
    low, high = dict(pins), dict(pins)              # the least and the most column the pins leave each node
    by = {n: n for n in pins}                       # the pin that sets the least one
    fwd = collections.defaultdict(list)
    back = collections.defaultdict(list)
    for u, v, w, _ in held:
        fwd[u].append((v, w))
        back[v].append((u, w))
    todo = collections.deque(sorted(pins))
    while todo:
        u = todo.popleft()
        for v, w in fwd[u]:
            if v not in low or low[v] < low[u] + w:
                if v in pins:
                    return None, (by[u], v, low[u] + w - pins[v])
                low[v], by[v] = low[u] + w, by[u]
                todo.append(v)
    todo = collections.deque(sorted(pins))
    while todo:
        v = todo.popleft()
        for u, w in back[v]:
            if u not in high or high[u] > high[v] - w:      # never a pin: the least columns already fit them all
                high[u] = high[v] - w
                todo.append(u)
    return {n: min(max(c, low.get(n, c)), high.get(n, math.inf)) for n, c in x.items()}, None


def room(x, part, way, held):
    """(columns, rule): how far the nodes `part` can go to the right (`way` 1) or the left (-1) of the columns `x` with
    nothing else moved, and the first rule to stop them; (None, None) when none does."""
    least, why = None, None
    for rule in held:
        u, v, w, _ = rule
        if (u in part) != (v in part) and (u if way > 0 else v) in part and (least is None or x[v] - x[u] - w < least):
            least, why = x[v] - x[u] - w, rule
    return least, why


def apply(R, nodes, strands, x, need, enclosed, wanted, opts, warnings):
    """The columns `x` with each wanted switch (resolve's result) and what moves with it slid along. `enclosed`: the
    tracks inside each turnback, as the search left them. x is not changed. ColumnOffsetError when a switch has no run,
    two switches named each move the other, or two numbers cannot both be had."""
    parts, partners = {}, {}
    for n, label, _ in wanted:
        parts[label], partners[label] = moving(R, nodes, strands, n, label)
        if partners[label]:
            warnings.append(f"column_offset: {' and '.join(called(nodes, strands, h) for h in partners[label])} "
                            f"move{'s' if len(partners[label]) == 1 else ''} along with switch {label}: the track between them "
                            "keeps its length")
    for (n, one, _), (m, two, _) in itertools.combinations(wanted, 2):
        if m in parts[one] and n in parts[two]:
            raise ColumnOffsetError(f"column_offset for switch {one} and switch {two}: each moves the other with it, so "
                                    "name only one of them")
    ladder, need = set(ladder_switches(nodes, opts, strands)), dict(need)
    for sid, s in strands.items():          # a track that a switch slides along need not show how long it is
        if sid not in R["diag"] and any((s["src"][0] in part) != (s["dst"][0] in part) for part in parts.values()):
            need[sid] = run_cells(nodes, strands, R, sid, opts, ladder, long=False)[:3]
    held = rules(R, nodes, strands, x, need, enclosed)
    counted = [(label, by) for _, label, by in wanted if by not in ENDS]
    new = dict(x)
    for way in (1, -1):                     # the parts go along, and push what is in the way
        for label, by in counted:
            for k in parts[label] if by * way > 0 else ():
                new[k] += by
        new = cleared(new, way, held)
    pins = {k: x[k] + sum(by for label, by in counted if k in parts[label]) for n, label, by in wanted if by not in ENDS
            for k in (n, *partners[label])}
    new, clash = pushed(new, pins, held)    # and each switch named stands where the numbers put it
    if clash:
        a, b, short = clash
        names = [label for label, _ in counted if a in parts[label] or b in parts[label]]
        raise ColumnOffsetError(f"column_offset for switch {' and switch '.join(names)}: {called(nodes, strands, a)} and "
                                f"{called(nodes, strands, b)} would be {short:g} column{'s' * (short != 1)} too near "
                                "each other for what is drawn between them")
    to_end = [(ENDS[by], n, label) for n, label, by in wanted if by in ENDS]
    for way, n, label in sorted(to_end, key=lambda t: (-t[0], -t[0] * x[t[1]], t[2])):
        free, why = room(new, parts[label], way, held)
        side = "right" if way > 0 else "left"
        if free is None:
            raise ColumnOffsetError(f"column_offset for switch {label}: nothing stops it going {side}, so its run has no "
                                    "end there; give a number")
        names = list(dict.fromkeys(track(nodes, strands, k) for k in why[3]))
        if len(why[3]) == 1:
            stop = f"{names[0]} cannot be drawn shorter"
        elif len(names) == 1:               # a siding: both its tracks join the same two switches
            stop = f"{names[0].replace('the track', 'the two tracks', 1)} would meet"
        else:
            stop = f"{' and '.join(names)} would meet"
        for k in parts[label]:
            new[k] += way * free
        warnings.append(f"column_offset: switch {label} is drawn {free:g} column{'s' * (free != 1)} further {side}, where "
                        f"{stop}" if free else
                        f"column_offset: switch {label} is as far {side} as it goes without the preference: {stop}")
    return new


def track(nodes, strands, k):
    """A track, or a turnback, as a message calls it."""
    if k not in strands:
        return node_text(nodes, strands, k)
    return "the track between " + " and ".join(called(nodes, strands, strands[k][end][0]) for end in ("src", "dst"))
