"""Plan overrides applied to a graph (relabel, hidden, remove, switch, crossover, move, name, end), the main route, and the cut into levels."""
import collections
import heapq
import math

from .core import SchematicError, switch_ref
from .plan_reader import PX_PER_CM

PLACE_CM = 2.0          # a `places` entry finds the one junction this close to its position, unless it says `within`
EXPORT_CM = 0.005       # an export's px have two decimals: no position is known closer than this
HEIGHT_CM = 0.5         # a height takes the switches this close to it: a place's `z`, and a band's unless `levels` has `within`
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"      # of the connectors, one for each run cut between two bands


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e300     # not NaN


def by_label(g, ref):
    """A junction by its plan part number (kept as alias), its label, its part's own id, "label@track" or
    "label@label".

    The part id is the node's key in the graph (the plan reader's part type and its half: a three-way's halves are
    TO_3W33789-1 and -2), for a junction whose label the reader could not number. "35@East Lead" is the junction
    labelled 35 that a track named East Lead leaves: for the halves of a crossover, which share one number, a name
    that does not depend on the plan's part numbers. "23@1" is the junction labelled 23 that a track joins to the
    junction labelled 1: for a half no named track leaves yet, such as the first track a `name` edit names there.
    The part after @ is a track name or a neighbour's label (its label only, not a part number or id); when it is
    both and the two readings answer different junctions, the reference stops rather than pick one."""
    nodes = g["nodes"]
    hits = [n for n, d in nodes.items() if d.get("alias") == ref]
    hits = hits or [n for n, d in nodes.items() if d.get("label") == ref and d["kind"] != "end"]
    # a moved switch is labelled with a star (7*); its plain number still finds it
    hits = hits or [n for n, d in nodes.items() if (d.get("label") or "").rstrip("*") == ref and d["kind"] != "end"]
    hits = hits or [n for n, d in nodes.items() if n == ref and d["kind"] != "end"]
    if not hits and isinstance(ref, str) and "@" in ref:
        label, track = ref.split("@", 1)
        mine = [n for n, d in nodes.items() if d["kind"] != "end" and (d.get("label") or "").rstrip("*") == label]
        by_track = [n for n in mine if any(track in e["names"] for e in g["edges"] if n in (e["u"], e["v"]))]

        def is_other(m):    # "23@1": the half a track joins to the junction labelled 1
            d = nodes[m]
            return d["kind"] != "end" and (d.get("label") or "").rstrip("*") == track
        by_other = [n for n in mine if any(is_other(e["v"] if e["u"] == n else e["u"])
                                           for e in g["edges"] if n in (e["u"], e["v"]))]
        if by_track and by_other and set(by_track) != set(by_other):
            raise SchematicError(f"{ref} reads two ways: {track} is a track name and a neighbouring junction's label, "
                                 "and they answer different junctions; name the junction another way")
        hits = by_track or by_other
    if len(hits) != 1:
        raise SchematicError(f"{len(hits)} junctions answer to {ref}")
    return hits[0]


def edge_at(g, n, port):
    e = next((e for e in g["edges"] if (e["u"], e["up"]) == (n, port) or (e["v"], e["vp"]) == (n, port)), None)
    if e is None:
        raise SchematicError(f"switch {switch_ref(g['nodes'][n], n)} has no track on leg {port}")
    return e


def far(e, n, port):
    return (e["v"], e["vp"]) if (e["u"], e["up"]) == (n, port) else (e["u"], e["up"])


def tracks_between(g, a, b, port=None):
    """Every track between switches a and b (leaving a by `port` when given), with the two junctions."""
    n0, n1 = by_label(g, a), by_label(g, b)
    return [e for e in g["edges"] if {e["u"], e["v"]} == {n0, n1}
            and (port is None or (e["u"], e["up"]) == (n0, port) or (e["v"], e["vp"]) == (n0, port))], n0, n1


def pick_track(hits, a, b, port, unique):
    if not hits:
        raise SchematicError(f"no track between {a} and {b}" + (f" leaving {a} by leg {port}" if port else ""))
    if unique and len(hits) > 1:
        raise SchematicError(f"{len(hits)} tracks join {a} and {b}; say which leg of {a} the track leaves by (A to D): "
                             "as 'port' on a switch or crossover side, as a third item of `onto` or of a `name` entry")
    return max(hits, key=lambda e: e["cm"])


