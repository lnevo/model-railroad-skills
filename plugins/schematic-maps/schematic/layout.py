"""Lay out one band and test the result for lines that cross or lie on top of each other."""
import collections  # noqa: F401
import itertools

from .columns import Unsettled, hold_most, node_text, overlaps, place, rules_of_rows, spans
from .core import JUNCTION, SchematicError, dedupe  # noqa: F401
from . import align, along, mirror, offsets, rules, sides
from .orient import build, columns, loops_of, orient, split_through_loops
from .rows import Rows
from .sweep import sweep



BIG_BAND = 100              # a band with this many switches or more gets the lighter search below,
BIG_LOOPS = 20              # and so does one with this many independent loops (HART's bands have 14 at most)
BIG_ORIENTATIONS = 3        # a big band lays out only its cheapest few orientations


def turnback_names(opts):
    """The `turnbacks` preference (layer 3): track names each drawn as a turnback, checked."""
    names = opts.get("turnbacks") or ()
    if not isinstance(names, (list, tuple)) or not all(isinstance(n, str) and n for n in names):
        raise SchematicError(f"turnbacks must be a list of track names, not {names!r}")
    return list(names)


def wanted_turnbacks(g, opts):
    """The edges of this band that the `turnbacks` preference names, each to be drawn as a turnback."""
    names = turnback_names(opts)
    return {e["id"] for e in g["edges"] if any(n in e["names"] for n in names)}


def describe_fault(f):
    """One drawing fault from `faults`, as text: what it is and the two strands (or nodes) involved."""
    return f"{f[0]}: {f[1]} / {f[3]}"


def layout(g, opts, warnings):
    """Try the cheapest few orientations and keep the drawing with the fewest faults. Tracks named in the
    `turnbacks` preference are turnbacks in every orientation tried. The `mirror`, `switch_side` and `row_offset`
    preferences take no part in that choice: the drawing kept is the one made without them, and the parts they name are
    then mirrored (mirror_parts) and moved (turn_and_move), and the `column_offset` switches slid along last
    (slide_along)."""
    best = None
    g, notes = split_through_loops(g)
    warnings.extend(notes)
    need = wanted_turnbacks(g, opts)
    cut = {e["id"] for e in g["edges"] if e.get("split")} & need
    if cut:         # a balloon loop on a through route was cut in two stubs, each to a bumper: never a turnback
        need -= cut
        names = sorted({n for e in g["edges"] if e["id"] in cut for n in e["names"]})
        warnings.append(f"turnbacks: {', '.join(names)} is a balloon loop on a through route, drawn as two stubs "
                        "to bumpers, so it cannot be a turnback and the preference is ignored for it")
    found = orient(g, require=need, log=warnings.append)
    if need:
        found = [(sig, T) for sig, T in found if need <= set(T)]      # a track to an end is never a turnback
        if not found:
            names = sorted({n for e in g["edges"] if e["id"] in need for n in e["names"]})
            raise SchematicError(f"no orientation draws {', '.join(names)} as turnbacks (preference turnbacks)")
    junctions = sum(d["kind"] in JUNCTION for d in g["nodes"].values())
    loops = loops_of(g)
    big = junctions >= BIG_BAND or loops >= BIG_LOOPS
    if big:         # the full search takes many minutes a band this size: say what is left out
        warnings.append(f"big band ({junctions} switches, {loops} loops; {BIG_BAND} switches or {BIG_LOOPS} loops is "
                        f"big): a lighter search. Only the {BIG_ORIENTATIONS} cheapest orientations that settle, of the "
                        f"{len(found)} kept, are laid out; the row search tries its other starts in the first round of each "
                        "only; and a switch tried with its other leg level re-solves only the rows next to it")
    for relax in (False, True):     # the relaxed pass runs only when no orientation settles as it is
        if best is not None:
            break
        unsettled = drawn = 0
        for sig, T in found:
            if big and drawn >= BIG_ORIENTATIONS:     # a big band: enough orientations have settled
                break
            w = []
            try:
                band = layout_one(g, sig, T, opts, w, relax=relax, big=big)
            except Unsettled as e:      # this way of facing the switches gives columns that cannot hold: try the next
                if not relax:
                    unsettled += 1
                    warnings.append(f"orientation {unsettled} of {len(found)} dropped: {e}")
                continue
            drawn += 1
            pos = band["x"]
            score = (end_violations(band["nodes"], pos, g, opts),
                     len(faults(band)) + len(band.get("relaxed", ())) + 3 * len(w), len(T))
            if best is None or score < best[0]:
                best = (score, band, w)
            if score[0] == 0 and score[1] == 0:
                break
    if best is None:
        raise SchematicError(f"no drawing found: the column placement did not settle in any of the {len(found)} "
                             "orientations tried")
    warnings.extend(best[2])
    band = mirror_parts(best[1], g, opts, warnings)
    slid, later = along.resolve(band["nodes"], opts), align.on_band(band, opts)
    if not slid and not later:
        return turn_and_move(band, g, opts, warnings)
    order, enclosed = band["placing"][:2]
    crowd = band.get("crowded_before", {pair_of(f) for f in crowded(band, order)})
    before, notes = turn_and_move(band, g, opts, warnings), []
    out = slide_along(before, g, opts, notes, slid, order, enclosed, crowd) if slid else before
    warnings.extend(notes)
    if later:       # `align_column` slides the band again, with these, once every band of the sheet is laid out (align.apply)
        out = dict(out, sliding=dict(before=before, g=g, wanted=slid, order=order, enclosed=enclosed, crowd=crowd,
                                     notes=notes, warnings=warnings))
    return out


