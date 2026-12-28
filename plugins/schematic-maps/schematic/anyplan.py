"""Read an AnyRail plan (.any) straight from the file: its track parts, their end points with heights, the flex
track curves, how the parts join, and what kind of part each is.

AnyRail's file is a binary archive with no published format. What this reads was worked out on real plans and
checked against AnyRail's JMRI export of the same plans; a new AnyRail version may write it differently, so read the
report's counts against the plan before trusting them:

- A part's name record is two length-prefixed strings: the catalogue name and its library code. Scenery, vehicles
  and buildings have name records too.
- An end point record is four doubles (x, y, z in cm, and the end's heading in radians) followed by a
  length-prefixed track system string. The bytes before the doubles differ for the first record of its kind in a
  file (the archive writes the record's class there), so records are found by what follows the doubles, never by
  a tag in front of them.
- A track part is a name record whose library starts with a system that end points use, so the reader keeps
  every maker's track and no scenery, without a list of makers. Its end points are the end point records between
  its name record and the next part's.
- A flex track's curve is a list of Bezier points: a count, then per point a two-byte class tag, an id and x and
  y. The tag is numbered per file (two plans used two different tags), so a list counts only when every point
  carries the same tag and the curve starts and ends on the part's end points.

The type of a part comes from its end points, not its catalogue name: one end is a track end, two are track, three a
turnout (straight or curved, left or right), four a three-way, a double crossover or a crossing (a diamond or slip,
which the ends alone cannot tell apart).

Coordinates are AnyRail's: centimetres, y growing down the screen. A part's index (its place in the file) is its
T number in a plan graph read with a parts list (`plan --parts`).

    schematic anyplan PLAN.any --report            levels, track ends, grades, likely faults
    schematic anyplan PLAN.any --parts parts.json  the parts list `schematic plan --parts` reads
    schematic anyplan PLAN.any --cut -5 --stubs lower.json upper.json
        each level's plan graph gets its share of a run that climbs between them (a helix), up to the cut height
"""
import bisect
import collections
import fnmatch
import math
import re
import struct
import sys
from pathlib import Path

from .pieces import bezier_geometry, wrap_deg
from .like import order as like_order
from .plan_reader import PlanError, pair_legs

SNAP_CM = 0.15          # two ends this close (in plan) are on one spot
JOIN_CM = 0.25          # two ends facing each other this close are joined too: AnyRail joins ends 0.19 cm apart
JOIN_DZ_CM = 0.5        # ... and this close in height
NEAR_MISS_CM = 5.0      # a free end this close to another end is reported: it probably should join
MAX_XY_CM = 5000.0      # a plan coordinate beyond this is not a coordinate
PARALLEL_DEG = 2.0      # two ends this close in heading run the same way
LEVEL_CM = 0.05         # a part's ends within this much height are level
STUB_PX = 60.0          # how far out along its leg a cut stub's track end is placed in a plan graph (export px)

LENGTH_RE = re.compile(rb"(?=[\x01-\x80]\x00{7})")      # where a length-prefixed string may start (up to 128 bytes)
PRINTABLE = re.compile(rb"[\x20-\x7e]+")
CODE = re.compile(rb"[A-Za-z0-9_-]+")
POINT_BYTES = 22        # tag (2), id (4), x (8), y (8)
MAX_NAME = 128          # longest catalogue name read; widening from 48 changed nothing on the real plans checked
MAX_CODE = 32           # longest library or track system code read


def _finite(*v):
    return all(math.isfinite(x) for x in v)


def _string(d: bytes, at: int, shape, lo: int, hi: int):
    """The length-prefixed string at `at` (an 8-byte length, then exactly that many bytes) if it has `shape` and a
    length in lo..hi, else None. The length decides where it ends, whatever byte follows."""
    n = d[at]
    if not lo <= n <= hi or d[at + 1:at + 8] != b"\x00" * 7 or at + 8 + n > len(d):
        return None
    s = d[at + 8:at + 8 + n]
    return s.decode() if shape.fullmatch(s) else None


def _names(d: bytes):
    """[(offset, name, library)] of every name record: two strings, the second a library code."""
    out = []
    for m in LENGTH_RE.finditer(d):
        o = m.start()
        name = _string(d, o, PRINTABLE, 3, MAX_NAME)
        if name is None:
            continue
        lib = _string(d, o + 8 + len(name), CODE, 2, MAX_CODE)
        if lib is not None:
            out.append((o, name, lib))
    return out