def edge_between(g, a, b, port=None, unique=True):
    """The track between switches a and b (leaving a by `port` when given). Several tracks are an error naming
    both and asking for the leg; `unique=False` takes the longest instead."""
    hits, n0, n1 = tracks_between(g, a, b, port)
    return pick_track(hits, a, b, port, unique), n0, n1


def lift(g, x, p1, p2):
    """Take switch x out of the run through ports p1 and p2, leaving plain track there."""
    e1, e2 = edge_at(g, x, p1), edge_at(g, x, p2)
    a, b = far(e1, x, p1), far(e2, x, p2)
    g["edges"] = [e for e in g["edges"] if e is not e1 and e is not e2]
    longer = max((e1, e2), key=lambda e: e["cm"])       # the joined run lies where most of it does
    where = {"district": longer["district"]} if "district" in longer else {}
    g["edges"].append(dict(e1, id=e1["id"] + "+" + e2["id"], u=a[0], up=a[1], v=b[0], vp=b[1],
                           cm=round(e1["cm"] + e2["cm"], 1), names=e1["names"] or e2["names"],
                           hidden=bool(e1.get("hidden") or e2.get("hidden")), **where))


def set_in(g, x, t, n0, cm_from_first, points_toward_first, names=(None, None), through="B"):
    """Set switch x into track t (between n0 and its other end): A toward one end, leg `through` (B, or C for a
    switch whose added branch is its straight leg) toward the other."""
    end0 = (t["u"], t["up"]) if t["u"] == n0 else (t["v"], t["vp"])
    end1 = (t["v"], t["vp"]) if t["u"] == n0 else (t["u"], t["up"])
    at = max(5.0, min(cm_from_first, t["cm"] - 5))
    g["edges"].remove(t)
    if "district" in t:
        g["nodes"][x]["district"] = t["district"]       # the switch lies where the track it is set in does
    p0, p1 = ("A", through) if points_toward_first else (through, "A")
    g["edges"].append(dict(t, id=t["id"] + "a", u=end0[0], up=end0[1], v=x, vp=p0, cm=round(at, 1),
                           names=[names[0]] if names[0] else t["names"]))
    g["edges"].append(dict(t, id=t["id"] + "b", u=x, up=p1, v=end1[0], vp=end1[1], cm=round(t["cm"] - at, 1),
                           names=[names[1]] if names[1] else t["names"]))


def new_switch(g, label, alias, hand):
    nid = "NEW:" + alias
    g["nodes"][nid] = dict(kind="switch", label=label, alias=alias, hand=1 if hand == "R" else -1,
                           dirs={"A": [-1.0, 0.0], "B": [1.0, 0.0], "C": [1.0, 0.0]})
    return nid


def grow(g, n, port, spec, template, count):
    """Build what hangs off a new switch's leg: a track end, or another switch with its own legs."""
    count[0] += 1
    if "end" in spec:
        end = f"END:new{count[0]}"
        g["nodes"][end] = dict(kind="end", sub=spec.get("sub", "bumper"), label="")
        g["edges"].append(dict(template, id=f"n{count[0]}", u=n, up=port, v=end, vp="E", names=[spec["end"]],
                               cm=spec.get("cm", 60.0), link=False, main=False))
        return
    x = new_switch(g, spec["switch"], spec.get("alias", spec["switch"]), spec["hand"])
    if "district" in template:
        g["nodes"][x]["district"] = template["district"]
    g["edges"].append(dict(template, id=f"n{count[0]}", u=n, up=port, v=x, vp="A", names=[], cm=25.0,
                           link=False, main=False))
    grow(g, x, "B", spec["b"], template, count)
    grow(g, x, "C", spec["c"], template, count)


SOURCES = ("le_panel", "owner", "plan")


