"""`schematic plan PLAN.any`: the track graph plan_reader makes from AnyRail's JMRI export, made from the .any file
alone. Positions are the plan's own, at the export's usual 12 px per inch. A track's length is that of its pieces plus,
at each switch, half the way from the switch's centre to that end of it: the export draws every switch at half
size and its track runs over the other half, so both readings measure a track alike.

A junction's key in the graph is its place (turnout: midway between its points and straight end; double crossover:
the centre), to 0.1 cm, so it lasts from save to save while the switch is not moved; `place` on the node holds it.
Its label T<index> is its part's place in the file, which AnyRail changes on every save.

A district is the part's layer name, or what the district map gives that layer (the export's section names are not
read from the file)."""
import collections
import fnmatch
import json
import math

from . import anyplan
from .plan_reader import (PX_PER_CM, PlanError, cross, filter_sections, join_free_ends, keep_pieces, midway, unit)

CM_DIGITS = 1
NO_LAYER = ""


def read_district_map(path):
    """{layer pattern: district}, in the order written: the first pattern a layer matches names its district."""
    try:
        with open(path) as f:
            m = json.load(f)
    except (OSError, ValueError) as e:
        raise PlanError(f"{path}: cannot read the district map ({e})") from None
    if not isinstance(m, dict) or not all(isinstance(v, str) and v for v in m.values()):
        raise PlanError(f"{path}: the district map is an object of layer pattern to district name")
    return m


def _place(xy_cm):
    return [round(c, CM_DIGITS) for c in xy_cm]


def _key(kind, place, z, taken):
    """A node key from its place and height, so that what lies over it never changes it. No "-" (core reads a
    three-way half's key as TO_3W<part>-<half>)."""
    txt = lambda v: f"{round(v, CM_DIGITS) + 0.0:.1f}".replace("-", "m")                  # noqa: E731
    key = f"{kind}{txt(place[0])}_{txt(place[1])}z{txt(z)}"
    if key in taken:
        raise PlanError(f"two track parts lie on one spot at one height, near {place} cm")
    taken.add(key)
    return key


def _outward(e):
    """The way an end point faces, out of its part, in plan x and y (AnyRail's heading 0 is up, turning left)."""
    return [-math.sin(e["a"]), -math.cos(e["a"])]


def _dx_ends(p):
    """A double crossover's end indices as legs A, B, C, D: tracks A-B and D-C, A the leftmost (then topmost) end."""
    xy = [(round(e["x"], 2), round(e["y"], 2)) for e in p["ends"]]
    a = min(range(4), key=xy.__getitem__)
    h = _outward(p["ends"][a])

    def off(i):          # how far end i lies from the line of A's track
        return abs(cross(h, (p["ends"][i]["x"] - p["ends"][a]["x"], p["ends"][i]["y"] - p["ends"][a]["y"])))

    def along(i):
        return abs(h[0] * (p["ends"][i]["x"] - p["ends"][a]["x"]) + h[1] * (p["ends"][i]["y"] - p["ends"][a]["y"]))

    rest = [i for i in range(4) if i != a]
    b = min(rest, key=lambda i: (round(off(i), 1), -along(i)))
    d = min((i for i in rest if i != b), key=along)
    c = next(i for i in rest if i not in (b, d))
    return a, b, c, d