def summary(title, band, warnings):
    """The log's line for one band: its drawing faults, what was relaxed and the warnings."""
    found = faults(band) + band.get("crowded", [])
    return (f"{title}: {len(found)} drawing faults {[describe_fault(f) for f in found]}"
            + (f"; {len(band['relaxed'])} relaxed {band['relaxed']}" if band.get("relaxed") else "")
            + (f"; {len(warnings)} warnings {warnings}" if warnings else ""))


def slide_along(band, g, opts, warnings, wanted, order, enclosed, crowd, aligned=None):
    """The finished drawing with each `column_offset` switch (`wanted`, along.resolve's result) moved along its run
    (along.apply). Only columns change, and only those of what moves. `order`, `enclosed`: as the search or the mirroring
    left them; `crowd`: the crowded pairs of the drawing without any key, which are not new. `aligned`: as along.apply
    takes it."""
    x = along.apply(band["R"], band["nodes"], band["strands"], band["x"], band["need"], enclosed, wanted, opts,
                    warnings, aligned)
    out = {k: v for k, v in band.items() if k != "crowded"}
    out["x"] = x
    new = [f for f in crowded(out, order) if pair_of(f) not in crowd]
    if end_violations(out["nodes"], x, g, opts) > end_violations(band["nodes"], band["x"], g, opts):
        keys = " and ".join(k for k, on in (("column_offset", len(wanted) > len(aligned["labels"] if aligned else ())), ("align_column", aligned)) if on)
        warnings.append(f"{keys}: the moved part goes past an end that a preference places (the west end, or a "
                        "helix end's side)")
    return dict(out, crowded=new) if new else out


def turn_and_move(band, g, opts, warnings):
    """move_out, and where turning a `switch_side` switch leaves more faults than the drawing without the preferences
    has, again with each turned part 1 to sides.MAX_FURTHER rows further out: the drawing with the fewest faults is
    kept, the nearest on a tie. One that puts more ends out of place, or more new faults between two tracks that did
    not move, is not taken. Not every fault can be cleared this way; those left are reported."""
    named = sides.resolve(band["nodes"], opts)
    parts = sides.parts_to_turn(band["R"], band["nodes"], band["strands"], named, [])[0]
    if not parts:
        return move_out(band, g, opts, warnings)[0]

    def tried(further):
        notes = []
        out, score = move_out(dict(band), g, opts, notes, further)
        return score, out, notes, further

    goal = len(faults(band)) + len(band["relaxed"]) + len(band.get("crowded", ()))
    best = tried((0,) * len(parts))
    for _ in range(2):              # twice: a part may find room only once another has moved
        was = best[0]
        for i in range(len(parts)):
            for k in range(1, sides.MAX_FURTHER + 1):
                if best[0][2] <= goal:
                    break
                try:
                    again = tried(best[3][:i] + (k,) + best[3][i + 1:])
                except SchematicError:      # these rows cannot take the preferences: the ones kept so far can
                    continue
                if again[0][2] < best[0][2] and again[0][0] <= best[0][0] and again[0][1] <= best[0][1]:
                    best = again
        if best[0][2] <= goal or best[0] == was:
            break
    _, out, notes, further = best
    warnings.extend(notes)
    for (_, _, hang), k in zip(parts, further):
        if k:
            warnings.append(f"switch_side: what hangs off switch {' and '.join(sorted(named[n][0] for n in hang))} is "
                            f"drawn {k} row{'s' if k > 1 else ''} further out than the nearest, for fewer faults")
    return out