def need_hand_and_source(ed, who):
    """R10: a switch the edits add or move comes with its hand and its source, never a trial."""
    if ed.get("hand") not in ("R", "L"):
        raise SchematicError(f"switch {who}: no hand. Give 'hand': 'R' or 'L' in the plan overrides (read it from the "
                             "Layout Editor panel or the railroad); the tool does not try both")
    if ed.get("source") not in SOURCES:
        raise SchematicError(f"switch {who}: no source. Give 'source' as one of {', '.join(SOURCES)}")


def check_keys(obj, known, who):
    """Stop on a key of `obj` that is not one of `known` (a key starting with _ is a note)."""
    unknown = sorted(k for k in obj if k not in known and not k.startswith("_"))
    if unknown:
        raise SchematicError(f"{who}: unknown key {', '.join(unknown)} (it takes {', '.join(known)})")


def place_number(obj, key, default, who):
    """obj[key] as a number above 0, or `default` when it has none; SchematicError naming `who` for anything else."""
    v = obj.get(key, default)
    if not is_number(v) or v <= 0:
        raise SchematicError(f"{who}: {key} must be a number above 0, not {v!r}")
    return v


def read_places(ed):
    """The `places` of a `relabel` edit, checked: [(what a message calls it, entry, within)]."""
    check_keys(ed, ("op", "places", "map", "within", "px_per_cm", "why", "source"), "relabel")
    if not isinstance(ed["places"], list) or not ed["places"]:
        raise SchematicError('relabel: places must be a list of {"cm": [x, y], "label": number}, '
                             f"not {ed['places']!r}")
    common, out = place_number(ed, "within", PLACE_CM, "relabel"), []
    for p in ed["places"]:
        if not isinstance(p, dict) or not isinstance(p.get("label"), str) or not p["label"].strip():
            raise SchematicError(f'relabel: a place needs "cm": [x, y] and a "label" in quotes, not {p!r}')
        who = f"relabel to {p['label']}"
        check_keys(p, ("cm", "label", "within", "z", "alias"), who)
        cm = p.get("cm")
        if not isinstance(cm, (list, tuple)) or len(cm) != 2 or not all(map(is_number, cm)):
            raise SchematicError(f"{who}: cm must be the position [x, y] in the plan, not {cm!r}")
        if "z" in p and not is_number(p["z"]):
            raise SchematicError(f"{who}: z must be a height in cm, not {p['z']!r}")
        if "alias" in p and not (isinstance(p["alias"], str) and p["alias"].strip()):
            raise SchematicError(f"{who}: alias must be a name in quotes, not {p['alias']!r}")
        out.append((f"{who} at ({cm[0]:g}, {cm[1]:g}) cm" + (f", height {p['z']:g} cm" if "z" in p else ""), p,
                    place_number(p, "within", common, who)))
    return out


def spot(d, scale):
    return d["xy"][0] / scale, d["xy"][1] / scale


def told_junction(g, n, cm, scale):
    """A junction and how far it lies from `cm`, for a message."""
    d = g["nodes"][n]
    at, z = spot(d, scale), d.get("z")
    return (f"{switch_ref(d, n)} at ({at[0]:.1f}, {at[1]:.1f}) cm" + ("" if z is None else f", height {z:g} cm")
            + f", {math.dist(at, cm):.1f} cm away")


def junction_at(g, p, within, who, scale):
    """The one junction `within` cm of the place p["cm"] (and near p["z"], when given); none or several stop."""
    N = g["nodes"]
    spots = {n: spot(d, scale) for n, d in N.items() if d["kind"] != "end" and d.get("xy")}
    near = sorted(spots, key=lambda n: math.dist(spots[n], p["cm"]))
    hits = [n for n in near if math.dist(spots[n], p["cm"]) <= within + EXPORT_CM
            and ("z" not in p or N[n].get("z") is None or abs(N[n]["z"] - p["z"]) <= HEIGHT_CM + 1e-9)]
    if not hits:
        raise SchematicError(f"{who}: no junction within {within:g} cm" +
                             (f" and {HEIGHT_CM:g} cm in height" if "z" in p else "") +
                             (f"; the nearest is {told_junction(g, near[0], p['cm'], scale)}" if near
                              else ": the graph has no positions")
                             + f" (positions read at {scale:.4f} px per cm; give px_per_cm if the export has another size)")
    if len(hits) > 1:
        raise SchematicError(f"{who}: {len(hits)} junctions within {within:g} cm: "
                             f"{'; '.join(told_junction(g, n, p['cm'], scale) for n in hits)}. Give a nearer position and "
                             "a smaller `within`, or `z` where they lie over each other")
    return hits[0]