def read(path, skip=None, z_range=None, main_section="Mainline", district_map=None, leave_out=(), largest=False):
    """The track graph of an AnyRail .any plan, in plan_reader.read's shape."""
    parts = anyplan.read(path)
    if leave_out:
        parts = anyplan.leave_out(parts, leave_out)
    notes = []
    layers = sorted({p["layer"] for p in parts if p["ends"] and p["layer"] is not None})
    if not layers:
        notes.append("no layers found in the file: districts are empty")
    if district_map:
        for pat in district_map:
            if not any(fnmatch.fnmatchcase(n, pat) for n in layers):
                notes.append(f"district map: {pat!r} matches no layer with track")

    def district(p):
        name = p["layer"] or NO_LAYER
        return next((v for k, v in (district_map or {}).items() if fnmatch.fnmatchcase(name, k)), name)

    if district_map:
        unmapped = [n for n in layers if not any(fnmatch.fnmatchcase(n, k) for k in district_map)]
        if unmapped:
            notes.append(f"layers the district map does not name, kept as their own districts: {unmapped}")
    if leave_out:
        notes.append(f"left out: {sum(1 for p in parts if p.get('out'))} parts on layers matching {list(leave_out)}")

    links, _ = anyplan.joins(parts)
    nbr = {}
    for a, ka, b, kb in links:
        nbr[(a, ka)], nbr[(b, kb)] = (b, kb), (a, ka)

    px = lambda e: (e["x"] * PX_PER_CM, e["y"] * PX_PER_CM)                             # noqa: E731
    nodes, edges, port, taken, cuts, end_dir, end_z = {}, [], {}, set(), {}, {}, {}
    inside = {}             # (part, end) of a switch -> px of its half of the switch that counts into the track there

    def junction(kind, prefix, label, ends, mid, p, hand):
        place = _place((mid[0] / PX_PER_CM, mid[1] / PX_PER_CM))
        z = round(max(e["z"] for e in p["ends"]), 1)
        key = _key(prefix, place, z, taken)
        nodes[key] = dict(kind=kind, label=label, xy=list(mid), district=district(p), hand=hand,
                          dirs={k: unit(q[0] - mid[0], q[1] - mid[1]) for k, q in zip("ABCD", ends)},
                          z=z, place=place)
        return key

    def turnout(prefix, label, a, b, c, p, mid=None):
        hand = 1 if cross((b[0] - a[0], b[1] - a[1]), (c[0] - a[0], c[1] - a[1])) > 0 else -1
        return junction("switch", prefix, label, (a, b, c), mid or midway(a, b), p, hand)

    for p in parts:
        i, at = p["index"], [px(e) for e in p["ends"]]
        if len(at) < 3:
            continue
        if p["kind"] == "turnout":
            order = (p["points"], p["straight"], p["diverging"])
            mid = None
            back = p["ends"][order[0]]["a"] + math.pi
            off = [abs(math.remainder(p["ends"][k]["a"] - back, math.tau)) for k in order[1:]]
            if abs(off[0] - off[1]) < math.radians(anyplan.PARALLEL_DEG):     # a wye: neither leg is the straight one
                mid = midway(at[order[0]], midway(at[order[1]], at[order[2]]))
            key = turnout("S", f"T{i}", *(at[k] for k in order), p, mid)
            port.update({(i, k): (key, leg) for k, leg in zip(order, "ABC")})
            inside.update({(i, k): math.dist(at[k], nodes[key]["xy"]) / 2 for k in order})
        elif p["kind"] == "threeway":       # two switches a short link apart, keyed as the export keys them
            pt = p["points"]
            back = p["ends"][pt]["a"] + math.pi
            legs = [k for k in range(4) if k != pt]
            centre = min(legs, key=lambda k: abs(math.remainder(p["ends"][k]["a"] - back, math.tau)))
            # the right-hand leg first, seen from the points: AnyRail may write a part's ends in another order on a save
            on = (at[centre][0] - at[pt][0], at[centre][1] - at[pt][1])
            one, two = sorted((k for k in legs if k != centre), reverse=True,
                              key=lambda k: cross(on, unit(at[k][0] - at[pt][0], at[k][1] - at[pt][1])))
            third = lambda t: tuple(at[pt][j] + (at[centre][j] - at[pt][j]) * t for j in (0, 1))   # noqa: E731
            first = turnout("TO_3W", f"T{i}", at[pt], third(0.4), at[one], p, third(0.2))       # where the export
            second = turnout("TO_3W", f"T{i}b", third(0.3), at[centre], at[two], p, third(0.5))  # draws the halves
            stem = first
            a, b = f"{stem}-1", f"{stem}-2"
            nodes[a], nodes[b] = nodes.pop(first), nodes.pop(second)
            port[(i, pt)], port[(i, one)] = (a, "A"), (a, "C")
            port[(i, centre)], port[(i, two)] = (b, "B"), (b, "C")
            inside.update({(i, k): math.dist(at[k], nodes[n]["xy"]) / 2 for k, n in ((pt, a), (one, a), (centre, b), (two, b))})
            link = 0.1 * math.dist(at[pt], at[centre])
            inside[(i, centre)] = math.dist(at[centre], nodes[b]["xy"]) - link      # the second half's long straight leg
            edges.append(dict(u=a, up="B", v=b, vp="A", names=[], cm=link, link=False, main=False,
                              district=district(p), hidden=False))
        elif p["kind"] == "double_crossover":
            order = _dx_ends(p)
            a, b, c, d = (at[k] for k in order)
            mid = tuple(sum(q[j] for q in at) / 4 for j in (0, 1))
            hand = 1 if cross((b[0] - a[0], b[1] - a[1]), (d[0] - a[0], d[1] - a[1])) > 0 else -1
            key = junction("dx", "X", f"T{i}", (a, b, c, d), mid, p, hand)
            port.update({(i, k): (key, leg) for k, leg in zip(order, "ABCD")})
            inside.update({(i, k): math.dist(at[k], mid) / 2 for k in order})
            notes.append(f"T{i} ({p['name']}) has four ends in two parallel pairs: read as a double crossover (a "
                         "single crossover looks the same from its ends)")
        else:
            cuts[i] = "crossing (diamond or slip) not read"

    used, walked, cut_at = set(), set(), {}     # cut_at: track end node -> the part that cuts the track there

    stem = {}                # free track end node -> the switch part its track comes from

    def end_node(e, sub, part, stop=False):
        place = _place((e["x"], e["y"]))
        key = _key("END:", place, e["z"], taken)
        nodes[key] = dict(kind="end", sub=sub, label="", xy=list(px(e)))
        if sub == "bumper" and not stop:        # a buffer stop ends the track for good: nothing joins it
            end_dir[key], end_z[key], stem[key] = _outward(e), e["z"], part
        return key

    def walk(here):
        """From the end `here` = (part, end) through two-ended parts: (the other end's part and end index, or None at
        a free end; the last end reached; the pieces passed; whether a buffer stop ends it)."""
        pieces = []
        while here in nbr:
            j, m = nbr[here]
            q = parts[j]
            if len(q["ends"]) == 1:
                walked.add(j)
                return None, q["ends"][0], pieces, True
            if len(q["ends"]) != 2:
                return (j, m), q["ends"][m], pieces, False
            if j in walked:
                raise PlanError(f"the track at part {j} is reached twice: it loops without a switch")
            walked.add(j)
            pieces.append(q)
            here = (j, 1 - m)
        return None, parts[here[0]]["ends"][here[1]], pieces, False

    def add(u, up, v, vp, pieces, at_switches):
        where = collections.Counter(district(q) for q in pieces)
        name = where.most_common(1)[0][0] if where else nodes[u]["district"]
        edges.append(dict(u=u, up=up, v=v, vp=vp, names=[],
                          cm=sum(q["cm"] or 0.0 for q in pieces) * PX_PER_CM + at_switches,
                          link=False, main=bool(main_section) and main_section in name, district=name, hidden=False))

    for (i, k), (u, up) in sorted(port.items(), key=lambda kv: (kv[1], kv[0])):
        if (i, k) in used:
            continue
        other, last, pieces, stop = walk((i, k))
        used.add((i, k))
        if other in port:
            used.add(other)
            v, vp = port[other]
        elif other:                     # a crossing or slip: the track is cut there
            v, vp = end_node(last, "cut", i), "E"
            cut_at[v] = other[0]
        else:
            v, vp = end_node(last, "bumper", i, stop), "E"
        add(u, up, v, vp, pieces, inside[(i, k)] + inside.get(other, 0.0))

    def may_join(a, b):
        """Two free ends that are one track drawn in two pieces: at one height, facing each other, and not two legs
        of one switch."""
        return (a in end_dir and b in end_dir and stem[a] != stem[b] and abs(end_z[a] - end_z[b]) < anyplan.JOIN_DZ_CM
                and sum(x * y for x, y in zip(end_dir[a], end_dir[b])) < -math.cos(math.radians(45)))

    joined, joins = join_free_ends(nodes, edges, end_dir, may_join)
    nodes, edges = filter_sections(nodes, edges, skip)
    if z_range:
        gone = {n for n, d in nodes.items() if d["kind"] != "end" and not z_range[0] <= d["z"] <= z_range[1]}
        edges = [e for e in edges if e["u"] not in gone and e["v"] not in gone]
        nodes = {n: d for n, d in nodes.items() if n not in gone}
    labels = {n: d["label"] for n, d in nodes.items() if d["kind"] != "end"}
    if not labels:
        why = [f"between {z_range[0]} and {z_range[1]} cm"] if z_range else []
        why += [f"after the section filter {skip!r}"] if skip else []
        why += [f"off the layers matching {list(leave_out)}"] if leave_out else []
        raise PlanError(f"{path}: the plan has no switches {' '.join(why)}".rstrip())
    nodes, edges, dropped = keep_pieces(nodes, edges, skip, bool(skip or z_range or largest))
    for n in nodes:
        if n in labels:
            nodes[n]["label"] = labels[n]

    # track no switch's run passes over (a piece with no switch, or what lies beyond a crossing), by connected group
    rest = [p for p in parts if len(p["ends"]) in (1, 2) and p["index"] not in walked]
    among = {p["index"] for p in rest}
    bare = []
    for group in anyplan.components(parts, [ln for ln in links if ln[0] in among and ln[2] in among]):
        track = [parts[i] for i in group if i in among and len(parts[i]["ends"]) == 2]
        if track:
            bare.append(dict(cm=round(sum(q["cm"] or 0.0 for q in track), 1), segments=len(track)))

    for n, d in nodes.items():
        d["xy"] = [round(c, 2) for c in d["xy"]]
    edges.sort(key=lambda e: (e["u"], e["up"], e["v"], e["vp"]))
    for i, e in enumerate(edges):
        e["cm"] = round(e["cm"] / PX_PER_CM, 1)
        e["id"] = f"e{i}"

    notes.append(f"joined {joined} pairs of track ends that met")
    for j in joins:
        j["gap_cm"] = round(j.pop("gap_px") / PX_PER_CM, 1)
        notes.append(f"joined two track ends {j['gap_cm']} cm apart that face each other")
    why = "cut off by the section filter" if skip else "outside the heights" if z_range else "not the largest piece"
    notes += [f"left out: piece of {k} switches, {why}" for k in dropped]
    kinds = collections.Counter(d["kind"] for d in nodes.values())
    notes.append(f"{dict(kinds)} {len(edges)} edges; districts: "
                 f"{dict(collections.Counter(e['district'] for e in edges).most_common())}")
    cut_ends = collections.Counter(j for n, j in cut_at.items() if n in nodes)
    cut_list = [dict(part=f"T{i}", reason=r, ends=cut_ends[i]) for i, r in sorted(cuts.items())]
    notes += [f"track cut at {c['part']}: {c['reason']} ({c['ends']} track ends left)" for c in cut_list]
    out = dict(nodes=nodes, edges=edges, notes=notes, cuts=cut_list)
    if joins:
        out["joins"] = joins
    if dropped:
        out["dropped"] = [dict(switches=k) for k in dropped]
    left = [] if (skip or z_range or largest) else sorted(bare, key=lambda p: -p["cm"])
    if left:
        out["left_out"] = left
        notes += [f"left out: a piece no switch leads to, {p['cm']} cm of track" for p in left]
    return out