def move_out(band, g, opts, warnings, further=()):
    """(drawing, score): the finished drawing with each `switch_side` switch's diverging side put where it is asked for
    (sides.apply, which takes `further`), then each `row_offset` switch and what hangs off it moved out
    (offsets.apply). Only the columns are placed again: the orientation and the rows are the ones the search chose, so a
    fault the move makes stays on the band and is reported. They are placed three times: under the column rules the
    search settled with, from no rules, and with every node that neither preference moved held at its column distances
    from the others (hold_still). The drawing with fewer ends out of place, then fewer new faults between two tracks
    that did not move, then fewer faults, is kept (the first on a tie); those three counts are the score, None when
    nothing moved. What `faults` does not count and the drawing made without the keys does not have (crowded) counts as
    a fault here, and is left on the band as "crowded" for the report. SwitchSideError or RowOffsetError when the
    drawing cannot take the preference."""
    order, enclosed, ev, notes, relaxed, rules_kept, rules_refused = band.pop("placing")
    before = band.pop("crowded_before", None)       # set by mirror_parts: what the drawing without any key has
    nodes, strands = band["nodes"], band["strands"]
    wanted = offsets.resolve(nodes, opts)
    turned = sides.resolve(nodes, opts)
    if not wanted and not turned:
        return band, None
    R, nodes, away = sides.apply(band["R"], nodes, strands, turned, warnings, further)
    if R is band["R"] and not wanted:       # every switch is on the side asked for already
        return band, None
    R, out_too = offsets.apply(R, nodes, strands, wanted)
    away = away | out_too
    known = faults_outside(faults(band), strands, away)
    crowd = before if before is not None else {pair_of(f) for f in crowded(band, order)}

    def score(t):
        found = faults(t) + t.get("crowded", [])
        return (end_violations(nodes, t["x"], g, opts), len(faults_outside(found, strands, away) - known),
                len(found) + len(t["relaxed"]))

    # one round only for the held start: the rules that clear a fault of the moved part push the held tracks about again
    starts = ((rules_kept, rules_refused, 12), ((), (), 12), (hold_still(band["x"], away), (), 1))
    tries, failed = placements(dict(band, nodes=nodes, R=R), (order, enclosed, ev, notes, relaxed), starts, opts, crowd)
    if not tries:
        named = " and ".join([f"switch_side for switch {label}" for label, _ in turned.values()]
                             + [f"row_offset for switch {label}" for _, label, _, _ in wanted])
        error = offsets.RowOffsetError if wanted else sides.SwitchSideError
        raise error(f"{named}: with the part moved {'out ' if wanted else ''}the columns cannot be placed: "
                    f"{failed}") from failed
    out = min((t for t, _, _ in tries), key=score)
    if end_violations(nodes, out["x"], g, opts) > end_violations(nodes, band["x"], g, opts):
        keys = " and ".join(k for k, on in (("switch_side", turned), ("row_offset", wanted)) if on)
        warnings.append(f"{keys}: the moved part goes past an end that a preference places (the west end, or a "
                        "helix end's side)")
    return out, score(out)


def placements(band, placing, starts, opts, crowd, folds=False, quick=False):
    """([(drawing, its column rules, those refused)], why the last start that failed did): the columns of `band`, whose
    nodes, strands and rows are final, placed from each of `starts`, (column rules, rules refused, rounds). `placing`:
    (order, enclosed, ev, notes, relaxed) as the search left them. `crowd`: the crowded pairs that are not new. `folds`:
    also slide a turnback clear of what it cuts (fold_rules), in every round and in FOLD_ROUNDS more, and a rule found
    on the way never pushes out one that holds. `quick`: as columns.place takes it."""
    order, enclosed, ev, notes, relaxed = placing
    nodes, strands, R = band["nodes"], band["strands"], band["R"]
    tries, failed = [], None
    rel = list(notes) if relaxed else None
    base = rules_of_rows(nodes, strands, R, enclosed, opts, rel), rel       # the same for every start and round

    def placed(xcons, refused, rounds):
        used = set()
        for i in range(rounds + (FOLD_ROUNDS if folds else 0)):
            x, need, rel, xcons = hold_columns(nodes, strands, R, enclosed, opts, xcons, refused, None,
                                               used if folds else (), quick, base)
            out = {k: v for k, v in band.items() if k != "crowded"}
            out.update(x=x, need=need, relaxed=list(rel or []))
            used = set(xcons)
            found = faults(out)
            more = fold_rules(out, ev, found) if folds else set()
            if not folds or i < rounds - 1:
                more |= slope_rules(out, ev, found) | column_holds(out, order, ev, set())[1]
            more -= xcons | refused
            if not more:
                break
            xcons |= more
        new = [f for f in crowded(out, order, found) if pair_of(f) not in crowd]
        return (dict(out, crowded=new) if new else out), used, refused

    for kept, refused, rounds in starts:
        try:
            tries.append(placed(set(kept), set(refused), rounds))
        except Unsettled as e:
            failed = e
    return tries, failed


FOLD_ROUNDS = 6         # how many more times a turnback of a mirrored drawing may slide clear of one more track