def hide_tracks(g, ed):
    """Hidden track the plan does not mark (a .any file holds none the reader reads): each entry names the junction
    at a place and the leg the track leaves it by."""
    check_keys(ed, ("op", "tracks", "within", "px_per_cm", "why", "source"), "hidden")
    if not isinstance(ed.get("tracks"), list) or not ed["tracks"]:
        raise SchematicError('hidden: tracks must be a list of {"cm": [x, y], "leg": "B"}, '
                             f"not {ed.get('tracks')!r}")
    common, scale = place_number(ed, "within", PLACE_CM, "hidden"), place_number(ed, "px_per_cm", PX_PER_CM, "hidden")
    for p in ed["tracks"]:
        if not isinstance(p, dict) or p.get("leg") not in ("A", "B", "C", "D"):
            raise SchematicError(f'hidden: a track needs "cm": [x, y] and a "leg" from "A" to "D", not {p!r}')
        cm = p.get("cm")
        if not isinstance(cm, (list, tuple)) or len(cm) != 2 or not all(map(is_number, cm)):
            raise SchematicError(f"hidden: cm must be the position [x, y] in the plan, not {cm!r}")
        check_keys(p, ("cm", "leg", "within", "z"), "hidden")
        if "z" in p and not is_number(p["z"]):
            raise SchematicError(f"hidden: z must be a height in cm, not {p['z']!r}")
        who = f"hidden at ({cm[0]:g}, {cm[1]:g}) cm, leg {p['leg']}"
        n = junction_at(g, p, place_number(p, "within", common, who), who, scale)
        edge_at(g, n, p["leg"])["hidden"] = True


def relabel_places(g, ed, mapped):
    """Number junctions by where they lie in the plan: AnyRail numbers its parts anew on every save, but a position
    stays. A place is the junction's `xy` in the graph in centimetres (a turnout's is midway between its points and its
    straight end). Exactly one junction must lie within the tolerance; none or several stop, naming the place and
    the junctions. `z` rules out a junction known to be more than HEIGHT_CM from that height. The plan's own label is not
    kept as an alias, since it does not last; `alias` gives a lasting one. `mapped` is what the edit's `map` relabelled,
    {junction: (old, new)}: a place on one of those stops."""
    N, scale = g["nodes"], place_number(ed, "px_per_cm", PX_PER_CM, "relabel")
    found = {}
    for who, p, within in read_places(ed):          # every place is found before any label changes
        n = junction_at(g, p, within, who, scale)
        if n in mapped:
            old, new = mapped[n]
            raise SchematicError(f"{who} is the switch that the same edit's map relabels from {old} to {new}; keep one")
        if n in found:
            raise SchematicError(f"{who} and {found[n][0]} are the same junction, {told_junction(g, n, p['cm'], scale)}")
        found[n] = (who, p)
    for n, (_, p) in found.items():
        N[n]["label"] = p["label"]
        if "alias" in p:
            N[n]["alias"] = p["alias"]
    for n, (who, p) in found.items():               # an alias answers before a label: one that is another's hides it
        for m, d in N.items():
            if m == n or d["kind"] == "end":
                continue
            if "alias" in p and p["alias"] in (d.get("alias"), (d.get("label") or "").rstrip("*")):
                raise SchematicError(f"{who}: its alias {p['alias']} is also the name of switch {switch_ref(d, m)}")
            if d.get("alias") == p["label"]:
                raise SchematicError(f"{who}: {p['label']} is also the plan part number or alias of switch "
                                     f"{switch_ref(d, m)}, so an edit that names it would find that one; relabel "
                                     "that switch by its place too, or give it another alias")


