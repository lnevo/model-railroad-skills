"""The `column_offset` preference (layer 3): a switch, and what hangs off it, drawn further along its run.

    "column_offset": {"20": 3}              # three columns to the right; -3 is three to the left
    "column_offset": {"20": "right"}        # to the right end of its run: next to the switch there
    "column_offset": {"20": {"columns": 3, "keep_width": true}}     # three to the right, the band no wider for it

A switch's run is the track at its points and the track on its level leg. The switch slides along it: one track grows
and the other shrinks. What only the sloped leg joins to the band hangs off the switch and moves with it as one; a
sloped leg that joins the band again further on (a siding) grows or shrinks as the run does. The other half of a
crossover drawn as one diagonal, or of a three-way switch, cannot be parted from it, so it slides along its own run by
as many columns.

With a number the switch moves exactly so many columns. What is in its way, on any row, is pushed along only as far as
it must go: the spare columns of the tracks ahead are used up first, and the band grows wider when they run out.
"right" and "left" push nothing: the switch goes as far as the tracks as drawn leave room. The tracks it slides along
keep the columns their names, their slopes and the `min_cells` hints need, not the ones that show a long track as long.

A track to a bumper that `shorten` names stays short: when its switch slides or is pushed away from the bumper, the
bumper follows.

With "keep_width" what stands in the band's outermost columns stays there and nothing passes it: the columns that the
run on one side of the switch gains come from the tracks on its other side. Spare columns are used up first; then the
tracks up against the edge, stubs too, are drawn shorter, down to what their names, slopes and `min_cells` hints need,
and one level column at a bumper. When that is not enough the key stops, naming the switch and how far it can go; the
plain number may still fit, even with no wider band, since it does not hold what stands at the edges. With plain
numbers on the same band, the width kept is the one those leave, and a switch sent to an end changes neither edge.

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

from .columns import node_text, run_cells, to_bumper
from .core import JUNCTION, SchematicError, other_end, three_way_parts
from .offsets import node_name, part_beyond, switches_named
from .rules import ladder_switches
from .sides import sloped_leg

MAX_COLUMN_OFFSET = 50      # columns: further than this is more than a run on a sheet is meant to have
ENDS = {"left": -1, "right": 1}


class ColumnOffsetError(SchematicError):
    """A `column_offset` that cannot be drawn: the message names the switch (and its value) at fault."""


class NoRoom(ColumnOffsetError):
    """Numbers that `align_column` works with and that do not fit: `right` would have to be `short` columns further from
    `left` than it is. `fixed` holds the nodes that stand at an edge of the band, and the edges."""

    def __init__(self, text, left, right, short, fixed):
        super().__init__(text)
        self.left, self.right, self.short, self.fixed = left, right, short, fixed


def read(opts):
    """The `column_offset` preference as {switch label: (columns, or "left" or "right"; whether the band keeps its
    width)}, empty when absent, its shape checked."""
    got = opts.get("column_offset")
    if got is None:
        return {}
    if not isinstance(got, dict):
        raise ColumnOffsetError("column_offset must be an object of switch label to columns, as {\"20\": 3} or "
                                f"{{\"20\": \"right\"}}, not {got!r}")
    out = {}
    for label, by in got.items():
        if not isinstance(label, str) or not label.strip():
            raise ColumnOffsetError(f"column_offset: a switch label must be a non-empty string, not {label!r}")
        keep = False
        if isinstance(by, dict):
            if set(by) != {"columns", "keep_width"}:
                raise ColumnOffsetError(f"column_offset for switch {label}: an object value holds \"columns\" and "
                                        "\"keep_width\", both, as {\"columns\": 3, \"keep_width\": true}, not "
                                        f"{sorted(map(str, by))}")
            keep, by = by["keep_width"], by["columns"]
            if not isinstance(keep, bool):
                raise ColumnOffsetError(f"column_offset for switch {label}: \"keep_width\" must be true or false, not "
                                        f"{keep!r}")
            if isinstance(by, str):
                raise ColumnOffsetError(f"column_offset for switch {label}: beside \"keep_width\" the columns must be a "
                                        f"whole number, not {by!r}")
        if isinstance(by, str) and by in ENDS:
            out[label] = (by, keep)
            continue
        if isinstance(by, bool) or not isinstance(by, int):
            raise ColumnOffsetError(f"column_offset for switch {label}: the value must be a whole number of columns (to "
                                    f"the right, or to the left when negative), \"left\" or \"right\", not {by!r}")
        if not 1 <= abs(by) <= MAX_COLUMN_OFFSET:
            raise ColumnOffsetError(f"column_offset for switch {label}: columns must be 1 to {MAX_COLUMN_OFFSET}, or -1 "
                                    f"to -{MAX_COLUMN_OFFSET} to the left, not {by}")
        out[label] = (by, keep)
    return out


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
    """[(switch node, label, value, whether the band keeps its width)] of the `column_offset` keys that name a switch of
    this band, by label order. A label that names several switches of the band is an error."""
    out = []
    for label, (by, keep) in sorted(read(opts).items()):
        hits = switches_named(nodes, label)
        if len(hits) > 1:
            raise ColumnOffsetError(f"column_offset for switch {label}: {len(hits)} switches of this band have that "
                                    "number (the halves of a crossover share one); it cannot say which to move")
        out += [(n, label, by, keep) for n in hits]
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


def trailing(nodes, strands, x, part, way, opts):
    """The bumpers that follow the nodes `part` when they go to the right (`way` 1) or the left (-1): each that a track
    `shorten` names joins to one of them from behind, so that the track stays as short as it is drawn."""
    if not opts.get("shorten"):
        return set()
    out = set()
    for sid, s in strands.items():
        end = to_bumper(sid, s, nodes, opts)
        if end is not None:
            n = other_end(strands, sid, end)
            if n in part and way * (x[n] - x[end]) > 0:
                out.add(end)
    return out


def rules(R, nodes, strands, x, need, enclosed, stubs=True, short=(), box=4):
    """[(left node, right node, least columns between them, why)] that the drawing `x` keeps and a move must keep too:
    each track's own need, the tracks a turnback is drawn round (as columns.place has them), the order on each row
    (row_order), and the full length of what never stretches: a diagonal, the link in a three-way switch, a stub on
    a sloped leg or one of the tracks `short` (without `stubs` those have only their track's own need). `box`: the
    columns kept for a helix end's box inside a turnback. `why`
    is (the tracks or turnbacks concerned). One that `x` itself does not keep (a relaxed or faulty drawing) is held at what it has."""
    out = [(s["src"][0], s["dst"][0], need[sid][2], (sid,)) for sid, s in strands.items()]
    for t, inside in enclosed.items():
        for sid in inside:
            n = strands[sid]["dst"][0]
            out.append((n, t, box if nodes[n].get("sub") == "helix" else 1, (sid, t)))
    out += row_order(R, nodes, strands, x, need)
    threes = [set(pair) for pair in three_way_parts(nodes).values()]
    sloped = {leg[1] for n, d in nodes.items() if d["kind"] == "switch" for leg in (sloped_leg(R, nodes, strands, n),) if leg}
    for sid, s in strands.items():
        u, v = s["src"][0], s["dst"][0]
        stub = stubs and (sid in sloped or sid in short) and "end" in (nodes[u]["kind"], nodes[v]["kind"])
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


def slid(x, counted, parts, held, loose=None, fixed=()):
    """pushed's result for the numbers `counted`, [(label, columns, the switches that must go exactly so far)], on the
    columns `x`. Each part goes along and pushes what is in its way under the rules `held`; then the switches stand where
    the numbers put them, and the nodes `fixed` ({node: column}) where they are, under the rules `loose` (`held` when
    None), which ask no more than `held` does."""
    new = dict(x)
    for way in (1, -1):
        for label, by, _ in counted:
            for k in parts[label] if by * way > 0 else ():
                new[k] += by
        new = cleared(new, way, held)
    pins = dict(fixed)
    pins.update({k: x[k] + sum(by for label, by, _ in counted if k in parts[label]) for _, _, exact in counted for k in exact})
    return pushed(new, pins, held if loose is None else loose)


LEFT, RIGHT = "\0left edge", "\0right edge"        # stand-ins for the edges of a band among its nodes
EDGE = ("edge",)                                    # the `why` of a rule that keeps a node inside them


def edges(x):
    """({edge, or node in an outermost column: its column}, the rules that keep every node of `x` between the edges)."""
    low, high = min(x.values()), max(x.values())
    at = {LEFT: low, RIGHT: high, **{n: c for n, c in x.items() if c in (low, high)}}
    return at, [rule for n in sorted(x) for rule in ((LEFT, n, 0, EDGE), (n, RIGHT, 0, EDGE))]


def edge_rules(x, part):
    """Rules for `room`: `part` does not pass an edge of the columns `x` and does not take the last node away from one."""
    at, out = edges(x)
    for edge, rule in ((LEFT, lambda n: (n, LEFT, 0, EDGE)), (RIGHT, lambda n: (RIGHT, n, 0, EDGE))):
        there = [n for n in at if n not in (LEFT, RIGHT) and at[n] == at[edge]]
        out += map(rule, there) if part.issuperset(there) else ()
    return at, out


def apply(R, nodes, strands, x, need, enclosed, wanted, opts, warnings, aligned=None):
    """The columns `x` with each wanted switch (resolve's result) and what moves with it slid along. `enclosed`: the
    tracks inside each turnback, as the search left them. x is not changed. `aligned`: None, or what
    `align_column` (align.py) asks for the switches it adds to `wanted`: {"labels": theirs, "cell": how wide a column of the
    band is drawn, "grow": (columns the left edge may go further left, the right one further right), "free": nodes at an
    edge that need not stay there}. They move with everything else held where it is as far as that can be: the tracks
    ahead are drawn shorter first, measured at the width they are drawn at. ColumnOffsetError when a switch has no run,
    two switches named each move the other, two numbers cannot both be had, or one cannot in the width it keeps."""
    parts, partners = {}, {}
    for n, label, by, _ in wanted:
        parts[label], partners[label] = moving(R, nodes, strands, n, label)
        parts[label] |= trailing(nodes, strands, x, parts[label], ENDS.get(by) or by, opts)
        if partners[label]:
            warnings.append(f"{'align_column' if aligned and label in aligned['labels'] else 'column_offset'}: "
                            f"{' and '.join(called(nodes, strands, h) for h in partners[label])} "
                            f"move{'s' if len(partners[label]) == 1 else ''} along with switch {label}: the track between them "
                            "keeps its length")
    for (n, one, *_), (m, two, *_) in itertools.combinations(wanted, 2):
        if m in parts[one] and n in parts[two]:
            raise ColumnOffsetError(f"column_offset for switch {one} and switch {two}: each moves the other with it, so "
                                    "name only one of them")
    ladder = set(ladder_switches(nodes, opts, strands))
    keeping, lined = {label for _, label, _, keep in wanted if keep}, set(aligned["labels"]) if aligned else set()
    short = {sid for sid, s in strands.items() if to_bumper(sid, s, nodes, opts)}

    def shorter(labels):
        """The needs, where a track that a switch of `labels` slides along need not show how long it is."""
        return {sid: run_cells(nodes, strands, R, sid, opts, ladder, long=False)[:3] if sid not in R["diag"] and
                any((s["src"][0] in parts[k]) != (s["dst"][0] in parts[k]) for k in labels) else need[sid]
                for sid, s in strands.items()}

    counted = [(label, by, (n, *partners[label])) for n, label, by, _ in wanted if by not in ENDS and label not in lined]
    held = rules(R, nodes, strands, x, shorter(parts.keys() - keeping - lined), enclosed, short=short)
    new, clash = slid(x, [c for c in counted if c[0] not in keeping], parts, held)
    if keeping and not clash:               # all the numbers together, between the edges that the plain ones leave
        fixed, between = edges(new)
        held = rules(R, nodes, strands, x, shorter(parts.keys() - lined), enclosed, short=short)
        least = {sid: need[sid] if sid in R["diag"] else
                 run_cells(nodes, strands, R, sid, opts, ladder, long=False, spare=False)[:3] for sid in strands}
        loose = rules(R, nodes, strands, x, least, enclosed, stubs=False) + between
        new, clash = slid(x, counted, parts, held, loose, fixed)
        if clash and not fixed.keys().isdisjoint(clash[:2]):
            raise ColumnOffsetError(too_wide(x, counted, parts, held, loose, fixed, clash, keeping))
    if clash:
        raise ColumnOffsetError(too_near(nodes, strands, counted, parts, clash))
    if aligned:                             # from the drawing the numbers alone give
        new = in_line(R, nodes, strands, new, need, enclosed, opts, ladder, short, counted,
                      [(label, by, (n, *partners[label])) for n, label, by, _ in wanted if label in lined], parts, aligned)
    if keeping or aligned:                  # a switch sent to an end has the room that is left now
        held = rules(R, nodes, strands, new, shorter(parts), enclosed, short=short)
    to_end = [(ENDS[by], n, label) for n, label, by, _ in wanted if by in ENDS]
    for way, n, label in sorted(to_end, key=lambda t: (-t[0], -t[0] * x[t[1]], t[2])):
        at, more = edge_rules(new, parts[label]) if keeping or aligned else ({}, [])
        free, why = room({**new, **at}, parts[label], way, held + more)
        side = "right" if way > 0 else "left"
        if free is None:
            raise ColumnOffsetError(f"column_offset for switch {label}: nothing stops it going {side}, so its run has no "
                                    "end there; give a number")
        names = [] if why[3] == EDGE else list(dict.fromkeys(track(nodes, strands, k) for k in why[3]))
        if not names:
            stop = "the band would not keep its width"
        elif len(why[3]) == 1:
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
    return {n: new[n] for n in x}


def in_line(R, nodes, strands, x, need, enclosed, opts, ladder, short, still, lined, parts, aligned):
    """apply's columns `x` with the switches of `lined`, in slid's form, moved for `align_column`; those of `still`, the
    numbers `x` was made with, stay unless they move along. No track need show how long it is, and a stub only its own need,
    from the start: nothing is pushed for room that it need not have in the end. NoRoom when it does not fit."""
    box = max(1, math.ceil(4 * opts["cell"] / aligned["cell"]))
    opts = dict(opts, cell=aligned["cell"])             # a name takes fewer columns where they are drawn wider
    held = rules(R, nodes, strands, x, {
        sid: need[sid] if sid in R["diag"] else run_cells(nodes, strands, R, sid, opts, ladder, long=False, spare=False)[:3]
        for sid in strands}, enclosed, stubs=False, short=short, box=box)
    fixed, between = edges(x)
    low, high = fixed[LEFT], fixed[RIGHT]
    fixed = {k: c - aligned["grow"][0] if c == low else c + aligned["grow"][1] for k, c in fixed.items()
             if k not in aligned["free"]}
    counted = lined + [(label, 0, exact) for label, _, exact in still]
    new, clash = slid(x, counted, parts, held, held + between, fixed)
    if clash:
        raise NoRoom(too_near(nodes, strands, counted, parts, clash) if fixed.keys().isdisjoint(clash[:2]) else
                     "the band has no more room", *clash, fixed)
    exact = {k for _, _, some in counted for k in some}.union(*(parts[label] for label, *_ in lined))
    return stacked(nodes, x, new, {**{k: new[k] for k in exact}, **fixed}, held + between)


def too_near(nodes, strands, counted, parts, clash):
    """The message for two numbers that cannot both be had, `clash` being pushed's."""
    a, b, short = clash
    names = [label for label, *_ in counted if a in parts[label] or b in parts[label]]
    return (f"column_offset for switch {' and switch '.join(names)}: {called(nodes, strands, a)} and "
            f"{called(nodes, strands, b)} would be {short:g} column{'s' * (short != 1)} too near "
            "each other for what is drawn between them")


def stacked(nodes, x, new, pins, held):
    """The columns `new` with the switches that stood in one column of `x` and were pushed the same way, not equally far,
    brought into one again where the rules `held` leave room for that with the nodes `pins` ({node: column}) where they
    are. Track ends and turnbacks may be pushed for it, a switch that has not moved may not."""
    out = new
    for right in (True, False):
        for c in sorted(set(x.values()), reverse=not right):        # what is nearest the switch that slides first
            group = sorted(n for n in x if x[n] == c and n not in pins and nodes[n]["kind"] in JUNCTION
                           and (out[n] > c if right else out[n] < c))
            for n in group:
                far = (max if right else min)(out[m] for m in group)
                if out[n] != far:
                    tried, _ = pushed(out, {**pins, **{m: out[m] for m in group}, n: far}, held)
                    if tried and all(tried[m] == x[m] for m in x if out[m] == x[m] and nodes[m]["kind"] in JUNCTION):
                        out = tried
    return out


def too_wide(x, counted, parts, held, loose, fixed, clash, keeping):
    """The message for numbers that cannot be had in the width the band keeps, `clash` being pushed's: the switch, and
    how far it can go when only one is at fault."""
    k = next(n for n in clash[:2] if n not in fixed)
    names = [label for label, *_ in counted if label in keeping and k in parts[label]]
    who = f"column_offset for switch {' and switch '.join(names)}: "
    short = ("the tracks between it and the edge of the band cannot be drawn shorter, and what stands at the edge stays "
             "there (the plain number, without keep_width, may still fit)")
    if len(names) > 1:
        return f"{who}the band cannot keep its width when switch {names[-1]} moves by all of these: {short}"
    by = next(by for label, by, _ in counted if label == names[0])
    way = 1 if by > 0 else -1
    most = next((i for i in range(abs(by) - 1, 0, -1)
                 if not slid(x, [(label, i * way if label == names[0] else b, exact) for label, b, exact in counted],
                             parts, held, loose, fixed)[1]), 0)
    others = " with the other numbers as they are" if len(counted) > 1 else ""
    return (f"{who}it cannot go {abs(by)} column{'s' * (abs(by) != 1)} further {'right' if way > 0 else 'left'} in the "
            f"width the band keeps{others}{f', at most {most}' if most else ', nor any less' if abs(by) > 1 else ''}: {short}")


def track(nodes, strands, k):
    """A track, or a turnback, as a message calls it."""
    if k not in strands:
        return node_text(nodes, strands, k)
    return "the track between " + " and ".join(called(nodes, strands, strands[k][end][0]) for end in ("src", "dst"))