def _end_records(d: bytes):
    """[(offset, x, y, z, a, system)] of every record shaped like an end point: four doubles, then a system code."""
    out = []
    for m in LENGTH_RE.finditer(d):
        o = m.start()
        system = _string(d, o, CODE, 3, MAX_CODE) if o >= 32 else None
        if system is None:
            continue
        x, y, z, a = struct.unpack("<4d", d[o - 32:o])
        # (0, 0) is not a place on a plan, and a subnormal double (8e-320) is not a measure: headers have that shape
        real = not any(0.0 < abs(v) < sys.float_info.min for v in (x, y, z, a))
        if (real and _finite(x, y, z, a) and abs(x) < MAX_XY_CM and abs(y) < MAX_XY_CM and abs(z) < 1000
                and abs(a) < 10 and max(abs(x), abs(y)) > 1e-6):
            out.append((o - 32, x, y, z, a, system))
    return out


def _curve(d: bytes, start: int, ends):
    """The Bezier points of the flex curve stored after `start`, or None: a count then that many points with one tag,
    starting and ending on the part's ends."""
    for o in range(start, min(start + 400, len(d) - 10)):
        n = d[o]
        if not (4 <= n <= 64 and (n - 1) % 3 == 0 and d[o + 1:o + 8] == b"\x00" * 7):
            continue
        tag, base = d[o + 8:o + 10], o + 8
        if base + n * POINT_BYTES > len(d) or tag[1] != 0 or not 0x20 <= tag[0] <= 0x7e:
            continue
        pts = []
        for k in range(n):
            p = base + k * POINT_BYTES
            if d[p:p + 2] != tag:
                break
            x, y = struct.unpack("<2d", d[p + 6:p + 22])
            if not _finite(x, y) or abs(x) > MAX_XY_CM or abs(y) > MAX_XY_CM:
                break
            pts.append((x, y))
        if len(pts) != n:
            continue
        (a, b), tips = [(e["x"], e["y"]) for e in ends], (pts[0], pts[-1])
        if any(math.dist(tips[0], u) < 0.5 and math.dist(tips[1], v) < 0.5 for u, v in ((a, b), (b, a))):
            return pts
    return None


def bezier_length(pts):
    """Length of a flex curve stored as a chain of cubic Beziers (1 + 3n points), measured along each."""
    if len(pts) < 4 or (len(pts) - 1) % 3:
        raise PlanError(f"a chain of cubic Beziers has 1 + 3n points (n at least 1), got {len(pts)}")
    return sum(bezier_geometry(pts[s:s + 4])[0] for s in range(0, len(pts) - 3, 3))


def read(path) -> list[dict]:
    """The plan's track parts in file order: {index, name, library, system, ends [{x, y, z, a}], curve, cm, kind,
    ...}; `cm` is a two-ended part's length: along its curve for flex, from its ends for a fixed part (see
    fixed_length); None for a part with one, three or four ends."""
    try:
        d = Path(path).read_bytes()
    except OSError as e:
        raise PlanError(f"{path}: cannot be read ({e.strerror})") from None
    names = _names(d)
    records = _end_records(d)
    libraries = {lib for _, _, lib in names}
    systems = {s for *_, s in records if any(lib.startswith(s) for lib in libraries)}     # codes of 3 or more
    if not systems:
        raise PlanError(f"{path}: no track end points found; is it an AnyRail plan?")
    kept = [n for n in names if any(n[2].startswith(s) for s in systems)]
    starts = [o for o, _, _ in kept]
    parts = [dict(index=i, name=n, library=lib, offset=o, ends=[]) for i, (o, n, lib) in enumerate(kept)]
    for o, x, y, z, a, s in records:
        if s not in systems:
            continue
        i = bisect.bisect_right(starts, o) - 1
        if i < 0:
            raise PlanError(f"{path}: a track end point at byte {o} comes before any track part")
        parts[i]["ends"].append(dict(x=x, y=y, z=z, a=a, system=s, offset=o))
    # a library none of whose parts has two ends is placed objects (benchwork, scenery), not track
    track_libs = {p["library"] for p in parts if len(p["ends"]) >= 2}
    parts = [p for p in parts if p["library"] in track_libs]
    for i, p in enumerate(parts):
        p["index"] = i
    bad = [(p["index"], p["name"], len(p["ends"])) for p in parts if len(p["ends"]) > 4]
    if bad:
        raise PlanError(f"{path}: parts with more than four ends, which no track part has (index, name, ends): {bad}")
    parts = [p for p in parts if p["ends"]]          # catalogue items with no ends (a label, a sign) are not track
    for i, p in enumerate(parts):
        p["index"] = i
        p["system"] = p["ends"][0]["system"]
        p["curve"] = _curve(d, p["ends"][-1]["offset"] + 32, p["ends"]) if len(p["ends"]) == 2 else None
        p["cm"] = bezier_length(p["curve"]) if p["curve"] else (fixed_length(p["ends"]) if len(p["ends"]) == 2 else None)
        p.update(classify(p["ends"]))
    layers = _layers(d)
    at = [o for o, _ in layers]
    for p in parts:
        i = bisect.bisect_right(at, p["offset"]) - 1
        p["layer"] = layers[i][1] if i >= 0 else None
    return parts


