"""Columns: every track gets room for its name; spare length goes to the long tracks."""
import collections
import itertools
import math

from . import rules
from .core import JUNCTION, SchematicError, descend, dx_tracks, shown_name  # noqa: F401



def name_cells(name, opts):
    return 0 if not name else math.ceil((len(name) * opts["name_px"] * 0.62 + 10) / opts["cell"])


class Unsettled(Exception):
    pass


def node_text(nodes, strands, n):
    """A node as a note may call it: its label; else a track end by the track it closes, a turnback by the switches
    its two runs leave; else its kind."""
    d = nodes[n]
    if d.get("label"):
        return d["label"]
    sids = list(d["ins"].values()) + list(d["outs"].values())
    far = sorted(nodes[o].get("label") or "" for sid in sids for o in (strands[sid]["src"][0], strands[sid]["dst"][0]) if o != n)
    far = [f for f in far if f]
    if d["kind"].startswith("turn"):
        return "the turnback at " + " and ".join(dict.fromkeys(far)) if far else f"a turnback ({n})"
    if d["kind"] == "end":
        names = [strands[sid]["name"] for sid in sids if strands[sid]["name"]]
        return f"the end of {names[0]}" if names else ("the end beside " + far[0] if far else f"a track end ({n})")
    return f"{d['kind']} {n}"


def refs(nodes, n):
    """What a hint may call a junction: its plan part number, its label, and its label without a move star."""
    d = nodes[n]
    return {d.get("alias"), d.get("label"), (d.get("label") or "").rstrip("*")} - {None, ""}


def hint_tracks(hint, n_fixed):
    """The track names a run hint lists after its fixed fields (none: any track between the two switches). The object
    that picks a leg in a hint for a track to a bumper is no name."""
    return {str(t).upper() for t in hint[n_fixed:] if not isinstance(t, dict)}


def strand_names(s):
    """A strand's names as a hint may list them: each of a joined "A / B" name too."""
    full = (s["name"] or "").upper()
    return {full} | set(full.split(" / ")) if full else set()


BUMPER = "bumper"       # in a run hint, in place of a switch: the track end of a track from the other switch
RUN_HINTS = {"min_cells": 3, "shorten": 2}      # the run hints, and how many fixed fields each starts with


def at_bumper(nodes, n):
    """Whether node `n` is a track end drawn as a bumper: not a helix, a connector or a cut end."""
    return nodes[n]["kind"] == "end" and nodes[n].get("sub") in (None, BUMPER)


def bumper_hint(kind, hint):
    """The switch of a run hint for a track from it to a bumper, ["20", "bumper"]; None for any other hint."""
    a, b = str(hint[0]), str(hint[1])
    if kind not in RUN_HINTS or (a == BUMPER) == (b == BUMPER):
        return None
    return b if a == BUMPER else a


def hint_leg(hint):
    """The leg a run hint for a track to a bumper picks, ["20", "bumper", {"leg": "B"}]; None when it picks none."""
    return next((t["leg"] for t in hint[2:] if isinstance(t, dict)), None)


def mark_relabelled(nodes, opts):
    """Mark each junction whose plan part number is now the drawn label of another one of `nodes` (an input's whole
    graph): a run hint for a track to a bumper with that number means the other one."""
    if any(bumper_hint(kind, h) for kind in RUN_HINTS for h in opts.get(kind) or ()):
        drawn = {n: drawn_labels(d) for n, d in nodes.items() if d["kind"] in JUNCTION}
        for n in drawn:
            if any(nodes[n].get("alias") in labels for m, labels in drawn.items() if m != n):
                nodes[n]["relabelled"] = True


def drawn_labels(d):
    """A junction's label, with and without a move star."""
    return {d.get("label"), (d.get("label") or "").rstrip("*")} - {None, ""}


def hint_switch(nodes, n, switch):
    """Whether `switch`, of a hint for a track to a bumper, names junction `n`: its label, or its plan part number when
    no junction of the input is drawn with that label (mark_relabelled)."""
    d = nodes[n]
    return d["kind"] in JUNCTION and (switch in drawn_labels(d) or d.get("alias") == switch and not d.get("relabelled"))


def bumper_leg(s, nodes, switch):
    """(junction, its leg) that strand `s` runs from to a bumper, when `switch` names that junction; else None."""
    for (n, leg), (o, _) in ((s["src"], s["dst"]), (s["dst"], s["src"])):
        if at_bumper(nodes, o) and hint_switch(nodes, n, switch):
            return n, leg
    return None