def fold_rules(band, ev, found_):
    """Where a turnback cuts through a track, keep the track on the side of it that its two runs lie; where it meets
    another turnback the same way round, keep the one between the other's runs inside it. Where a track that is
    all slope cuts through one that ends before it arrives, keep it clear of that end (slope_rules reads such a slope
    only as leaving its first switch). `found_`: the band's faults."""
    nodes, strands, drawn = band["nodes"], band["strands"], paths(band)
    found = set()
    rows = lambda t: sorted(band["R"]["srow"][s] for s in (*nodes[t]["ins"].values(), *nodes[t]["outs"].values()))
    for _, k1, _, k2, _ in found_:
        for t, k in ((k1, k2), (k2, k1)):
            if t in strands:
                (u, v), end = (strands[t][w][0] for w in ("src", "dst")), strands[k]["dst"][0] if k in strands else None
                if end not in (None, u, v) and len(drawn[t]) == 2 and drawn[t][0][1] != drawn[t][1][1] and \
                        ev[u] < ev[end] < ev[v]:
                    found.add((end, v, abs(drawn[t][0][1] - drawn[t][1][1])))
                continue
            if k not in strands:
                (a, b), (c, d) = rows(t), rows(k)
                if nodes[t]["kind"] == nodes[k]["kind"] and a <= c and d <= b and (a, b) != (c, d):     # k is inside t
                    found.add((k, t, 1) if nodes[t]["kind"] == "turnR" else (t, k, 1))
                continue
            u, v = strands[k]["src"][0], strands[k]["dst"][0]
            if nodes[t]["kind"] == "turnR" and v != t:
                found.add((v, t, 4 if nodes[v].get("sub") == "helix" else 1))      # room for the helix box, as in place
            elif nodes[t]["kind"] == "turnL" and u != t:
                found.add((t, u, 4 if nodes[u].get("sub") == "helix" else 1))
    return found


def mirror_parts(band, g, opts, warnings):
    """The finished drawing with the part beyond each `mirror` switch's leg turned west for east (mirror_one), one key
    after the other. The band has "crowded_before" for move_out when a key was applied."""
    wanted = mirror.resolve(g, opts)
    if not wanted:
        return band
    crowd, kept = {pair_of(f) for f in crowded(band, band["placing"][0])}, wanted_turnbacks(g, opts)
    for label, part, border in wanted:
        mirror.check_border(band, label, border, opts, kept)
        band, g = mirror_one(band, g, label, part, border, opts, warnings, crowd)
    return dict(band, crowded_before=crowd)


def mirror_one(band, g, label, part, border, opts, warnings, crowd):
    """(drawing, graph) with one part mirrored (mirror.flipped), on the rows (mirror.rows_to_try) and columns that leave
    the fewest faults. Each arrangement is judged first on its least columns, which are quick to place; the first, the
    nearest first, that has no more faults and no more ends out of place than the drawing before, there and with the
    slack spread, is taken. When there is none, the FULL_TRIES best are spread too, and the one with fewer new faults
    between two tracks that did not move, then fewer faults, then fewer ends out of place, is kept, the nearest on a tie
    (ends come last here, unlike in move_out: an end in the part belongs on the other side now). The search also stops
    at a drawing that none can beat: no faults, and no more ends out of place than the mirroring itself puts there
    (ends_put_out). When the drawing kept has more faults than before and not every arrangement was tried, the log says
    so. MirrorError when no columns can be placed."""
    order, enclosed, _, notes, relaxed, rules_kept, rules_refused = band["placing"]
    g, nodes, strands, away = mirror.flipped(band, g, label, part, border)
    ev = mirror.left_to_right(nodes, strands, band["x"], part, border)
    order = [k for k in order if k in strands] + sorted(k for k in strands if k not in band["strands"])
    tail = mirror.tail_of(g, part, border)
    inside, behind = (of | {t for t, d in band["nodes"].items() if d["kind"].startswith("turn") and t in nodes
                            and mirror.next_to(band, t) <= of} for of in (part, tail))       # with their own turnbacks
    room = lambda n: 4 if nodes[n].get("sub") == "helix" else 1
    facing = {(t, n, room(n)) for t, ids in enclosed.items() if t in inside for s in ids if s in strands
              for n in (strands[s]["src"][0],) if n in inside}       # what a turnback of the part held on its other side
    enclosed = {t: [s for s in ids if s in strands and s not in away] for t, ids in enclosed.items()
                if t in nodes and t not in away}
    kept, refused = ({r for r in mirror.reflected(rules_, inside) if r[0] in nodes and r[1] in nodes}
                     for rules_ in (rules_kept, rules_refused))
    held = hold_still(band["x"], inside | behind | (set(band["nodes"]) - set(nodes))) | facing
    held |= hold_still({n: band["x"][n] for n in behind}, set())
    starts = ((held | hold_still({n: -band["x"][n] for n in inside}, set()), (), 1), (held, (), 1),
              (kept | facing, refused, 12), (facing, (), 12))
    away |= tail | {k for k, s in strands.items() if {s["src"][0], s["dst"][0]} & tail}
    known = faults_outside(faults(band), strands, away)
    was = end_violations(band["nodes"], band["x"], g, opts)
    goal = len(faults(band)) + len(band["relaxed"]) + len(band.get("crowded", ()))
    placing = (order, enclosed, ev, notes, relaxed)
    base = dict(band, nodes=nodes, strands=strands, turnbacks={s["edge"] for sid, s in strands.items() if sid != s["edge"]})
    failed = "no rows let each switch at its ends keep its level leg and its side"

    def tried(R, start, quick):
        """(score, drawing, its column rules, those refused), or None when the columns cannot be placed."""
        nonlocal failed
        got, why = placements(dict(base, R=R), placing, (start,), opts, crowd, folds=True, quick=quick)
        failed = why or failed
        for out, used, no in got:
            found = faults(out) + out.get("crowded", [])
            return (len(faults_outside(found, strands, away) - known), len(found) + len(out["relaxed"]),
                    end_violations(nodes, out["x"], g, opts)), out, used, no

    def clean(score):
        return not score[0] and score[1] <= goal and score[2] <= was

    rows, places = mirror.rows_to_try(band, strands, part, border, tail)
    ideal = (0, 0, ends_put_out(nodes, strands, g, opts))

    def first_or_best():
        quick, full = [], []
        for R, start in itertools.product(rows, starts):
            got = tried(R, start, True)
            if got and got[0] == ideal > (0, 0, was) and all(q[0] != ideal for q in quick):
                best = tried(R, (got[2], got[3], 1), False)     # the first of the best, so also first to be drawn below
                if best and best[0] == ideal:
                    return best
            if got and clean(got[0]):
                full += [t for t in (tried(R, (got[2], got[3], 1), False),) if t]
                if full and clean(full[-1][0]):
                    return full[-1]
            elif got:
                quick.append((got[0], len(quick), R, (got[2], got[3], 1)))
        for _, _, R, start in sorted(quick, key=lambda q: q[:2])[:FULL_TRIES]:
            full += [t for t in (tried(R, start, False),) if t]
        return min(full, key=lambda t: t[0], default=None)

    best = first_or_best()
    if best is None:
        raise mirror.MirrorError(f"mirror for switch {label}: the mirrored part cannot be placed: {failed}")
    score, out, used, no = best
    if (score[0] or score[1] > goal) and len(rows) < places:
        warnings.append(f"mirror: the part beyond switch {label} was tried on the nearest {len(rows)} of {places} "
                        "arrangements of rows, the limit for a band of this size, and each leaves a new fault; one not "
                        "tried may leave fewer")
    if score[2] > was:
        warnings.append(f"mirror: what lies beyond switch {label} goes past an end that a preference places (the west "
                        "end, or a helix end's side)")
    return dict(out, placing=(*placing, used, no)), g