def apply_edits(g, edits):
    """As-built changes and names on top of the plan."""
    N = g["nodes"]
    counter = [0]
    for ed in edits:
        op = ed["op"]
        if op == "relabel":         # plan part number -> the railroad's switch number
            if "map" not in ed and "places" not in ed:
                raise SchematicError("relabel needs a map of plan part numbers or a list of places")
            if not isinstance(ed.get("map", {}), dict):
                raise SchematicError(f"relabel: map must be an object of old label to new label, not {ed['map']!r}")
            mapped = {}
            for old, new in ed.get("map", {}).items():
                n = by_label(g, old)
                mapped[n] = (old, new)
                N[n]["alias"], N[n]["label"] = old, new
            if "places" in ed:      # ... or a position in the plan, which a save of the plan does not change
                relabel_places(g, ed, mapped)
        elif op == "hidden":        # track under scenery, drawn dashed
            hide_tracks(g, ed)
        elif op == "remove":        # switches that were not built: their straight route stays as track
            gone = [by_label(g, r) for r in ed["switches"]]
            for x in gone:
                c = next((e for e in g["edges"] if (e["u"], e["up"]) == (x, "C") or (e["v"], e["vp"]) == (x, "C")), None)
                if c is not None:
                    g["edges"].remove(c)
                    o = far(c, x, "C")[0]
                    if N[o]["kind"] == "end":
                        del N[o]
            for x in gone:
                lift(g, x, "A", "B")
                del N[x]
        elif op == "move":          # lift a switch out of one run and set it into another
            need_hand_and_source(ed, ed["switch"])
            x = by_label(g, ed["switch"])
            p1, p2 = ed["through"]
            leg = next(p for p in "ABC" if p not in (p1, p2))
            e3 = edge_at(g, x, leg)
            before, _, _ = tracks_between(g, *ed["onto"])      # ask for the leg on the plan as given, before the lift
            first = pick_track(before, *ed["onto"][:2], ed["onto"][2] if len(ed["onto"]) > 2 else None, True) \
                if before else None
            lift(g, x, p1, p2)
            if (e3["u"], e3["up"]) == (x, leg):
                e3["up"] = "C"
            else:
                e3["vp"] = "C"
            if first is not None and first in g["edges"]:      # the track the owner named, if the lift left it be
                t, n0 = first, by_label(g, ed["onto"][0])
            else:
                t, n0, _ = edge_between(g, *ed["onto"])
            set_in(g, x, t, n0, ed["cm_from_first"], False)
            d = N[x]
            d["hand"] = {"R": 1, "L": -1}.get(ed.get("hand"), d["hand"])
            d["z"] = ed.get("z", d.get("z"))
            d["dirs"] = {"A": [-1.0, 0.0], "B": [1.0, 0.0], "C": [1.0, 0.0]}
            d["label"] += "*"
        elif op == "switch":        # a switch that is not in the plan, with whatever hangs off its diverging leg
            need_hand_and_source(ed, ed["label"])
            branch = ed.get("branch_leg", "C")     # the leg the added branch hangs off: C, or B when it is straight
            if branch not in ("B", "C"):
                raise SchematicError(f"switch {ed['label']}: branch_leg must be 'B' or 'C', not {branch!r}")
            x = new_switch(g, ed["label"], ed.get("alias", ed["label"]), ed["hand"])
            t, n0, _ = edge_between(g, *ed["on"], ed.get("port"))
            set_in(g, x, t, n0, ed["cm_from_first"], ed["points_toward"] == ed["on"][0], ed.get("names", (None, None)),
                   through="C" if branch == "B" else "B")
            grow(g, x, branch, ed["c"], t, counter)
        elif op == "crossover":     # two new switches joined by their diverging legs
            need_hand_and_source(ed, ed["label"])
            ids = []
            for k, side in enumerate(ed["sides"]):
                x = new_switch(g, ed["label"], ed["label"] + "ab"[k], ed["hand"])
                t, n0, _ = edge_between(g, *side["on"], side.get("port"))
                set_in(g, x, t, n0, side["cm_from_first"], side["points_toward"] == side["on"][0],
                       side.get("names", (None, None)))
                ids.append(x)
            g["edges"].append(dict(id="x" + ed["label"], u=ids[0], up="C", v=ids[1], vp="C", names=[], cm=0.0,
                                   main=False, link=True))
        elif op == "name":          # track names, and which tracks are main
            for a, b, name, *rest in ed["tracks"]:
                t, n0, _ = edge_between(g, a, b, rest[0] if rest and rest[0] in ("A", "B", "C", "D") else None)
                names = name if isinstance(name, list) else ([name] if name else [])
                t["names"] = names if t["u"] == n0 else names[::-1]
                t["main"] = "main" in rest
        elif op == "flip":          # draw these switches' diverging side the other way up (schematic licence)
            for ref in ed["switches"]:
                N[by_label(g, ref)]["hand"] *= -1
                N[by_label(g, ref)]["flipped"] = True
        elif op == "end":           # what a track end is: found from the switch and port it hangs off
            for ref, port, name, sub, to in ed["ends"]:
                n = by_label(g, ref)
                t = edge_at(g, n, port)
                e = far(t, n, port)[0]
                t["names"], t["main"] = [name], t.get("main", False) or sub == "helix"
                N[e].update(sub=sub, to=to)
        else:
            raise SchematicError(f"unknown edit {op}")