def _layers(d: bytes):
    """[(offset, name)] of every layer object: a tag, the layer's object id, its name, two bytes, then the tag and
    id (one more than the layer's) of the list of what is on it. Parts belong to the last layer written before them.
    The class tags differ between files, so only the two ids are relied on."""
    out = []
    for m in LENGTH_RE.finditer(d):
        o = m.start()
        n = d[o]
        if o < 6 or d[o - 5] != 0 or not 1 <= n <= MAX_NAME:
            continue
        # a layer's name is free text, unlike the codes: any letters (a byte that is not UTF-8 is shown as U+FFFD)
        name = d[o + 8:o + 8 + n].decode("utf-8", "replace")
        if not name.replace("\ufffd", "").isprintable():
            continue
        e = o + 8 + n
        if e + 16 <= len(d) and d[e + 3] == 0 and \
                int.from_bytes(d[e + 4:e + 8], "little") == int.from_bytes(d[o - 4:o], "little") + 1:
            out.append((o, name))
    return out


def leave_out(parts, patterns):
    """The parts with those on a layer matching any of `patterns` (shell wildcards) taken out of the track: they keep
    their place in the list, so every T number stays, but have no ends. A pattern that matches no layer stops."""
    names = {p.get("layer") for p in parts} - {None}
    for pat in patterns:
        if not any(fnmatch.fnmatchcase(n, pat) for n in names):
            raise PlanError(f"--leave-out {pat!r} matches no layer with track; the layers are {sorted(names)}")
    gone = lambda p: p.get("layer") is not None and any(fnmatch.fnmatchcase(p["layer"], q) for q in patterns)  # noqa: E731
    return [dict(p, ends=[], cm=None, curve=None, kind="out", out=True) if gone(p) else p for p in parts]


def fixed_length(ends):
    """A two-ended part with no curve in the file (sectional track, or flex stored another way): its length from its
    ends, straight or a circular arc through the change of heading between them."""
    a, b = ends
    chord = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
    turn = math.radians(abs(wrap_deg(math.degrees(a["a"] - b["a"]) - 180)))
    return chord if turn < 1e-6 else chord * (turn / 2) / math.sin(turn / 2)


def _heading(e):
    return math.degrees(e["a"])


def classify(ends) -> dict:
    """{kind, ...} from a part's ends. kind: end (a buffer stop); track; turnout (points, straight, diverging end indices, hand L/R,
    curved); threeway (points); double_crossover; crossing (diamond or slip)."""
    xy = [(e["x"], e["y"]) for e in ends]
    if len(ends) == 2:
        return dict(kind="track")
    if len(ends) == 3:
        far = [sum(math.dist(xy[i], xy[j]) for j in range(3)) for i in range(3)]
        p = max(range(3), key=far.__getitem__)
        legs = [i for i in range(3) if i != p]
        back = _heading(ends[p]) + 180
        s, dv = sorted(legs, key=lambda i: abs(wrap_deg(_heading(ends[i]) - back)))
        (sx, sy), (dx, dy) = [(xy[i][0] - xy[p][0], xy[i][1] - xy[p][1]) for i in (s, dv)]
        hand = "R" if sx * dy - sy * dx > 0 else "L"       # y grows down: clockwise on screen is to the right
        curved = abs(wrap_deg(_heading(ends[s]) - back)) > PARALLEL_DEG
        return dict(kind="turnout", points=p, straight=s, diverging=dv, hand=hand, curved=curved)
    if len(ends) == 1:
        return dict(kind="end")
    h = [_heading(e) for e in ends]
    near = lambda u, v, tol: abs(wrap_deg(u - v)) < tol                                   # noqa: E731
    for p in range(4):                  # a three-way: the other three leave the way the points end faces away
        if all(near(h[i], h[p] + 180, 45) for i in range(4) if i != p):
            return dict(kind="threeway", points=p)
    for a, b, c, e in ((0, 1, 2, 3), (0, 2, 1, 3), (0, 3, 1, 2)):
        if near(h[a], h[b], PARALLEL_DEG) and near(h[c], h[e], PARALLEL_DEG) and near(h[a], h[c] + 180, PARALLEL_DEG):
            return dict(kind="double_crossover")
    return dict(kind="crossing")