FULL_TRIES = 8          # how many arrangements of a mirrored part that all have faults are drawn in full to compare


def ends_put_out(nodes, strands, g, opts):
    """How many of the violations that end_violations counts no columns can put right, at least: the declared west end's
    track runs rightward to it, and then another track end that it is reached from lies further left."""
    west = west_end_node(g, opts)
    if west not in nodes or not nodes[west]["ins"]:
        return 0
    seen, todo = {west}, [west]
    while todo:
        for sid in nodes[todo.pop()]["ins"].values():
            n = strands[sid]["src"][0]
            if n not in seen:
                seen.add(n)
                todo.append(n)
    return 1 + any(nodes[n]["kind"] == "end" for n in seen - {west})


def hold_still(x, away):
    """Column rules (as columns.place takes them) that keep every node of `x` not in `away` at its column distances
    from the others: each and the next one along, held both ways."""
    still = sorted((n for n in x if n not in away), key=lambda n: (x[n], n))
    return {rule for a, b in zip(still, still[1:]) for rule in ((a, b, x[b] - x[a]), (b, a, x[a] - x[b]))}


def pair_of(f):
    """A fault without its place: (kind, id, id)."""
    return f[0], f[1], f[3]


def faults_outside(found, strands, away):
    """Those of the faults `found` between two tracks (or turnbacks) that neither are in `away` (ids of nodes and
    strands) nor touch a node of it: {(kind, id, id)}."""
    def outside(k):
        return away.isdisjoint((k, strands[k]["src"][0], strands[k]["dst"][0]) if k in strands else (k,))

    return {pair_of(f) for f in found if outside(f[1]) and outside(f[3])}