def end_nodes(g, ref):
    """Every track end that a name or label answers to (a helix track has one at each level it reaches), in plan order."""
    N, out = g["nodes"], []
    for e in g["edges"]:
        for n in (e["u"], e["v"]):
            if N[n]["kind"] == "end" and (ref in e["names"] or N[n].get("label") == ref) and n not in out:
                out.append(n)
    return out


def node_ref(g, ref):
    """The junction or track end a route names: the first track end it answers to, else the junction."""
    ends = end_nodes(g, ref)
    return ends[0] if ends else by_label(g, ref)


def mark_main(g, routes):
    """Main track is what lies on the given routes (shortest way between each pair); everything else is secondary."""
    N = g["nodes"]
    node = lambda ref: node_ref(g, ref)

    adj = collections.defaultdict(list)
    for e in g["edges"]:
        adj[e["u"]].append((e["v"], e))
        adj[e["v"]].append((e["u"], e))
        e["main"] = False
    for a, b, *how in routes:
        a, b = node(a), node(b)
        if how:                 # "direct": every track that runs straight between the two, however long
            for e in g["edges"]:
                if {e["u"], e["v"]} == {a, b}:
                    e["main"] = True
            continue
        dist, prev, heap = {a: 0.0}, {}, [(0.0, a)]
        while heap:
            d, n = heapq.heappop(heap)
            if n == b:
                break
            if d > dist[n]:
                continue
            for m, e in adj[n]:
                nd = d + e["cm"] + 1
                if nd < dist.get(m, 1e18):
                    dist[m], prev[m] = nd, (n, e)
                    heapq.heappush(heap, (nd, m))
        while b in prev:
            b, e = prev[b]
            e["main"] = True


def split_pieces(g):
    """The graph's connected pieces of track, each as a subgraph, most switches first (ties keep their order of
    appearance): a graph that is one piece comes back as [g] itself."""
    N = g["nodes"]
    parent = {n: n for n in N}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in g["edges"]:
        if e["u"] in N and e["v"] in N:
            parent[find(e["u"])] = find(e["v"])
    groups = collections.defaultdict(list)
    for n in N:
        groups[find(n)].append(n)
    if len(groups) < 2:
        return [g]
    size = {r: sum(N[n]["kind"] != "end" for n in m) for r, m in groups.items()}
    out = []
    for r in sorted(groups, key=lambda r: -size[r]):
        keep = set(groups[r])
        out.append(dict(g, nodes={n: N[n] for n in groups[r]}, edges=[e for e in g["edges"] if e["u"] in keep],
                        **({"piece": len(out) + 1} if out else {})))
    return out