def _facing(e, f):
    """Do two ends point at each other, as joined ends do?"""
    return abs(wrap_deg(math.degrees(e["a"] - f["a"]))) > 135


def joins(parts):
    """(links [(part, end, part, end)], free [(part, end)]). Ends join when they meet in plan and height: on one spot
    (SNAP_CM), or, for ends still free, facing each other within JOIN_CM, the closest first."""
    ends = [(p["index"], k, e) for p in parts for k, e in enumerate(p["ends"])]
    cell = lambda e: (math.floor(e["x"] / 1), math.floor(e["y"] / 1))          # noqa: E731
    grid = collections.defaultdict(list)
    for t in ends:
        grid[cell(t[2])].append(t)
    links, degree, wide = [], collections.Counter(), []
    for i, k, e in ends:
        cx, cy = cell(e)
        for gx in (cx - 1, cx, cx + 1):
            for gy in (cy - 1, cy, cy + 1):
                for j, m, f in grid[(gx, gy)]:
                    if (j, m) <= (i, k):
                        continue
                    gap = math.hypot(e["x"] - f["x"], e["y"] - f["y"])
                    if gap >= max(SNAP_CM, JOIN_CM) or abs(e["z"] - f["z"]) >= JOIN_DZ_CM:
                        continue
                    if gap >= SNAP_CM:
                        if i != j and _facing(e, f):
                            wide.append((gap, i, k, j, m))
                    else:
                        links.append((i, k, j, m))
                        degree[(i, k)] += 1
                        degree[(j, m)] += 1
    crowded = [t for t, n in degree.items() if n > 1]
    if crowded:
        raise PlanError(f"more than two track ends meet at one spot: {crowded}")
    for _, i, k, j, m in sorted(wide):
        if not degree[(i, k)] and not degree[(j, m)]:
            links.append((i, k, j, m))
            degree[(i, k)] += 1
            degree[(j, m)] += 1
    free = [(i, k) for i, k, _ in ends if not degree[(i, k)]]
    return links, free


def components(parts, links):
    root = list(range(len(parts)))

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x
    for a, _, b, _ in links:
        root[find(a)] = find(b)
    groups = collections.defaultdict(list)
    for p in parts:
        groups[find(p["index"])].append(p["index"])
    return sorted(groups.values(), key=len, reverse=True)


def runs(parts, links):
    """Switch-to-switch runs: [(part, end, part or None, end or None, cm)] from every end of every part with three or
    more ends, through two-ended parts, to the next such part or a free end; each run once from each side. cm adds up
    the two-ended parts' `cm` between the switches' ends (flex along its curve, fixed parts from their ends); the
    switches themselves add nothing."""
    nbr = {}
    for a, ka, b, kb in links:
        nbr[(a, ka)], nbr[(b, kb)] = (b, kb), (a, ka)
    out = []
    for p in parts:
        if len(p["ends"]) < 3:
            continue
        for k in range(len(p["ends"])):
            here, cm, seen = (p["index"], k), 0.0, 0
            while here in nbr:
                j, m = nbr[here]
                q = parts[j]
                if len(q["ends"]) == 1:                     # a buffer stop ends the run as a track end does
                    out.append((p["index"], k, None, None, cm))
                    break
                if len(q["ends"]) != 2:
                    out.append((p["index"], k, j, m, cm))
                    break
                cm += q["cm"] or 0.0
                here, seen = (j, 1 - m), seen + 1
                if seen > len(parts):
                    raise PlanError(f"a run from part {p['index']} loops without reaching a switch")
            else:
                out.append((p["index"], k, None, None, cm))
    return out


