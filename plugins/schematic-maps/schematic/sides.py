"""The `switch_side` preference (layer 3): a switch drawn with its diverging side above or below its through track.

    "switch_side": {"20": "above"}

A drawn switch has one leg level, on the row of its points (its through track), and the other sloped to a row above or
below. The value says which side the sloped leg goes. What hangs off that leg moves as one, unturned, to the first rows
clear of the through track on the side asked for, or up to MAX_FURTHER rows further where that leaves fewer faults
(layout.turn_and_move): the switches beyond keep the side they were drawn with (name them as
well to change them), and the rows of the rest of the band are not touched.

It is applied to the finished rows, before `row_offset` and before the columns are placed again (layout.move_out), so
the fault report, numbers, station bars and labels all see the result. As with other hints, a value that causes a fault
(the moved part now lying on another track) is reported, not refused: moving further out clears some faults, not all.

A switch that is not drawn with one leg level and one sloped has no diverging side, and naming it stops.

A track that leaves one switch's diverging leg and comes back by another's (a passing siding) has both on one row, so
both are named: `{"1": "above", "2": "above"}`. A short crossover drawn as one diagonal has a diverging leg at each end:
name the half whose track stays, and the other half turns over with it (a warning says so).

"Above" and "below" are as the rows are laid out: on a band that `rotate_bands` turns end for end they swap.
"""
from .core import SchematicError, other_end
from .offsets import node_name, switches_named

SIDES = {"above": -1, "below": 1}       # rows count down the sheet
MAX_FURTHER = 8                         # rows past the nearest clear ones that a turned part is tried at


class SwitchSideError(SchematicError):
    """A `switch_side` that cannot be drawn: the message names the switch (and its value) at fault."""


def read(opts):
    """The `switch_side` preference as {switch label: "above" or "below"}, empty when absent, its shape checked."""
    got = opts.get("switch_side")
    if got is None:
        return {}
    if not isinstance(got, dict):
        raise SwitchSideError(f"switch_side must be an object of switch label to side, as {{\"20\": \"above\"}}, not {got!r}")
    for label, side in got.items():
        if not isinstance(label, str) or not label.strip():
            raise SwitchSideError(f"switch_side: a switch label must be a non-empty string, not {label!r}")
        if not isinstance(side, str) or side not in SIDES:
            raise SwitchSideError(f"switch_side for switch {label}: the side must be \"above\" or \"below\", not {side!r}")
    return dict(got)


def check_labels(nodes, opts, where):
    """Stop when a `switch_side` key names no switch of `nodes`, or two keys name one switch. `where` is the input's
    name, for the message."""
    seen = {}
    for label in read(opts):
        hits = switches_named(nodes, label)
        if not hits:
            raise SwitchSideError(f"{where}: switch_side names switch {label}, which this input does not have "
                                  "(a switch number, as drawn; a double crossover has no diverging side)")
        for n in hits:
            if seen.setdefault(n, label) != label:
                raise SwitchSideError(f"{where}: switch_side names switch {label} and switch {seen[n]}, which are the "
                                      "same switch: keep one")


def on_band(nodes, opts):
    """The `switch_side` keys that name a switch of `nodes`, in label order."""
    return [label for label in sorted(read(opts)) if switches_named(nodes, label)]


def resolve(nodes, opts):
    """{switch node: (label, side)} of the `switch_side` keys that name a switch of this band, by label order. A label
    that names several switches of the band is an error."""
    out = {}
    for label, side in sorted(read(opts).items()):
        hits = switches_named(nodes, label)
        if len(hits) > 1:
            raise SwitchSideError(f"switch_side for switch {label}: {len(hits)} switches of this band have that number "
                                  "(the halves of a crossover share one); it cannot say which to turn")
        out.update({n: (label, side) for n in hits})
    return out


def sloped_leg(R, nodes, strands, n):
    """(leg, strand, -1 when it goes above or 1 below) of switch `n`'s one sloped leg as drawn, or None when it does
    not have exactly one."""
    d, row, found = nodes[n], R["nrow"][n], []
    for port in "BC":
        sid = d["outs"].get(port) or d["ins"].get(port)
        if sid is None:
            continue
        to = R["nrow"][other_end(strands, sid, n)] if sid in R["diag"] else R["srow"][sid]
        if to != row:
            found.append((port, sid, 1 if to > row else -1))
    return found[0] if len(found) == 1 else None


def reach(side, strands, sid, cuts, through=False):
    """({strands}, {node: the strand it was reached by}) joined to strand `sid`, not passing between a named switch and
    its own sloped leg (`cuts`: {switch: that leg's strand}). `through`: from a switch reached, its sloped leg is
    followed too, so the part holds what the named switches in it carry. `side`: {node: its strands}."""
    strands_, came, todo = {sid}, {}, [sid]
    while todo:
        s = todo.pop(0)
        for t in (strands[s]["src"][0], strands[s]["dst"][0]):
            if t in came or cuts.get(t) == s:
                continue
            came[t] = s
            for k in side[t]:
                if k not in strands_ and (through or cuts.get(t) != k):
                    strands_.add(k)
                    todo.append(k)
    return strands_, came


def rejoins(R, nodes, strands, came, n, start):
    """The switches where the track from `n`'s sloped leg comes back by their own sloped legs, on its way round to `n`,
    the furthest round first. `came` is reach's, from strand `start`."""
    out, t = [], n
    while came[t] != start:
        t = other_end(strands, came[t], t)
        leg = sloped_leg(R, nodes, strands, t) if nodes[t]["kind"] == "switch" else None
        if leg and leg[1] == came[t] and leg[1] not in R["diag"]:      # naming a diagonal's other half is no help
            out.append(t)
    return out