def read_heights(spec):
    """The heights each band of `levels` lists, checked: ([[(low, high, as written)] per band], tolerance)."""
    check_keys(spec, ("bands", "within", "assign", "treat"), "levels")
    within = spec.get("within", HEIGHT_CM)
    if not is_number(within) or within < 0:
        raise SchematicError(f"levels: within must be a number of cm, 0 or more, not {within!r}")
    out = []
    for b in spec["bands"]:
        if not isinstance(b, dict) or not isinstance(b.get("name"), str):
            raise SchematicError(f"levels: a band needs a name in quotes, not {b!r}")
        who = f"levels: band {b['name']}"
        if "below" in b or "heights" not in b:
            raise SchematicError(f"{who}: give every band `heights` or every band `below`, not some of each")
        check_keys(b, ("name", "heights", "level", "to"), who)     # `level` is the caller's own, as on a band with `below`
        if not isinstance(b["heights"], list) or not b["heights"]:
            raise SchematicError(f"{who}: heights must be a list of heights in cm, not {b['heights']!r}")
        mine = []
        for h in b["heights"]:
            if is_number(h):
                mine.append((h - within, h + within, f"{h:g}"))
            elif isinstance(h, list) and len(h) == 2 and all(map(is_number, h)) and h[0] <= h[1]:
                mine.append((h[0], h[1], f"{h[0]:g} to {h[1]:g}"))
            else:
                raise SchematicError(f"{who}: a height is a number of cm or a range [lowest, highest], not {h!r}")
        out.append(mine)
    return out, within


def levels_by_height(g, spec, z):
    """{junction: band index} by the heights each band lists. Every junction's height must be in one band and every
    height listed must reach a junction; what does not hold stops, all of it in one message."""
    lists, within = read_heights(spec)
    names = [b["name"] for b in spec["bands"]]
    at = collections.defaultdict(list)
    for n, v in z.items():
        at[v].append(n)

    def switches(v):
        refs = sorted(switch_ref(g["nodes"][n], n) for n in at[v])
        return f"switch{'es' * (len(refs) > 1)} {', '.join(refs)}"

    wrong, level, used = [], {}, set()
    if None in at:
        wrong.append(f"{switches(None)}: no height known, nor a neighbour's; give one in `assign`")
    for v in sorted(v for v in at if v is not None):
        hits = [(i, k) for i, mine in enumerate(lists) for k, (lo, hi, _) in enumerate(mine) if lo - 1e-9 <= v <= hi + 1e-9]
        used.update(hits)
        bands = sorted({i for i, _ in hits})
        if len(bands) == 1:
            level.update(dict.fromkeys(at[v], bands[0]))
        else:
            wrong.append(f"height {v:g} cm ({switches(v)}) is in " +
                         (f"{len(bands)} bands, {' and '.join(names[i] for i in bands)}" if bands else "no band"))
    wrong += [f"{names[i]} lists height {text} cm, where no switch is"
              for i, mine in enumerate(lists) for k, (_, _, text) in enumerate(mine) if (i, k) not in used]
    if wrong:
        raise SchematicError(f"levels (heights within {within:g} cm): {'; '.join(wrong)}")
    return level


def levels_below(g, bands, z):
    """{junction: band index}: the first band whose `below` is above the junction's height (0 when it is not known).
    Only the bands a junction comes to are checked: one that none reaches may lack its `below`."""
    level = {}
    for n, v in z.items():
        v = v if v is not None else 0
        who = f"switch {switch_ref(g['nodes'][n], n)} at {v:g} cm"
        for i, b in enumerate(bands):
            if not isinstance(b, dict) or "name" not in b:
                raise SchematicError(f"levels: a band needs a name and `below` or `heights`, not {b!r}")
            if not isinstance(b.get("below"), (int, float)):
                raise SchematicError(f"levels: band {b['name']} needs `below`, a number of cm, for {who}, "
                                     f"not {b.get('below')!r}")
            if v < b["below"]:
                level[n] = i
                break
        else:
            raise SchematicError(f"levels: {who} is not below any band's `below`")
    return level


def stated_heights(g, spec):
    """{junction: height, or None when not known}: the plan's, then `assign`, then `treat`, both checked."""
    z = {n: d.get("z") for n, d in g["nodes"].items() if d["kind"] != "end"}
    assign, treat = spec.get("assign", {}), spec.get("treat", [])
    if not isinstance(assign, dict):
        raise SchematicError(f"levels: assign must be an object of switch to height, not {assign!r}")
    for ref, to in assign.items():      # owner's choice of band for a junction
        if not isinstance(to, (int, float, type(None))):
            raise SchematicError(f"levels: assign gives switch {ref} the height {to!r}; it must be a number of cm")
        z[by_label(g, ref)] = to
    if not isinstance(treat, (list, tuple)):
        raise SchematicError(f"levels: treat must be a list of [low, high, to], not {treat!r}")
    for row in treat:
        if not isinstance(row, (list, tuple)) or len(row) != 3 or not all(isinstance(v, (int, float)) for v in row[:2]) \
                or not isinstance(row[2], (int, float, type(None))):
            raise SchematicError(f"levels: a treat row is [low, high, to], three heights in cm, not {row!r}")
        lo, hi, to = row
        for n, v in z.items():
            if v is not None and lo <= v < hi:
                z[n] = to
    return z