def to_bumper(sid, s, nodes, opts):
    """The bumper of strand `sid` when a `shorten` hint names it as a track to one, else None."""
    if any(bumper_hint("shorten", h) and hint_applies("shorten", h, sid, s, nodes) for h in opts.get("shorten") or ()):
        return next((n for n in (s["src"][0], s["dst"][0]) if at_bumper(nodes, n)), None)
    return None


def check_shorten(opts, where):
    """Stop, before any layout, on a `shorten` that is not a list of [switch, switch or "bumper", track names], with
    {"leg": "B"} among the names of one to a bumper. `where` is the input's name, for the message."""
    hints = opts.get("shorten")
    if hints is None or hints == {}:
        return
    form = '[switch, switch] or [switch, "bumper"], then the names of the tracks it is for'
    text = lambda v: isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip()
    if not isinstance(hints, (list, tuple)):
        raise SchematicError(f"{where}: shorten must be a list of hints, each {form}, not {hints!r}")
    for hint in hints:
        if not isinstance(hint, (list, tuple)) or len(hint) < 2 or \
                not all(text(v) or i > 1 and isinstance(v, dict) for i, v in enumerate(hint)):
            raise SchematicError(f"{where}: shorten {hint!r}: a hint is {form}")
        legs = [v for v in hint if isinstance(v, dict)]
        if legs and not bumper_hint("shorten", hint):
            raise SchematicError(f"{where}: shorten {hint!r}: only a hint with \"bumper\" picks a leg; between two switches "
                                 "list the tracks by name")
        if len(legs) > 1 or any(set(v) != {"leg"} or v["leg"] not in ("A", "B", "C", "D") for v in legs):
            raise SchematicError(f"{where}: shorten {hint!r}: a leg is picked once, as {{\"leg\": \"B\"}}, A to D (A points, "
                                 "B straight, C diverging)")
        if str(hint[0]) == str(hint[1]) == BUMPER:
            raise SchematicError(f"{where}: shorten {hint!r} names no switch: give the one the track to the bumper leaves")


def check_min_cells(opts, where):
    """Stop, before any layout, on a `min_cells` hint for a track to a bumper, [switch, "bumper", columns], or one that
    picks a leg, that is not written so. Hints between two switches are read as they always were."""
    for hint in opts.get("min_cells") or ():
        if not isinstance(hint, (list, tuple)) or len(hint) < 2:
            continue
        legs, ends = [v for v in hint if isinstance(v, dict)], (str(hint[0]), str(hint[1]))
        if BUMPER not in ends and not legs:
            continue
        said = f"{where}: min_cells {list(hint)!r}"
        if ends == (BUMPER, BUMPER):
            raise SchematicError(f"{said} names no switch: give the one the track to the bumper leaves")
        if BUMPER not in ends:
            raise SchematicError(f"{said}: only a hint with \"bumper\" picks a leg; between two switches list the tracks by name")
        n = hint[2] if len(hint) > 2 else None
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise SchematicError(f"{said}: the third field is the number of columns, 1 or more, as [switch, \"bumper\", 5]")
        if len(legs) > 1 or any(set(v) != {"leg"} or v["leg"] not in ("A", "B", "C", "D") for v in legs):
            raise SchematicError(f"{said}: a leg is picked once, as {{\"leg\": \"B\"}}, A to D (A points, B straight, C diverging)")


def hint_applies(kind, hint, sid, s, nodes):
    """Whether a `min_cells` or `shorten` hint reaches this strand; the layout and the check both use this."""
    a, b = str(hint[0]), str(hint[1])
    names = hint_tracks(hint, RUN_HINTS[kind])
    if names and not names & strand_names(s):
        return False
    u, v = s["src"][0], s["dst"][0]
    if switch := bumper_hint(kind, hint):
        found = bumper_leg(s, nodes, switch) if u in nodes and v in nodes else None
        return found is not None and hint_leg(hint) in (None, found[1])
    if kind == "shorten":
        ends_ = refs(nodes, u) | refs(nodes, v) if u in nodes and v in nodes else set()
        return a in ends_ and b in ends_
    e0, e1 = s["ends"]
    if not ((a in refs(nodes, e0) and b in refs(nodes, e1)) or (a in refs(nodes, e1) and b in refs(nodes, e0))):
        return False
    return "." not in sid or b in (refs(nodes, u) if u in nodes else set()) | (refs(nodes, v) if v in nodes else set())