def parts_to_turn(R, nodes, strands, named, warnings):
    """([(strands, nodes, named switches it hangs off)] for each part to move, one that another carries before it;
    the switches whose diverging leg is the other end of a named one's diagonal). A switch already on the side asked
    for moves nothing, with a warning. SwitchSideError when a switch has no diverging side, or its diverging track
    cannot change sides."""
    legs = {}
    for n, (label, side) in named.items():
        legs[n] = sloped_leg(R, nodes, strands, n)
        if legs[n] is None:
            raise SwitchSideError(f"switch_side for switch {label}: it is not drawn with one leg level and one sloped, "
                                  "so it has no diverging side to turn")
        if legs[n][2] == SIDES[side]:
            warnings.append(f"switch_side: switch {label}'s diverging side is drawn {side} its through track without "
                            "the preference")
    beside = {}
    for sid, s in strands.items():
        for t in {s["src"][0], s["dst"][0]}:
            beside.setdefault(t, []).append(sid)
    cuts = {n: leg[1] for n, leg in legs.items()}
    parts = {}                      # each part to move: its strands (without what it carries) -> the switches it hangs off
    for n, (label, side) in named.items():
        if legs[n][2] != SIDES[side]:
            parts.setdefault(frozenset(reach(beside, strands, cuts[n], cuts)[0]), []).append(n)
    moves, partners = [], set()
    for hang in parts.values():
        moved, came = reach(beside, strands, cuts[hang[0]], cuts, through=True)
        for n in hang:
            label, side = named[n]
            if cuts[n] in R["diag"]:
                o = other_end(strands, cuts[n], n)
                if cuts.get(o) == cuts[n]:
                    raise SwitchSideError(f"switch_side for switch {label}: its diverging leg and switch "
                                          f"{named[o][0]}'s are one diagonal, which turns both: name only the one whose "
                                          "through track stays where it is")
                partners.add(o)
            if n in came:
                back = rejoins(R, nodes, strands, came, n, cuts[hang[0]])
                raise SwitchSideError(
                    f"switch_side for switch {label}: what hangs off its diverging leg joins back to its through track"
                    + (f" at switch {node_name(nodes, back[-1])}, by that switch's diverging leg; naming it as well may "
                       f"let the part move, as {{\"{label}\": \"{side}\", \"{node_name(nodes, back[-1])}\": \"{side}\"}}"
                       if back else ", so the part cannot move as one"))
            if named[hang[0]][1] != side:
                raise SwitchSideError(f"switch_side puts switch {named[hang[0]][0]} {named[hang[0]][1]} and switch {label} "
                                      f"{side}, but one part hangs off both, so they go the same side")
        moves.append((moved, set(came), hang))
    return sorted(moves, key=lambda m: (len(m[0]), sorted(m[0]))), partners


def apply(R, nodes, strands, named, warnings, further=()):
    """(rows, nodes, moved) with each `named` switch (resolve's result) drawn on the side asked for; R and nodes are not
    changed, and R itself comes back when nothing moves. `moved`: the ids of the nodes and
    strands so moved. `further`: for each part of parts_to_turn, how many rows past the first ones clear of the through
    track it goes (none when left out)."""
    moves, partners = parts_to_turn(R, nodes, strands, named, warnings)
    if not moves:
        return R, nodes, set()
    before = {n: leg for n, d in nodes.items() if d["kind"] == "switch"
              for leg in (sloped_leg(R, nodes, strands, n),) if leg}
    srow, nrow = dict(R["srow"]), dict(R["nrow"])
    for (moved, inside, hang), more in zip(moves, further or [0] * len(moves)):
        rows = [srow[s] for s in moved if s in srow]
        if SIDES[named[hang[0]][1]] < 0:
            step = min(nrow[n] for n in hang) - 1 - max(rows)
        else:
            step = max(nrow[n] for n in hang) + 1 - min(rows)
        step += SIDES[named[hang[0]][1]] * more
        for rows_, keys in ((srow, moved), (nrow, inside)):
            for k in keys:
                if k in rows_:
                    rows_[k] += step
    low = min(srow.values())
    out = dict(R, srow={k: r - low for k, r in srow.items()}, nrow={k: r - low for k, r in nrow.items()})
    moved = {k for part, inside, _ in moves for k in part | inside}
    return out, turned_nodes(out, nodes, strands, named, before, partners, warnings), moved


def turned_nodes(R, nodes, strands, named, before, partners, warnings):
    """The nodes with the hand of every switch that `R` draws on its other side set to match. Stops when a named switch
    is not on the side asked for, or a switch that is neither named nor a named one's crossover partner changed side."""
    out = dict(nodes)
    for n, (_, _, was) in before.items():
        leg = sloped_leg(R, nodes, strands, n)
        now = leg[2] if leg else None
        if n in named and now != SIDES[named[n][1]]:
            raise SwitchSideError(f"switch_side for switch {named[n][0]}: it cannot be drawn {named[n][1]} its through "
                                  "track together with the other switches switch_side names, which move the same tracks")
        if now == was:
            continue
        if n not in named:
            if n not in partners or now is None:
                raise SwitchSideError(f"switch_side for switch {', '.join(v[0] for v in named.values())}: switch "
                                      f"{node_name(nodes, n)}, which it does not name, would change sides too")
            warnings.append(f"switch_side: switch {node_name(nodes, n)} turns over too, its diverging leg being the "
                            "other end of a named switch's diagonal")
        c_low = (leg[0] == "C") == (now > 0)        # core.legs reads the upper and lower leg from the hand
        out[n] = dict(nodes[n], hand=1 if c_low == (nodes[n]["sig"] == 1) else -1)
    return out