def level_cuts(parts, links, cut_z) -> list[dict]:
    """The switch-to-switch runs that climb through height `cut_z` (a helix between two levels), once each:
    {low: (part, end), high: (part, end), low_cm, high_cm, low_ends, high_ends}, the run's length on each side of the
    cut, low the side below it, and the end points of the switch on each side. A run crosses the cut inside one of its
    flex pieces; the share of that piece on each side is taken in proportion to its height, as a piece's grade is even
    along it."""
    nbr = {}
    for a, ka, b, kb in links:
        nbr[(a, ka)], nbr[(b, kb)] = (b, kb), (a, ka)
    out = []
    for p, k, q, m, cm in runs(parts, links):
        if q is None or not parts[p]["ends"][k]["z"] < cut_z < parts[q]["ends"][m]["z"]:
            continue
        here, low_cm, at, crossings = (p, k), 0.0, None, 0
        while True:
            j, mm = nbr[here]
            part = parts[j]
            if len(part["ends"]) != 2:
                break
            za, zb, length = part["ends"][mm]["z"], part["ends"][1 - mm]["z"], part["cm"] or 0.0
            if za <= cut_z < zb or zb <= cut_z < za:
                crossings += 1
                if za <= cut_z < zb:
                    at = low_cm + length * (cut_z - za) / (zb - za)
            low_cm += length
            here = (j, 1 - mm)
        if crossings != 1 or at is None:
            raise PlanError(f"the run from part {p} to part {q} crosses {cut_z} cm {crossings} times inside its pieces; "
                            "it must climb through it once, inside one piece: choose another cut height")
        out.append(dict(low=(p, k), high=(q, m), low_cm=at, high_cm=cm - at,
                        low_ends=parts[p]["ends"], high_ends=parts[q]["ends"]))
    return out


def check_graph(graph, name="the graph"):
    """Stop unless `graph` has the shape of a plan graph (`schematic plan` output) as add_cut_stubs uses it."""
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), dict) or not isinstance(graph.get("edges"), list):
        raise PlanError(f"{name} is not a plan graph: it needs an object of nodes and a list of edges")
    for n, d in graph["nodes"].items():
        if not isinstance(d, dict) or "kind" not in d:
            raise PlanError(f"{name}: node {n!r} has no kind")
        if d["kind"] == "switch" and not (isinstance(d.get("xy"), list) and len(d["xy"]) == 2):
            raise PlanError(f"{name}: switch {n!r} has no xy")
    for e in graph["edges"]:
        missing = [k for k in ("u", "up", "v", "vp") if not isinstance(e, dict) or k not in e]
        if missing:
            raise PlanError(f"{name}: an edge lacks {', '.join(missing)}")
        if e["u"] not in graph["nodes"] or e["v"] not in graph["nodes"]:
            raise PlanError(f"{name}: edge {e.get('id')!r} joins a node the graph does not have")


def _leg_of_end(node, ends, k):
    """The leg (A, B or C) of a graph's switch that end `k` of its part is: the way of pairing the part's three ends
    with the legs' directions that turns them least."""
    return "ABC"[pair_legs([node["dirs"][p] for p in "ABC"], ends)[1].index(k)]