def check_run_hints(bands, opts):
    """Once per input, over all its bands: a run hint must reach exactly the tracks it means. Stops on a hint
    that reaches nothing (a renamed or removed switch), on one without track names that reaches two tracks
    (parallel tracks, two stubs off one switch), and on a listed track it does not reach."""
    for kind, n_fixed in RUN_HINTS.items():
        for hint in opts.get(kind) or ():
            hit, names = {}, hint_tracks(hint, n_fixed)
            for band in bands:
                nodes = band["nodes"]
                for sid, s in band["strands"].items():
                    legs = [t for t in hint[n_fixed:] if isinstance(t, dict)]
                    if hint_applies(kind, [*hint[:n_fixed], *legs], sid, s, nodes):      # by its switches (and leg) alone
                        hit.setdefault(s["edge"], set()).update(strand_names(s) or {f'unnamed {s["cm"]:.0f} cm'})
            label = f"{kind} {list(hint)}"
            switch = bumper_hint(kind, hint)
            if not hit and switch:
                raise SchematicError(f"{label}: {no_bumper(bands, switch, hint_leg(hint))}")
            if not hit:
                raise SchematicError(f"{label} reaches no track; its switches may have been renamed or removed")
            found = set().union(*hit.values())
            if names - found:
                raise SchematicError(f"{label} lists {', '.join(sorted(names - found))}, which it does not reach"
                                     + (f" (only a track from switch {switch} to a bumper{', leg ' + hint_leg(hint) if hint_leg(hint) else ''})"
                                        if switch else ""))
            if not names and len(hit) > 1:
                if switch:
                    after = "the columns" if kind == "min_cells" else '"bumper"'
                    raise SchematicError(f"{label} reaches {len(hit)} tracks ({'; '.join(bumper_tracks(bands, switch))}); list "
                                         f"the ones it is for after {after}, or pick one by its leg, as {{\"leg\": \"B\"}}")
                raise SchematicError(f"{label} reaches {len(hit)} tracks ({', '.join(sorted(min(v) for v in hit.values()))}); "
                                     "list the tracks it is for after the switches, or name a switch nearer the one you mean")