def crowded(band, order, known=None):
    """What `faults` does not count, in its form: two tracks that meet end to end at one point though they do not join
    there, and two runs on one row without the room a connector's circle takes. The column rules that keep runs
    apart (column_holds) are not all in force after a move, so a moved drawing may have a new one. An ordinary drawing
    can have one too (two ends at one point, say): that is not reported, and move_out counts only new ones. A pair
    that `faults` lists is left out. `known`: that list, when the caller has it."""
    nodes, strands, R, x, need = (band[k] for k in ("nodes", "strands", "R", "x", "need"))
    seen = {frozenset(pair_of(f)[1:]) for f in (faults(band) if known is None else known)}
    ends = {k: (s["src"][0], s["dst"][0]) for k, s in strands.items()}
    at = collections.defaultdict(list)
    for n in sorted(R["nrow"]):
        at[x[n], R["nrow"][n]].append(n)
    found = []
    for p, here in sorted(at.items()):
        for n, m in itertools.combinations(here, 2):
            pairs = [(k1, k2) for k1 in sorted(strands) for k2 in sorted(strands)
                     if n in ends[k1] and m in ends[k2] and k1 != k2]
            if pairs and not any(frozenset(q) in seen for q in pairs):
                found.append(("meet at one point", *(v for k in sorted(pairs[0]) for v in (k, (p, p)))))
    seen |= {frozenset(pair_of(f)[1:]) for f in found}
    sp = spans(nodes, strands, R, x, need)
    for pair in sorted(map(sorted, overlaps(nodes, strands, R, x, need, order))):
        if frozenset(pair) not in seen:
            p = (max(sp[k][0] for k in pair), R["srow"][pair[0]])
            found.append(("no room for a connector", *(v for k in pair for v in (k, (p, p)))))
    return found


def hold_columns(nodes, strands, R, enclosed, opts, xcons, refused, rel, sure=(), quick=False, base=None):
    """columns.place for the rows `R` under the column rules `xcons`; `rel` is None, or the relaxed pass's notes so far.
    Returns (x, need, notes, the rules kept); the rules that cannot hold are added to `refused`,
    those in `sure` (known to hold together) never. `quick`: as columns.place takes it. `base`: (rules_of_rows' result,
    the notes with those it made), when the caller has them; `rel` is not read then."""
    if base is None:
        notes = None if rel is None else list(rel)
        base = rules_of_rows(nodes, strands, R, enclosed, opts, notes), notes
    of_rows, notes = base
    sure = xcons & set(sure)
    kept, least = hold_most(nodes, of_rows[0], sure, sorted(xcons - sure))
    refused |= xcons - kept             # a clearance rule that cannot hold with the new rows: keep the ones that can
    x, need = place(nodes, strands, R, enclosed, opts, kept, quick=quick, held=(of_rows, least))
    return x, need, notes, kept


def column_holds(band, order, ev, known):
    """(clash, apart): the runs that overlap on a row (not in `known`), split into those only rows can part and the
    column rules that slide a stub along its row."""
    nodes, strands, R, x, need = (band[k] for k in ("nodes", "strands", "R", "x", "need"))
    clash, apart = set(), set()
    for a, b in overlaps(nodes, strands, R, x, need, order) - known:
        (sa, da), (sb, db) = ((strands[k]["src"][0], strands[k]["dst"][0]) for k in (a, b))
        stub = lambda p, q: nodes[p]["kind"] == "end" or nodes[q]["kind"] == "end"
        gap = lambda p, q: 1 + sum(nodes[t].get("sub") in ("link", "helix") for t in (p, q))    # room for the circles
        if ev[da] < ev[sb] and stub(da, sb):    # a ends before b starts and one is a stub: slide it along the row
            apart.add((da, sb, gap(da, sb)))
        elif ev[db] < ev[sa] and stub(db, sa):
            apart.add((db, sa, gap(db, sa)))
        else:
            clash.add((a, b))
    return clash, apart


def west_end_node(g, opts):
    """The track end named by the level's declared west end (`left_end`), or None."""
    name = opts.get("left_end")
    if not name:
        return None
    for e in g["edges"]:
        if name in e["names"]:
            for n in (e["u"], e["v"]):
                if g["nodes"][n]["kind"] == "end":
                    return n
    return None


def end_violations(nodes, pos, g, opts):
    """Layer 1 facts about the ends of a band that a drawing must keep: the declared west end is the leftmost track
    end and its track runs leftward from its switch, and a helix end marked east is right of centre, one marked west left of it. `pos` is the column (or x) of
    every node. Returns how many are broken; the orientation is chosen so that none is, before faults decide."""
    mid = (min(pos.values()) + max(pos.values())) / 2
    bad = 0
    west = west_end_node(g, opts)
    if west is not None and west in pos:
        ends = [pos[n] for n, d in nodes.items() if d["kind"] == "end" and n in pos]
        if pos[west] > mid or pos[west] > min(ends):        # the declared west end is the leftmost track end
            bad += 1
        if nodes[west]["ins"]:                              # and its track runs leftward from its switch
            bad += 1
    for n, d in nodes.items():
        if d["kind"] == "end" and d.get("side") and n in pos:
            if (d["side"] == "east") != (pos[n] > mid) and pos[n] != mid:
                bad += 1
    return bad


def mirrored(g, sig, T, opts):
    """The violations of the same fold drawn end for end: (nodes, columns, graph, options) for end_violations."""
    flipped = {n: -s_ for n, s_ in sig.items()}
    nodes, strands = build(g, flipped, T)
    return nodes, columns(nodes, strands), g, opts