def add_cut_stubs(graph, cuts, cut_z):
    """Give each switch in a plugin graph (`schematic plan` output) whose run leaves its level through the cut the
    track up to the cut: a track end `CUT:T<n>` (marked `cut` with the height) at the end of a new edge as long as
    the run's share on that side. The graph's switch is found by its T label; the runs through the cut must be the legs
    it lacks. A switch with several such runs gets an end for each, `CUT:T<n><leg>`, told apart by the way the part's
    ends lie. Returns the T labels given a stub, once per run."""
    check_graph(graph)
    N, edges = graph["nodes"], graph["edges"]
    by_t = {d["label"]: n for n, d in N.items() if d["kind"] == "switch" and d.get("label", "").startswith("T")}
    used = collections.defaultdict(set)
    for e in edges:
        used[e["u"]].add(e["up"])
        used[e["v"]].add(e["vp"])
    done = []
    like = graph.get("like")           # plan --like: the stubs of an earlier graph, to add them as it had them
    old = {(s["node"], s["port"]): s for s in like["stubs"]} if like else {}
    runs_at = collections.Counter(c[side][0] for c in cuts for side in ("low", "high"))
    lacks = {n: sorted({"A", "B", "C"} - used[n]) for n in by_t.values()}
    for c in cuts:
        for side, cm in (("low", c["low_cm"]), ("high", c["high_cm"])):
            t = f"T{c[side][0]}"
            n = by_t.get(t)
            if n is None:
                continue
            ends, count = c.get(f"{side}_ends"), runs_at[c[side][0]]
            top, z = max((e["z"] for e in ends), default=None) if ends else None, N[n].get("z")
            if top is not None and z is not None and abs(top - z) > JOIN_DZ_CM:
                raise PlanError(f"{t} is at {z} cm in the graph but part {c[side][0]} of this plan is at {top:.1f} cm: "
                                "the graph's part numbers are not this file's (AnyRail numbers the parts anew on every "
                                "save); write the parts list from this file and read the graph again with it")
            if len(lacks[n]) != count:
                raise PlanError(f"{t} should lack {count} leg{'s' * (count > 1)} (its run{'s' * (count > 1)} through the "
                                f"{cut_z} cm cut) but lacks {lacks[n] or 'none'}")
            leg = lacks[n][0]
            if count > 1:
                if not ends or len(ends) != 3 or not all(N[n].get("dirs", {}).get(p) for p in "ABC"):
                    raise PlanError(f"{t} has {count} runs through the {cut_z} cm cut, and without the directions of its "
                                    "three legs they cannot be told apart")
                leg = _leg_of_end(N[n], ends, c[side][1])
                if leg not in lacks[n] or leg in used[n]:
                    raise PlanError(f"{t}: its run through the {cut_z} cm cut leaves by leg {leg}, but the graph has other "
                                    "track there: the switch does not lie as in this plan")
            end = f"CUT:{t}{leg if count > 1 else ''}"
            was = old.pop((n, leg), None)
            taken = {e["id"] for e in edges} | set(like["edges"] if like else ())    # plan --like leaves gaps
            k = len(edges)
            while f"e{k}" in taken:
                k += 1
            eid = was["id"] if was else f"e{k}"
            if like:
                held = {s["end"] for s in like["stubs"]}
                if was:
                    end = was["end"]
                else:
                    while end in N or end in held:
                        end += "n"
            if end in N or any(e["id"] == eid for e in edges):
                raise PlanError(f"{t} already has a cut stub, or its id {eid} is in use")
            way = N[n].get("dirs", {}).get(leg)                  # set the end a little way out along that leg
            if not way:
                raise PlanError(f"{t} has no direction for its leg {leg}, so its cut stub has nowhere to go")
            xy = [round(N[n]["xy"][i] + STUB_PX * way[i], 2) for i in (0, 1)]
            N[end] = dict(kind="end", label="", xy=xy, district=N[n].get("district", ""), cut=cut_z)
            u, up, v, vp = (end, "E", n, leg) if was and was["end_is_u"] else (n, leg, end, "E")
            edges.append(dict(u=u, up=up, v=v, vp=vp, names=[], cm=round(cm, 1), link=False, main=False,
                              district=N[n].get("district", ""), hidden=False, id=eid))
            used[n].add(leg)
            done.append(t)
    if like:                # what another cut height adds is still to come
        like_order(graph, like["nodes"], like["edges"])
        like["stubs"] = list(old.values())
        for node, port in old:
            print(f"warning: like: the old cut stub of {node} leg {port} is not added yet: it stays in the graph's "
                  "`like` key for another cut height, or no run leaves that leg now", file=sys.stderr)
        if not old:
            del graph["like"]
    return done


def stub_graphs(parts, cut_z, graphs) -> list[str]:
    """add_cut_stubs on every graph, in memory; stops unless each side of every run through the cut got its stub in
    exactly one graph (a side at a junction no graph labels, such as a three-way half, would lose its helix share)."""
    links, _ = joins(parts)
    cuts = level_cuts(parts, links, cut_z)
    given = [t for g in graphs for t in add_cut_stubs(g, cuts, cut_z)]
    sides = [f"T{c[side][0]}" for c in cuts for side in ("low", "high")]
    if sorted(given) != sorted(sides):
        raise PlanError(f"the runs through {cut_z} cm end at {', '.join(sides) or 'no switch'}, but the graphs gave "
                        f"stubs at {', '.join(given) or 'none'}: each side must be one graph's switch")
    return given