def idle_bumper_hints(band, opts):
    """A log line for each track that a `shorten` hint names as one to a bumper and that gets no more columns for its
    length than its name takes, so the hint cannot draw it shorter."""
    nodes, out = band["nodes"], []
    for sid, s in band["strands"].items():
        end = to_bumper(sid, s, nodes, opts)
        if end is None or min(4, int(s["cm"] // 120)) > max(1, name_cells(shown_name(s["name"], opts), opts)):
            continue
        n = s["src"][0] if s["dst"][0] == end else s["dst"][0]
        out.append(f"shorten: {s['name'] or 'the track'} from switch {nodes[n].get('label') or n} to a bumper is no shorter "
                   "for it: " + ("its name needs the columns it has" if s["name"] else "it is short already"))
    return out


def bumper_tracks(bands, switch):
    """Each track from `switch` to a bumper as a message lists it: its leg, name and length, and the switch's plan part
    number where two switches share the label."""
    found = [(s, band["nodes"][at[0]], *at) for band in bands for s in band["strands"].values()
             for at in (bumper_leg(s, band["nodes"], switch),) if at]
    shared = len({n for _, _, n, _ in found}) > 1
    return sorted(f"leg {leg}{' of ' + (d.get('alias') or n) if shared else ''}: {s['name'] or 'unnamed'}, {s['cm']:.0f} cm"
                  for s, d, n, leg in found)


def no_bumper(bands, switch, leg=None):
    """Why a run hint for a track from `switch` (on `leg`) to a bumper reaches none, naming the switch and its
    other ends."""
    if tracks := bumper_tracks(bands, switch):
        return f"switch {switch} has no track to a bumper on leg {leg} (its tracks to a bumper: {'; '.join(tracks)})"
    known, others = False, set()
    for band in bands:
        nodes = band["nodes"]
        known = known or any(hint_switch(nodes, n, switch) for n in nodes)
        for s in band["strands"].values():
            u, v = s["src"][0], s["dst"][0]
            for n, o in ((u, v), (v, u)):
                if hint_switch(nodes, n, switch) and nodes[o]["kind"] == "end":
                    end = {"helix": "a helix", "link": "a connector"}.get(nodes[o].get("sub"), "a cut end")
                    others.add(f"{s['name'] or 'an unnamed track'} ends at {end}")
    if not known:
        return f"no switch {switch} is drawn on this input; it may have been renamed or removed"
    return f"switch {switch} has no track that ends at a bumper" + (f" ({', '.join(sorted(others))})" if others else "")


def points_on_straight(nodes, srow, nrow, end):
    """True when `end` (node, port) is the points (A) of a switch drawn with its straight leg (B) level."""
    n, port = end
    d = nodes[n]
    if d["kind"] != "switch" or port != "A":
        return False
    b = d["outs"].get("B") or d["ins"].get("B")
    return b in srow and srow[b] == nrow.get(n)


def run_cells(nodes, strands, R, sid, opts, ladder, long=True, spare=True):
    """(columns of the slope at its left end, of the slope at its right end, least columns in all, drawn tight) of strand
    `sid`, not a diagonal. `ladder`: rules.ladder_switches. `long`: a long track gets a level run that shows it as one;
    without it only the name, the slopes and the hints say how short the track may be. `spare`: a track to an end gets
    a column more than that; without it one to a plain bumper does not."""
    srow, nrow, s = R["srow"], R["nrow"], strands[sid]
    u, v = s["src"][0], s["dst"][0]
    su = abs(srow[sid] - nrow[u]) if u in nrow else 0
    sv = abs(srow[sid] - nrow[v]) if v in nrow else 0
    hints = [h_ for h_ in opts.get("shorten") or () if hint_applies("shorten", h_, sid, s, nodes)]    # owner's: draw short
    tight = bool(hints)
    h = max(name_cells(shown_name(s["name"], opts), opts), min(4, int(s["cm"] // 120)) if long and not tight else 0)
    if any(not bumper_hint("shorten", h_) for h_ in hints):     # to a bumper the name keeps its room: stubs side by side
        h = 0                                                   # have no other place for theirs
    for hint in opts.get("min_cells", ()):              # owner's hint: give this run at least so many cells
        if not bumper_hint("min_cells", hint) and hint_applies("min_cells", hint, sid, s, nodes):
            h = max(h, hint[2])
    h += opts.get("_room", {}).get(s["edge"], 0)     # R12: cells claimed by labels that found no free position
    if nodes[u]["kind"] == "end" or nodes[v]["kind"] == "end":
        marked = any(nodes[t].get("sub") not in (None, "bumper") for t in (u, v))   # a helix, a cut, an arrow
        h = max(h, 1) + (1 if spare or marked else 0)
        for hint in opts.get("min_cells", ()):          # to a bumper: the columns said are the whole level run
            if bumper_hint("min_cells", hint) and hint_applies("min_cells", hint, sid, s, nodes):
                h = max(h, hint[2])
    if (su or sv) and not ({u, v} & ladder) and (points_on_straight(nodes, srow, nrow, s["src"])
                                                or points_on_straight(nodes, srow, nrow, s["dst"])):
        h = max(h, 1)               # a track sloping into a switch's points runs level a cell first, so the points
        #                             stand in line with the straight leg drawn level beyond them (not a ladder's
        #                             link: its rungs step one cell each, R6)
    if nodes[u].get("sub") == "link" or nodes[v].get("sub") == "link":
        h, tight = 1, True          # a connector gets one short level cell, never more
    return su, sv, max(1, su + sv + h) + sum(nodes[t]["kind"] == "dx" for t in (u, v)), tight


def rules_of_rows(nodes, strands, R, enclosed, opts, relaxed=None):
    """(column rules, need, weight) that the rows `R` alone ask for. A rule (a, b, w) keeps b at least w columns right of
    a; `need` is {strand: (slope at its left end, at its right end, least columns)}; `weight` says how the slack is
    shared. `relaxed`: as `place` takes it."""
    nrow, diag = R["nrow"], R["diag"]
    ladder = set(rules.ladder_switches(nodes, opts, strands))
    cons, need, weight = [], {}, []
    for sid, s in strands.items():
        u, v = s["src"][0], s["dst"][0]
        if sid in diag:
            w = abs(nrow[u] - nrow[v])
            cons += [(u, v, w)] if relaxed is not None else [(u, v, w), (v, u, -w)]
            need[sid] = (0, 0, w)
            continue
        su, sv, w, tight = run_cells(nodes, strands, R, sid, opts, ladder)
        need[sid] = (su, sv, w)
        cons.append((u, v, w))
        cm = s["cm"] / (2 if "." in sid else 1)
        weight.append((u, v, 20.0 if tight else 100.0 / (cm + 25.0), w))  # long tracks take up the slack
    pairs = {(strands[sid]["dst"][0], t) for t, inside in enclosed.items() for sid in inside}
    for t, inside in enclosed.items():
        for sid in inside:
            n = strands[sid]["dst"][0]
            if relaxed is not None and (t, n) in pairs:     # each encloses the other: no column can hold both
                a, b = sorted((node_text(nodes, strands, t), node_text(nodes, strands, n)))
                note = f"relaxed: two turnbacks ({a} and {b}) enclose each other, so neither is drawn around the other"
                if note not in relaxed:
                    relaxed.append(note)
                continue
            cons.append((n, t, 4 if nodes[n].get("sub") == "helix" else 1))     # room for the helix box
    return cons, need, weight


def least_columns(nodes, cons):
    """{node: column}: the least columns from 0 that keep every rule of `cons`; Unsettled when they cannot all hold."""
    x = {n: 0 for n in nodes}
    for _ in range(4 * len(nodes) + 10):
        changed = False
        for u, v, w in cons:
            if x[v] < x[u] + w:
                x[v], changed = x[u] + w, True
        if not changed:
            return x
    raise Unsettled("columns: constraints do not settle")


def hold_most(nodes, cons, sure, rules_):
    """(the rules kept, the least columns under them): `cons` and the rules `sure`, which must all hold (Unsettled when
    not), then each of `rules_` in turn that can hold with those kept before it. Each rule moves only the nodes it
    pushes, so this costs little more than one `least_columns`, and gives the same as one call of it for each rule."""
    x = least_columns(nodes, [*cons, *sure])
    kept, fwd = set(sure), collections.defaultdict(list)
    for u, v, w in (*cons, *sure):
        fwd[u].append((v, w))
    for u, v, w in rules_:
        moved = pushed(x, fwd, u, v, w)
        if moved is not None:
            x.update(moved)
            fwd[u].append((v, w))
            kept.add((u, v, w))
    return kept, x


def pushed(x, fwd, u, v, w):
    """{node: column} of what moves when the rule (u, v, w) joins those of `fwd`, which `x` keeps; None when it cannot
    hold with them, which is so exactly when it ends up pushing its own `u`."""
    if x[v] >= x[u] + w:
        return {}
    if u == v:
        return None
    new, todo = {v: x[u] + w}, collections.deque([v])
    while todo:
        k = todo.popleft()
        for m, least in fwd[k]:
            if new.get(m, x[m]) < new[k] + least:
                if m == u:
                    return None
                new[m] = new[k] + least
                todo.append(m)
    return new


def place(nodes, strands, R, enclosed, opts, extra=(), relaxed=None, quick=False, held=None):
    """(column of every node, need). `extra`: column rules beside those of the rows (rules_of_rows).
    `relaxed`: None normally; a list when the first try did not settle, and then each diagonal's span is a least,
    not an exact count, and a turnback that is enclosed by the one it encloses is let go (each noted in the list).
    `quick`: do not spread the slack, but return the least columns, each track that starts at an end drawn up to its
    switch: right, and fast, but not good looking. `held`: (rules_of_rows' result, the least columns under it and
    `extra`) when the caller has them."""
    (cons, need, weight), x = held or (rules_of_rows(nodes, strands, R, enclosed, opts, relaxed), None)
    cons = [*cons, *extra]
    x = least_columns(nodes, cons) if x is None else dict(x)
    fwd, back = collections.defaultdict(list), collections.defaultdict(list)
    for u, v, w in cons:
        fwd[u].append((v, w))
        back[v].append((u, w))
    if quick:
        for n in sorted(nodes, key=lambda n: (-x[n], n)):
            if not back[n] and fwd[n]:
                x[n] = min(x[v] - w for v, w in fwd[n])
        return x, need

    def cost(xs):
        # spare length is shared in proportion to the real length of each track (squared stretch), and a
        # small plain term keeps the whole band compact
        return sum(w * (xs[v] - xs[u] - least) ** 2 + 0.02 * (xs[v] - xs[u]) for u, v, w, least in weight)

    # switches joined by short links (a yard ladder, a crossover) also move as one block, and so does
    # each part of such a group either side of any one of its links
    links = [(s["src"][0], s["dst"][0]) for s in strands.values()
             if s["cm"] < 60 and nodes[s["src"][0]]["kind"] in JUNCTION and nodes[s["dst"][0]]["kind"] in JUNCTION]

    def groups(pairs):
        root = {n: n for n in nodes}

        def top(n):
            while root[n] != n:
                root[n] = root[root[n]]
                n = root[n]
            return n

        for u, v in pairs:
            root[top(u)] = top(v)
        out = collections.defaultdict(list)
        for n in nodes:
            out[top(n)].append(n)
        return {tuple(sorted(g)) for g in out.values() if len(g) > 1}

    blocks = groups(links)
    for i in range(len(links)):
        blocks |= groups(links[:i] + links[i + 1:])
    hangers = collections.defaultdict(set)          # track ends and fold-backs travel with the switch they hang off
    for s in strands.values():
        u, v = s["src"][0], s["dst"][0]
        for a, b in ((u, v), (v, u)):
            if nodes[a]["kind"] not in JUNCTION and nodes[b]["kind"] in JUNCTION:
                hangers[b].add(a)
    blocks = sorted({tuple(sorted(set(b) | {h for n in b for h in hangers[n]})) for b in blocks})

    def push(xs, n, step):
        """The columns that change when node or block n moves one step, pushing what must stay apart: {node: x}."""
        new = {}
        todo = list(n) if isinstance(n, tuple) else [n]
        for m in todo:
            new[m] = xs[m] + step
        while todo:
            k = todo.pop()
            if step > 0:
                for v, w in fwd[k]:
                    if new.get(v, xs[v]) < new[k] + w:
                        new[v] = new[k] + w
                        todo.append(v)
            else:
                for u, w in back[k]:
                    if new.get(u, xs[u]) > new[k] - w:
                        new[u] = new[k] - w
                        todo.append(u)
        return new

    x, _ = descend_columns(x, sorted(nodes) + blocks, push, cost, weight)
    return x, need


SURE = 1e-6        # a change in cost worked out term by term is this close to the full sum's change, or closer


def descend_columns(start, items, push, cost, weight):
    """core.descend for columns, with each move priced first from the terms of the nodes it moves only.

    A move whose change in cost is clearly not a gain (not below -1e-9 by more than SURE) is dropped untried; any
    other is priced in full and kept on the same test as core.descend (`c < best - 1e-9`), so the same moves are
    kept in the same order and the result is the same. `push` returns only the nodes that move."""
    terms = collections.defaultdict(list)
    for t, (u, v, w, least) in enumerate(weight):
        terms[u].append(t)
        terms[v].append(t)

    def gain(xs, moved):
        """The change in cost, term by term; a term whose two ends move alike does not change."""
        change = 0.0
        for t in {t for m in moved for t in terms.get(m, ())}:
            u, v, w, least = weight[t]
            was = xs[v] - xs[u]
            d = moved.get(v, xs[v]) - moved.get(u, xs[u])
            if d != was:
                change += w * (d - least) ** 2 + 0.02 * d - w * (was - least) ** 2 - 0.02 * was
        return change

    cur, best = dict(start), cost(start)
    moves = [(it, step) for it in items for step in (1, -1)]
    i, idle = 0, 0          # stop once every move in a row is turned down, as rows.descend_rows does
    while moves and idle < len(moves):
        it, step = moves[i]
        i = (i + 1) % len(moves)
        idle += 1
        moved = push(cur, it, step)
        if gain(cur, moved) >= -1e-9 + SURE:
            continue
        new = dict(cur)
        new.update(moved)
        c = cost(new)
        if c < best - 1e-9:
            cur, best, idle = new, c, 0
    return cur, best


def spans(nodes, strands, R, x, need):
    """Each level run's extent along its row, in columns: {strand: (left, right)}. A connector circle takes a cell."""
    room = lambda n: 1 if nodes[n].get("sub") in ("link", "helix") else 0
    out = {}
    for sid, s in strands.items():
        if sid in R["diag"]:
            continue
        su, sv, _ = need[sid]
        out[sid] = (x[s["src"][0]] + su - room(s["src"][0]), x[s["dst"][0]] - sv + room(s["dst"][0]))
    return out


def overlaps(nodes, strands, R, x, need, order):
    """Pairs of runs on the same row whose extents overlap."""
    rank = {s: i for i, s in enumerate(order)}
    rows = collections.defaultdict(list)
    for sid, (a, b) in spans(nodes, strands, R, x, need).items():
        rows[R["srow"][sid]].append((sid, a, b))
    found = set()
    for runs in rows.values():
        for (s1, a1, b1), (s2, a2, b2) in itertools.combinations(runs, 2):
            if a1 < b2 and a2 < b1:
                found.add((s1, s2) if rank[s1] < rank[s2] else (s2, s1))
    return found