def connector_text(band):
    """What a connector to a band of `levels` says after TO: the band's `to`, else its name up to a comma."""
    to = band.get("to", band["name"].split(",")[0])
    if not isinstance(to, str) or not to.strip():
        raise SchematicError(f"levels: band {band['name']}: to, the words of a connector to it, must be text, not {to!r}")
    return to


def split_levels(g, spec):
    """Cut every run that joins two levels; each cut end becomes a lettered connector.

    `spec` is the `levels` override: `bands`, bottom to top as they are listed, each with a `name`, optionally `to` (what
    a connector to it says after TO, its name without it) and either `below`
    (it takes every height under this one that no band before it took) or `heights` (it takes the heights listed: a
    number, give or take `within`, or a range [lowest, highest]). Before that `assign` gives a junction a height, and then
    `treat` ([low, high, to]) reads the heights from low up to, not including, high as another height. Where every
    band has `below`, `heights` is a note."""
    N, names = g["nodes"], spec["bands"]
    if not isinstance(names, (list, tuple)):
        raise SchematicError(f"levels: bands must be a list of bands, not {names!r}")
    z = stated_heights(g, spec)
    while any(v is None for v in z.values()):       # unknown height: take the nearest neighbour's
        progress = False
        for e in sorted(g["edges"], key=lambda e: e["cm"]):
            for a, b in ((e["u"], e["v"]), (e["v"], e["u"])):
                if a in z and b in z and z[a] is None and z[b] is not None:
                    z[a], progress = z[b], True
        if not progress:
            break
    by_height = any(isinstance(b, dict) and "heights" in b and "below" not in b for b in names)
    level = levels_by_height(g, spec, z) if by_height else levels_below(g, names, z)
    cut = [e for e in g["edges"] if e["u"] in level and e["v"] in level and level[e["u"]] != level[e["v"]]]
    if len(cut) > len(LETTERS):
        first = " and ".join(switch_ref(N[n], n) for n in (cut[len(LETTERS)]["u"], cut[len(LETTERS)]["v"]))
        raise SchematicError(f"levels: {len(cut)} runs join two bands, but there are only {len(LETTERS)} connector "
                             f"letters; the first run without one joins switches {first}")
    letters = iter(LETTERS)
    for e in list(g["edges"]):
        if e["u"] in level and e["v"] in level and level[e["u"]] != level[e["v"]]:
            L = next(letters)
            g["edges"].remove(e)
            for k, (n, p) in enumerate(((e["u"], e["up"]), (e["v"], e["vp"]))):
                end = f"LINK:{L}{k}"
                other = e["v"] if k == 0 else e["u"]
                N[end] = dict(kind="end", sub="link", label=L, to=connector_text(names[level[other]]))
                g["edges"].append(dict(e, id=f"{e['id']}{'xy'[k]}", u=n, up=p, v=end, vp="E", cm=round(e["cm"] / 2, 1)))
    parent = {n: n for n in N}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in g["edges"]:
        parent[find(e["u"])] = find(e["v"])
    groups = collections.defaultdict(list)
    for n in N:
        groups[find(n)].append(n)
    bands = []
    for members in groups.values():
        lv = collections.Counter(level[n] for n in members if n in level).most_common(1)[0][0]
        keep = set(members)
        bands.append((lv, len(members), names[lv]["name"],
                      dict(nodes={n: N[n] for n in members}, edges=[e for e in g["edges"] if e["u"] in keep])))
    bands.sort(key=lambda b: (b[0], -b[1]))
    return [(name, sub) for _, _, name, sub in bands]