def parts_list(parts) -> list[dict]:
    """The parts list the schematic-maps plugin reads (`plan --parts`): name and end points' x, y, z, in file order."""
    return [{"name": p["name"], "eps": [{k: e[k] for k in "xyz"} for e in p["ends"]]} for p in parts]


def report(parts) -> list[str]:
    links, free = joins(parts)
    comp = components(parts, links)
    comp = [c for c in comp if not parts[c[0]].get("out")]
    gone = sum(1 for p in parts if p.get("out"))
    lines = [f"{len(parts) - gone} track parts{f' ({gone} left out)' if gone else ''}, {sum(len(p['ends']) for p in parts)} ends, {len(links)} joins, "
             f"{len(free)} free ends, {len(comp)} connected piece(s): {[len(c) for c in comp[:6]]}"]
    kinds = collections.Counter((p["kind"], p.get("hand"), p.get("curved")) for p in parts
                                if p["kind"] not in ("track", "end", "out"))
    guessed = sum(1 for p in parts if len(p["ends"]) == 2 and not p["curve"])
    lines.append(f"two-ended parts measured from their ends (no curve in the file): {guessed}")
    wide = [(i, j, round(gap, 2)) for i, k, j, m in links
            if (gap := math.hypot(*(parts[i]["ends"][k][c] - parts[j]["ends"][m][c] for c in "xy"))) >= SNAP_CM]
    lines.append(f"joined though {SNAP_CM} to {JOIN_CM} cm apart (part, part, cm): {wide or 'none'}")
    lines.append("switches: " + ", ".join(f"{k[0]}{' ' + k[1] if k[1] else ''}{' curved' if k[2] else ''} x{n}"
                                          for k, n in sorted(kinds.items(), key=str)))
    z = collections.Counter(round(e["z"], 2) for p in parts for e in p["ends"])
    lines.append("ends by height (cm): " + ", ".join(f"{h} x{n}" for h, n in z.most_common(8)))
    sw = collections.Counter(round(p["ends"][0]["z"], 2) for p in parts if len(p["ends"]) > 2)
    lines.append("switches by height (cm): " + ", ".join(f"{h} x{n}" for h, n in sorted(sw.items())))
    tilted = [p["index"] for p in parts if len(p["ends"]) > 2
              and max(e["z"] for e in p["ends"]) - min(e["z"] for e in p["ends"]) > LEVEL_CM]
    on = lambda i: f" ({parts[i]['layer']})" if parts[i].get("layer") else ""          # noqa: E731
    lines.append(f"switches not level: {', '.join(f'T{i}{on(i)}' for i in tilted) or 'none'}")
    grades = sorted(((100 * abs(p["ends"][0]["z"] - p["ends"][1]["z"]) / p["cm"], p["index"]) for p in parts
                     if p["cm"] and abs(p["ends"][0]["z"] - p["ends"][1]["z"]) > LEVEL_CM), reverse=True)
    lines.append(f"sloped two-ended pieces: {len(grades)}, steepest " +
                 ", ".join(f"T{i} {g:.2f}%{on(i)}" for g, i in grades[:5]) if grades else "sloped two-ended pieces: none")
    near, seen = [], set()
    for i, k in free:                   # a free end close to another end that faces it, once per pair
        e = parts[i]["ends"][k]
        for q in parts:
            for m, f in enumerate(q["ends"]):
                pair = frozenset(((i, k), (q["index"], m)))
                if q["index"] == i or pair in seen:
                    continue
                dist = math.hypot(e["x"] - f["x"], e["y"] - f["y"])
                if dist < NEAR_MISS_CM and _facing(e, f) and abs(e["z"] - f["z"]) < JOIN_DZ_CM:
                    seen.add(pair)
                    near.append((i, q["index"], round(dist, 2), round(f["z"] - e["z"], 2)))
    lines.append(f"free ends within {NEAR_MISS_CM} cm of another end facing them at the same height: {near or 'none'}")
    for i, j, gap, _ in near:
        if parts[i].get("layer") or parts[j].get("layer"):
            lines.append(f"  near miss {gap} cm: T{i}{on(i)} and T{j}{on(j)}")
    return lines