def layout_one(g, sig, T, opts, warnings, relax=False, big=False):
    nodes, strands = build(g, sig, T)
    col = columns(nodes, strands)
    if end_violations(nodes, col, g, opts) and end_violations(*mirrored(g, sig, T, opts)) < end_violations(nodes, col, g, opts):
        sig = {n: -s_ for n, s_ in sig.items()}
        nodes, strands = build(g, sig, T)
        col = columns(nodes, strands)
    order, snaps, enclosed, free, ev = sweep(nodes, strands, col, warnings.append)
    rule_pins = rules.level_legs(nodes, strands, opts) if opts.get("rules", True) else {}

    def settle(span_filter):
        """Rows and columns, repeated until no two runs clash on a row. Returns (band, rows)."""
        rows = Rows(nodes, strands, snaps, free, opts.get("level_leg"), opts.get("keep_close", ()), rule_pins)
        rows.rule_weight = rules.setting(opts, "rule_weight")
        rows.restart_every_round = not big       # a big band: the other starts in the first round only
        rows.local = big                         # and a flip re-solves only the rows next to it
        rows.spans = span_filter
        xcons, refused = set(), set()
        for _ in range(12):
            R = rows.optimise()
            rel = [] if relax else None     # each relaxation made in this round, listed as a fault on the band
            if relax:
                R = relax_rows(R, nodes, strands, rel)
            notes = list(rel or [])         # what relax_rows alone noted, for move_out
            x, need, rel, xcons = hold_columns(nodes, strands, R, enclosed, opts, xcons, refused, rel)
            band = dict(nodes=nodes, strands=strands, R=R, x=x, need=need, turnbacks=T, relaxed=list(rel or []),
                        placing=(order, enclosed, ev, notes, relax, set(xcons), set(refused)))
            clash, apart = column_holds(band, order, ev, rows.extra)
            more = (slope_rules(band, ev) | apart) - xcons - refused
            if not clash and not more:
                break
            rows.extra |= clash
            xcons |= more
        return band, rows

    band, rows = settle(None)
    if opts.get("rule_rows", True):         # R7: second pass, keeping rows apart only for runs that overlap
        sp = spans(nodes, strands, band["R"], band["x"], band["need"])
        again, rows2 = settle(sp)
        if extent(again, rows2) < extent(band, rows):      # kept only when it draws no worse and uses less room
            band, rows = again, rows2
    if rows.dropped:
        warnings.append(f"{rows.dropped} above/below rules dropped where the layout is not flat")
    return band


def relax_rows(R, nodes, strands, relaxed):
    """The rows with each diagonal whose two ends are on one row made a level track; the others keep their slope but
    take a least span in columns, not an exact one (columns.place). Each change is noted in `relaxed`."""
    R = dict(R, srow=dict(R["srow"]), diag=set(R["diag"]))
    label = lambda n: node_text(nodes, strands, n)
    for sid in sorted(R["diag"]):
        u, v = strands[sid]["src"][0], strands[sid]["dst"][0]
        named = f" ({strands[sid]['name']})" if strands[sid]["name"] else ""
        if R["nrow"][u] == R["nrow"][v]:
            R["diag"].discard(sid)
            R["srow"][sid] = R["nrow"][u]
            note = f"relaxed: the short track {label(u)} to {label(v)}{named} is drawn level, not as a diagonal"
        else:
            note = f"relaxed: the diagonal {label(u)} to {label(v)}{named} may span more columns than it has rows"
        if note not in relaxed:
            relaxed.append(note)
    return R


def extent(band, rows):
    """How good a drawing is, smaller being better: faults, dropped rules, rows used, then columns."""
    srow, x = band["R"]["srow"], band["x"]
    return (len(faults(band)), rows.dropped, max(srow.values()) - min(srow.values()), max(x.values()) - min(x.values()))


def slope_rules(band, ev, known=None):
    """Where a sloped leg cuts through another track, keep that track clear of the slope's columns. `known`: the band's
    faults, when the caller has them."""
    strands = band["strands"]
    found = set()
    drawn = paths(band)
    for _, k1, s1, k2, s2 in faults(band) if known is None else known:
        for (ka, (a, b)), kb in (((k1, s1), k2), ((k2, s2), k1)):
            if ka not in strands or kb not in strands or a[0] == b[0] or a[1] == b[1]:
                continue
            pts = drawn[ka]
            src, dst = strands[ka]["src"][0], strands[ka]["dst"][0]
            k = int(round(abs(b[1] - a[1])))
            bs, bd = strands[kb]["src"][0], strands[kb]["dst"][0]
            if (a, b) == (pts[0], pts[1]):          # slope leaves switch src
                n, before, after = src, 0, k
            elif (a, b) == (pts[-2], pts[-1]):      # slope arrives at switch dst
                n, before, after = dst, k, 0
            else:
                continue
            if ev[bd] < ev[n] and bd != n:
                found.add((bd, n, before))
            elif ev[bs] > ev[n] and bs != n:
                found.add((n, bs, after))
    return found


