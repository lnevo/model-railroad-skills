"""The `row_offset` preference (layer 3): a switch, and what hangs off it, drawn further out.

    "row_offset": {"20": 1}

A switch reached by a sloped track sits that many rows further from the track the slope leaves, on the side the rules
already chose. The slope is drawn that many rows longer (at 45 degrees, so that many columns longer too), and every
track, switch, bumper and turnback beyond the switch moves with it: the rows of the part that hangs off the switch
all change by the offset, and the columns are then placed as for any other rows (columns.place), so what is beyond
moves along. Nothing else is touched: the rows the search chose for the rest of the band stay.

It is applied to the rows the search chose, before the columns are placed (layout.layout_one), so the clash checks,
the fault report, station bars and labels all see the moved part. As with other hints, a value that causes a fault
(a track now crossing or lying on another) is reported, not refused.

The slope a switch is "reached by" is the one track into it that is level at the switch and sloped at the switch
at its other end. A switch with no such track (every track into it is level with it: it is on the row of the track it
joins), or with two, or one whose far side joins back to the slope's other end (a loop: the part cannot move as a unit)
stops with an error naming the switch; the orientation that cannot take it is dropped, and the run stops only when no
orientation can (layout.layout).
"""
from .columns import refs
from .core import SchematicError

MAX_ROW_OFFSET = 8      # rows: a slope longer than this is more than a sheet band is meant to take


class RowOffsetError(SchematicError):
    """A `row_offset` that cannot be drawn: the message names the switch (and its value) at fault."""


def read(opts):
    """The `row_offset` preference as {switch label: rows}, empty when absent. RowOffsetError on anything but an object
    of non-empty strings to whole numbers from 1 to MAX_ROW_OFFSET (a bool is not a number here)."""
    got = opts.get("row_offset")
    if got is None:
        return {}
    if not isinstance(got, dict):
        raise RowOffsetError(f"row_offset must be an object of switch label to rows, as {{\"20\": 1}}, not {got!r}")
    for label, rows in got.items():
        if not isinstance(label, str) or not label.strip():
            raise RowOffsetError(f"row_offset: a switch label must be a non-empty string, not {label!r}")
        if isinstance(rows, bool) or not isinstance(rows, int):
            raise RowOffsetError(f"row_offset for switch {label}: rows must be a whole number, not {rows!r}")
        if rows < 0:
            raise RowOffsetError(f"row_offset for switch {label}: {rows} is negative; a row offset puts the switch "
                                 f"further out, 1 to {MAX_ROW_OFFSET} rows (the search already draws the slope as "
                                 "short as the rules allow)")
        if not 1 <= rows <= MAX_ROW_OFFSET:
            raise RowOffsetError(f"row_offset for switch {label}: rows must be 1 to {MAX_ROW_OFFSET}, not {rows}")
    return dict(got)


def switches_named(nodes, label):
    """The switches of `nodes` that `label` names: by plan part number, label, or label without a move star."""
    return [n for n, d in nodes.items() if d["kind"] == "switch" and str(label) in refs(nodes, n)]


def check_labels(nodes, opts, where):
    """Stop when a `row_offset` key names no switch of `nodes` (a graph's or a band's), or two keys name one switch.
    `where` is the input's name, for the message."""
    seen = {}
    for label in read(opts):
        hits = switches_named(nodes, label)
        if not hits:
            raise RowOffsetError(f"{where}: row_offset names switch {label}, which this input does not have "
                                 "(a switch number, as drawn)")
        for n in hits:
            if seen.setdefault(n, label) != label:
                raise RowOffsetError(f"{where}: row_offset names switch {label} and switch {seen[n]}, which are the "
                                     "same switch: keep one")


def resolve(nodes, opts):
    """[(switch node, label, rows)] of the `row_offset` keys that name a switch of this band, by label order. A label
    that names several switches of the band (the halves of a crossover share a number) is an error."""
    out = []
    for label, rows in sorted(read(opts).items()):
        hits = switches_named(nodes, label)
        if len(hits) > 1:
            raise RowOffsetError(f"row_offset for switch {label}: {len(hits)} switches of this band have that number "
                                 "(the halves of a crossover share one); it cannot say which to move")
        out += [(n, label, rows) for n in hits]
    return out


def entering_slope(R, nodes, strands, n, label):
    """(strand, switch it comes from) for the one track into switch `n` that is level at `n` and sloped at the other
    switch: a diagonal, or a track whose level run is on `n`'s row and so slopes at its other end."""
    srow, nrow, diag = R["srow"], R["nrow"], R["diag"]
    found = []
    for sid, s in strands.items():
        u, v = s["src"][0], s["dst"][0]
        if n not in (u, v) or u == v:
            continue
        m = v if u == n else u
        if nodes[m]["kind"] != "switch" or m not in nrow or nrow[m] == nrow[n]:
            continue
        if sid in diag or srow[sid] == nrow[n]:
            found.append((sid, m))
    if not found:
        raise RowOffsetError(f"row_offset for switch {label}: no sloped track runs into it (every track into it is "
                             "level with it, so it is on the row of the track it joins), so there is nothing to put "
                             "it further from")
    if len(found) > 1:
        raise RowOffsetError(f"row_offset for switch {label}: {len(found)} sloped tracks run into it, so it cannot "
                             "say which track to move away from")
    return found[0]


def part_beyond(strands, n, cut):
    """(nodes, strands) joined to switch `n` without using strand `cut`: what hangs off `n` on the far side of the slope."""
    side = {}
    for sid, s in strands.items():
        for t in (s["src"][0], s["dst"][0]):
            side.setdefault(t, []).append(sid)
    nodes_, sids, todo = {n}, set(), [n]
    while todo:
        t = todo.pop()
        for sid in side.get(t, ()):
            if sid == cut or sid in sids:
                continue
            sids.add(sid)
            for o in (strands[sid]["src"][0], strands[sid]["dst"][0]):
                if o not in nodes_:
                    nodes_.add(o)
                    todo.append(o)
    return nodes_, sids


def apply(R, nodes, strands, wanted):
    """The rows `R` with each wanted switch (resolve's result) and what hangs off it moved that many rows further from
    the track its entering slope leaves; R is not changed. RowOffsetError when a switch has no such slope or one
    that cannot be lengthened (the part beyond joins back to the slope's other end). The rows are shifted back
    up if the move took the band under row 0."""
    if not wanted:
        return R
    srow, nrow = dict(R["srow"]), dict(R["nrow"])
    for n, label, rows in wanted:
        now = dict(R, srow=srow, nrow=nrow)
        sid, m = entering_slope(now, nodes, strands, n, label)
        moved_nodes, moved = part_beyond(strands, n, sid)
        if m in moved_nodes:
            raise RowOffsetError(f"row_offset for switch {label}: what hangs off it joins back to the track its slope "
                                 "leaves (a loop), so the part cannot move as one")
        step = rows if nrow[n] > nrow[m] else -rows
        for k in moved | {sid}:         # the entering track too: its level run is at the switch, only its slope grows
            if k in srow:
                srow[k] += step
        for t in moved_nodes:
            if t in nrow:
                nrow[t] += step
    low = min(srow.values())
    if low < 0:
        srow = {k: r - low for k, r in srow.items()}
        nrow = {k: r - low for k, r in nrow.items()}
    return dict(R, srow=srow, nrow=nrow)