def paths(band):
    """Every drawn line in grid units: id -> list of (column, row)."""
    nodes, strands, R, x, need = (band[k] for k in ("nodes", "strands", "R", "x", "need"))
    srow, nrow, diag = R["srow"], R["nrow"], R["diag"]
    out, turns = {}, collections.defaultdict(list)
    for sid, s in strands.items():
        u, v = s["src"][0], s["dst"][0]
        if sid in diag:
            out[sid] = [(x[u], nrow[u]), (x[v], nrow[v])]
            continue
        su, sv, _ = need[sid]
        r = srow[sid]
        pts = [(x[u], nrow[u])] if u in nrow else []
        pts += [(x[u] + su, r), (x[v] - sv, r)]
        if v in nrow:
            pts.append((x[v], nrow[v]))
        out[sid] = dedupe(pts)
        for t in (u, v):
            if nodes[t]["kind"].startswith("turn"):
                turns[t].append(r)
    for t, rs in turns.items():
        r1, r2 = sorted(rs)
        k = min(1.0, r2 - r1) / 2
        dx = -k if nodes[t]["kind"] == "turnR" else k
        out[t] = [(x[t], r1), (x[t] - dx, r1 + k), (x[t] - dx, r2 - k), (x[t], r2)]
    return out


def near_pairs(segs):
    """The pairs of places in `segs` (id, point, point) whose segments come near enough to touch, in the order
    itertools.combinations gives them."""
    near = 0.01             # far more than the rounding `faults` allows for, far less than half a row
    box = [(min(a[0], b[0]), max(a[0], b[0]) + near, min(a[1], b[1]), max(a[1], b[1]) + near) for _, a, b in segs]
    out, open_ = [], []
    for j in sorted(range(len(segs)), key=lambda k: box[k][0]):
        left, _, top, bottom = box[j]
        open_ = [i for i in open_ if box[i][1] >= left]
        out += [(i, j) if i < j else (j, i) for i in open_ if box[i][2] <= bottom and top <= box[i][3]]
        open_.append(j)
    return sorted(out)


def faults(band):
    """Lines that lie on top of each other or cross: (kind, id, segment, id, segment)."""
    strands = band["strands"]
    P = paths(band)

    def ends(k):
        return {strands[k]["src"][0], strands[k]["dst"][0]} if k in strands else {k}

    segs = [(k, a, b) for k, pts in P.items() for a, b in zip(pts, pts[1:]) if a != b]
    found = []
    for i, j in near_pairs(segs):
        (k1, a, b), (k2, c, d) = segs[i], segs[j]
        if k1 == k2 or (k1 not in strands and k2 in strands and k1 in ends(k2)) or \
                (k2 not in strands and k1 in strands and k2 in ends(k1)):
            continue
        d1, d2 = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
        den = d1[0] * d2[1] - d1[1] * d2[0]
        w = (c[0] - a[0], c[1] - a[1])
        if abs(den) < 1e-9:
            if abs(w[0] * d1[1] - w[1] * d1[0]) > 1e-9:
                continue
            L = d1[0] ** 2 + d1[1] ** 2
            t0, t1 = sorted(((p[0] - a[0]) * d1[0] + (p[1] - a[1]) * d1[1]) / L for p in (c, d))
            if min(t1, 1) - max(t0, 0) > 1e-6:
                found.append(("on top of each other", k1, (a, b), k2, (c, d)))
            continue
        t = (w[0] * d2[1] - w[1] * d2[0]) / den
        u = (w[0] * d1[1] - w[1] * d1[0]) / den
        if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
            at_end = (t < 1e-6 or t > 1 - 1e-6) and (u < 1e-6 or u > 1 - 1e-6)
            if at_end and ends(k1) & ends(k2):
                continue
            found.append(("cross", k1, (a, b), k2, (c, d)))
    return found


def check(band):
    """The drawing's faults as text, with what was relaxed, what a layer 3 move (`row_offset`, say) left
    too close (crowded) and the switches that `align_column` could not draw in line on the page (align.on_page)."""
    nodes, strands = band["nodes"], band["strands"]

    def name(k):
        if k not in strands:
            return "turnback"
        s = strands[k]
        return (s["name"] or "track") + " " + "-".join(nodes[n].get("label") or "end" for n in (s["src"][0], s["dst"][0]))

    return sorted(band.get("relaxed", ())) + sorted(band.get("unaligned", ())) + sorted({f"{kind}: {name(k1)} and {name(k2)} near column {a[0]:.0f}, row {a[1]:.0f}"
                   for kind, k1, (a, _), k2, _ in faults(band) + band.get("crowded", [])})


