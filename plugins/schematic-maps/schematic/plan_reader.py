"""Plan reader: AnyRail's "export to JMRI" XML to a logical track graph.

The export is a Layout Editor file holding only track: every turnout (and double crossover), the runs
between them, and the track ends. It has no heights and no switch numbers; both can come from a parts file
(see below), and the plan overrides rename and correct the rest.

Graph (a dict; save it as JSON):
  nodes: id -> {kind: switch|dx|end, label, xy, hand (+1 / -1), dirs {port: unit vector}, district, ...}
  edges: [{id, u, up, v, vp, names, cm, link, main, district, hidden}]   ports: A points, B straight, C
         diverging, E end (a double crossover has A, B, C, D)

The section a track belongs to is the export's block name after its second underscore (AnyRail's section
name). `skip` keeps one group of sections: "+Name" keeps only track in sections whose name contains Name,
"Name" leaves it out. Two track ends on the same spot are one track drawn in two pieces and are joined.

The optional parts list is a list of plan parts, each {"eps": [{"x", "y", "z"}, ...]} in centimetres:
a part with three or more end points is a switch. Switches are matched to parts by position (with a
least-squares fit of offset and scale, since the export is not exactly to the plan's scale); a matched
switch is labelled T<index> and given the part's height `z`. `z_range` = (low, high) restricts the parts to
one group of heights, for plans that stack levels on top of each other.

Lengths (edge `cm`) are measured in export pixels and turned into centimetres at the export's scale. With a
parts list that scale is fitted: one factor for both axes, from every matched switch, so an export made at any
size gives plan lengths. The fit stops the run when the two axes disagree by more than SCALE_AXES_TOLERANCE (the
export is then not a uniform copy of the plan). Without parts the scale is PX_PER_CM, the size the exports read so
far were made at; the notes say which scale was used.
"""
import bisect
import collections
import itertools
import math
import statistics
import xml.etree.ElementTree as ET

PX_PER_CM = 12 / 2.54     # the exports read so far: 12 px per inch of plan (within 0.5 % of the fitted scale)
NEAR_CM = 5.0           # two free track ends this close that face each other are one track the plan did not snap
NEAR_ANGLE = 30         # degrees: each end's direction of travel must point at the other end within this
SCALE_AXES_TOLERANCE = 0.03     # largest relative difference between the x and y scale fitted against the parts
MATCH_CM = 4.0          # a switch this close to a plan part, once the scale is fitted, lines up with it
MATCH_REACH_CM = 5.0    # a switch takes its part's number from no farther off than this (real ones lie within 2 cm)
COINCIDE_CM = 1.5       # parts this much alike in distance from a switch lie over each other: their legs may decide
LEGS_TURN = 30          # ... when the farther part's legs, in all, turn this many degrees less from the switch's
MIN_MATCHED = 0.5       # fewer than this share lining up is no match: stop
PAIR_ANGLE = 1.5        # degrees: two switches on the export and two parts may be the same pair when they lie this alike
PAIR_BIN = 0.02         # the scales such pairs give are counted in steps of this ratio


class PlanError(ValueError):
    pass


def fit(a, b):
    """Least squares b = s * a + o: (s, o)."""
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    s = sum((p - ma) * (q - mb) for p, q in zip(a, b)) / sum((p - ma) ** 2 for p in a)
    return s, mb - s * ma


def spread(points):
    """Root mean square distance of `points` from their centre."""
    cx, cy = sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)
    return math.sqrt(sum((p[0] - cx) ** 2 + (p[1] - cy) ** 2 for p in points) / len(points))


def uniform_scale(matched):
    """One scale for both axes from [((x, y) on the export, (u, v) on the plan)]: least squares (x, y) = s (u, v) + o.
    Stops when the axes fitted alone disagree by more than SCALE_AXES_TOLERANCE, or the points are too few or too
    close together to fit."""
    if len(matched) < 3:
        raise PlanError(f"only {len(matched)} switches matched the parts; at least 3 are needed to fit the export's scale")
    mine, plan = [m for m, _ in matched], [p for _, p in matched]
    if min(spread(plan), spread(mine)) <= 0:
        raise PlanError("the matched switches all sit on one spot; the export's scale cannot be fitted")
    xs, ys = [p[0] for p in plan], [p[1] for p in plan]
    if len(set(xs)) < 2 or len(set(ys)) < 2:
        raise PlanError("the matched switches lie on one line; the export's scale cannot be fitted on both axes")
    sx, _ = fit(xs, [m[0] for m in mine])
    sy, _ = fit(ys, [m[1] for m in mine])
    cu, cv = sum(xs) / len(xs), sum(ys) / len(ys)
    cx, cy = sum(m[0] for m in mine) / len(mine), sum(m[1] for m in mine) / len(mine)
    s = (sum((u - cu) * (x - cx) + (v - cv) * (y - cy) for (x, y), (u, v) in matched) /
         sum((u - cu) ** 2 + (v - cv) ** 2 for _, (u, v) in matched))
    if s <= 0:
        raise PlanError(f"the export's fitted scale is {s:.4f}; it must be above 0 (is it the same plan?)")
    if abs(sx - sy) > SCALE_AXES_TOLERANCE * s:
        raise PlanError(f"the export is not a uniform copy of the plan: its x scale fits {sx:.4f} and its y scale "
                        f"{sy:.4f} times the parts, more than {SCALE_AXES_TOLERANCE:.0%} apart")
    return s


def part_centres(ends):
    """Where the export puts a part's centre, from its end points {x, y}: {1: (x, y), -1: (x, y)} for a switch of
    either hand. A turnout's is midway between its points and its straight end. Its end points do not say which leg is
    the straight one, but the switch's hand on the export does: the diverging leg lies to that side of it. Three ends
    in one line are centred between the outer two, any other part at the mean of its ends."""
    at = [(e["x"], e["y"]) for e in ends]
    if len(at) != 3:
        return dict.fromkeys((1, -1), (sum(x for x, _ in at) / len(at), sum(y for _, y in at) / len(at)))
    a = max(at, key=lambda p: sum(math.dist(p, q) for q in at))         # the points lie farthest from the other two
    b, c = (p for k, p in enumerate(at) if k != at.index(a))
    side = cross((b[0] - a[0], b[1] - a[1]), (c[0] - a[0], c[1] - a[1]))
    if abs(side) < 1e-6:
        outer = max(itertools.combinations(at, 2), key=lambda pq: math.dist(*pq))
        return dict.fromkeys((1, -1), midway(*outer))
    return {1: midway(a, b if side > 0 else c), -1: midway(a, c if side > 0 else b)}


def midway(p, q):
    return (p[0] + q[0]) / 2, (p[1] + q[1]) / 2


def pair_legs(ways, ends):
    """Pair a junction's leg directions `ways` with a part's end points so that they turn least from one another:
    (degrees turned in all, the end's index for each leg). Directions only: the export draws its symbols shorter than
    the parts are, so where its legs end says nothing."""
    want = [math.degrees(math.atan2(y, x)) for x, y in ways]

    def turned(order):
        spots = [(ends[i]["x"], ends[i]["y"]) for i in order]
        cx, cy = midway(*spots[:2]) if len(spots) == 3 else part_centres(ends)[1]       # legs A and B: a turnout's axis
        return sum(abs((math.degrees(math.atan2(y - cy, x - cx)) - w + 180) % 360 - 180)
                   for (x, y), w in zip(spots, want))
    return min((turned(order), order) for order in itertools.permutations(range(len(ends)), len(want)))


def match_at(mine, plan, seed):
    """Line up the export's switches `mine` [(node, x, y, hand)] (px) with the plan's `plan` [(part, centres by hand,
    z)] (cm, part_centres), looking at `seed` times the usual export size: ((x scale, x offset), (y scale, y offset), switches that line up, each with
    a part of its own), or None when too few do to fit a scale."""
    pts = [(x / PX_PER_CM / seed, y / PX_PER_CM / seed, hand) for _, x, y, hand in mine]
    grid = collections.defaultdict(list)
    for _, centres, _ in plan:
        for hand, (u, v) in centres.items():
            grid[(hand, math.floor(u / MATCH_CM), math.floor(v / MATCH_CM))].append((u, v))

    def on_a_part(a, b, hand):
        gx, gy = math.floor(a / MATCH_CM), math.floor(b / MATCH_CM)
        return any(math.hypot(a - u, b - v) < MATCH_CM for i in (gx - 1, gx, gx + 1) for j in (gy - 1, gy, gy + 1)
                   for u, v in grid.get((hand, i, j), ()))

    best = (-1, 0.0, 0.0)
    for x, y, hand in pts[:6]:
        for _, centres, _ in plan:
            ox, oy = x - centres[hand][0], y - centres[hand][1]
            hits = sum(on_a_part(a - ox, b - oy, h) for a, b, h in pts)
            if hits > best[0]:
                best = (hits, ox, oy)
    fx, fy = (1.0, best[1]), (1.0, best[2])

    def pairs(tol):
        out = []
        for x, y, hand in pts:
            dist, i, u, v = min(((math.hypot(x - (fx[0] * u + fx[1]), y - (fy[0] * v + fy[1])), i, u, v)
                                 for i, centres, _ in plan for u, v in (centres[hand],)), key=lambda t: t[0])
            if dist < tol:
                out.append((i, x, y, u, v))
        return out

    for tol in (MATCH_CM, 6, 6, MATCH_CM):      # the export is not exactly to the plan's scale: refit and rematch
        got = pairs(tol)
        if len(got) < 2 or len({g[3] for g in got}) < 2 or len({g[4] for g in got}) < 2:
            return None
        fx, fy = fit([g[3] for g in got], [g[1] for g in got]), fit([g[4] for g in got], [g[2] for g in got])
    return fx, fy, len({g[0] for g in pairs(MATCH_CM)})


def pair_scales(mine, plan):
    """The likeliest scales (times the usual export size) of the export, from pairs of switches: a pair on the export
    and a pair of parts that lie the same way may be the same two, and then their distances give the scale. The true
    scale comes up once per pair, whatever loose parts the plan holds besides, so the commonest few are returned."""
    def lie(a, b):
        return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))

    def apart(points):
        return [(math.dist(a, b), a, b) for i, a in enumerate(points) for b in points[i + 1:] if a != b]

    parts = [centres[1] for _, centres, _ in plan]        # either hand's will do: the fit makes good the difference
    known = sorted((lie(*ab), d) for d, a, b in apart(parts) for ab in ((a, b), (b, a)))
    angles = [a for a, _ in known]
    votes = collections.defaultdict(list)
    for d, a, b in sorted(apart([(x / PX_PER_CM, y / PX_PER_CM) for _, x, y, _ in mine]), reverse=True)[:300]:
        at = lie(a, b)
        for turn in (-360, 0, 360):             # -180 and 180 degrees are one way to lie
            lo = bisect.bisect_left(angles, at + turn - PAIR_ANGLE)
            for _, e in known[lo:bisect.bisect_right(angles, at + turn + PAIR_ANGLE)]:
                votes[round(math.log(d / e) / PAIR_BIN)].append(d / e)
    return [statistics.median(v) for _, v in sorted(votes.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:5]]


def best_match(mine, plan):
    """The scale at which most of the export's switches line up with the parts: (seed, x fit, y fit, how many), see
    match_at. The usual export size is tried first, then the size the spread of the two sets gives, then the sizes
    pairs of switches give; loose parts the export does not show spoil the second, not the others. Only a scale at which
    every switch lines up ends the search: evenly spaced switches line up in good part at a wrong one."""
    best, tried, most = None, [], min(len(mine), len(plan))

    def seeds():
        yield 1.0
        a, b = spread([(x, y) for _, x, y, _ in mine]) if mine else 0, spread([c[1] for _, c, _ in plan])
        if a > 0 and b > 0:
            yield a / b / PX_PER_CM
        yield from pair_scales(mine, plan)

    for seed in seeds():
        if any(abs(seed / s - 1) < 0.001 for s in tried):
            continue
        tried.append(seed)
        got = match_at(mine, plan, seed)
        if got and (best is None or got[2] > best[3]):
            best = (seed, *got)
        if best and best[3] >= most:
            break
    if best is None:
        raise PlanError("too few switches line up with parts.json to fit its scale; is it the same plan?")
    return best


def unit(dx, dy):
    n = math.hypot(dx, dy) or 1.0
    return [dx / n, dy / n]


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def number(el, attr):
    """The element's attribute as a finite number, or a PlanError naming the element and the attribute."""
    raw = el.get(attr)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        v = None
    if v is None or not math.isfinite(v):
        raise PlanError(f"{el.tag} {el.get('ident')!r}: {attr}={raw!r} is not a number")
    return v


def turnout_point(t, leg):
    """Where leg A, B, C or D of a <layoutturnout> meets its track, in export px. The export gives the centre and
    B and C; A is B (C on a crossover) mirrored through the centre, D is B mirrored."""
    cx, cy = number(t, "xcen"), number(t, "ycen")
    if leg == "B":
        return number(t, "xb"), number(t, "yb")
    if leg == "C":
        return number(t, "xc"), number(t, "yc")
    o = turnout_point(t, "B" if (leg == "A" and "XOVER" not in (t.get("type") or "")) else ("C" if leg == "A" else "B"))
    return 2 * cx - o[0], 2 * cy - o[1]


def join_free_ends(nodes, edges, end_dir, level=lambda a, b: True):
    """Join the track ends (in export px) that are one track drawn in two pieces: ends on one spot, then ends that
    face each other across a small gap (`end_dir`: the way each end faces). `level(a, b)` says whether two ends are at
    one height. Changes `nodes` and `edges`; returns how many pairs met and [{gap_px, xy}] of the gaps joined."""
    def merge(a, b, gap=0.0):
        at = {n: next(e for e in edges if n in (e["u"], e["v"])) for n in (a, b)}
        ea, eb = at[a], at[b]
        if ea is eb:            # one track with both ends free and meeting: a loop with no switch, left as it is
            return False
        for e, n in ((ea, a), (eb, b)):
            if e["u"] == n:
                e.update(u=e["v"], up=e["vp"], v=e["u"], vp=e["up"])
        edges.remove(eb)
        ea.update(v=eb["u"], vp=eb["up"], cm=ea["cm"] + eb["cm"] + gap, hidden=ea["hidden"] or eb["hidden"])
        del nodes[a], nodes[b]
        return True

    ends = [n for n, d in nodes.items() if d["kind"] == "end" and d.get("sub") != "cut"]
    joined = 0
    for i, a in enumerate(ends):
        for b in ends[i + 1:]:
            if (a in nodes and b in nodes and math.dist(nodes[a]["xy"], nodes[b]["xy"]) < 1.5 * PX_PER_CM
                    and level(a, b)):
                joined += merge(a, b)
    joins = []
    free = [n for n, d in nodes.items() if d["kind"] == "end" and d.get("sub") != "cut" and end_dir.get(n)]
    near = sorted((math.dist(nodes[a]["xy"], nodes[b]["xy"]), a, b) for i, a in enumerate(free) for b in free[i + 1:]
                  if math.dist(nodes[a]["xy"], nodes[b]["xy"]) <= NEAR_CM * PX_PER_CM and level(a, b))

    def toward(n, m):
        """Does the track at end n head at end m, within NEAR_ANGLE degrees?"""
        d = unit(nodes[m]["xy"][0] - nodes[n]["xy"][0], nodes[m]["xy"][1] - nodes[n]["xy"][1])
        return end_dir[n][0] * d[0] + end_dir[n][1] * d[1] >= math.cos(math.radians(NEAR_ANGLE))

    for gap, a, b in near:
        if a in nodes and b in nodes and toward(a, b) and toward(b, a):
            xy = [round(c, 1) for c in nodes[a]["xy"]]
            if merge(a, b, gap):
                joins.append(dict(gap_px=gap, xy=xy))
    return joined, joins


def filter_sections(nodes, edges, skip):
    """"+Name" keeps only the sections whose name contains Name; "Name" leaves them out."""
    if not skip:
        return nodes, edges
    only, text = skip.startswith("+"), skip.lstrip("+")
    drop = {n for n, d in nodes.items() if d["kind"] != "end" and (text in d.get("district", "")) != only}
    edges = [e for e in edges if e["u"] not in drop and e["v"] not in drop and (text in e["district"]) == only]
    return {n: d for n, d in nodes.items() if n not in drop}, edges


def keep_pieces(nodes, edges, skip, filtered):
    """Every connected piece with a switch and some track, only the largest of them after a filter; the switches
    are numbered top to bottom. Returns nodes, edges and the switch counts of the pieces a filter dropped."""
    parent = {n: n for n in nodes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        parent[find(e["u"])] = find(e["v"])
    size = collections.Counter(find(n) for n, d in nodes.items() if d["kind"] != "end")
    if not size:
        raise PlanError(f"no switches left after the section filter {skip!r}" if skip else "the export has no switches")
    keep = {g for g in size if any(find(e["u"]) == g for e in edges)}       # every piece with a switch and some track
    dropped = []
    if filtered and len(keep) > 1:     # a filtered read keeps the largest piece: the rest is the filter's cut
        big = max(keep, key=lambda g: size[g])
        dropped = sorted((size[g] for g in keep if g != big), reverse=True)
        keep = {big}
    nodes = {n: d for n, d in nodes.items() if find(n) in keep}
    edges = [e for e in edges if e["u"] in nodes]
    order = sorted((n for n, d in nodes.items() if d["kind"] != "end"), key=lambda n: (nodes[n]["xy"][1], nodes[n]["xy"][0]))
    for i, n in enumerate(order, 1):
        nodes[n]["label"] = str(i)
    return nodes, edges, dropped


def read(path, skip=None, parts=None, z_range=None, main_section="Mainline"):
    """The track graph of an AnyRail export; `parts` is the parts list (see above), not a file name."""
    panel = ET.parse(path).getroot().find("LayoutEditor")
    tos = {t.get("ident"): t for t in panel.iter("layoutturnout")}
    segs = {s.get("ident"): s for s in panel.iter("tracksegment")}
    pps = {p.get("ident"): p for p in panel.iter("positionablepoint")}
    others = {el.get("ident"): el for tag in ("levelxing", "layoutSlip", "layoutturntable") for el in panel.iter(tag)}
    nodes, portmap, edges, cuts, cut_ends, dangling, unplaced = {}, {}, [], {}, {}, set(), set()
    walked, end_dir = set(), {}      # track pieces a switch's track runs over; the way each free end faces (out of the track)
    pt = turnout_point

    for ident, t in tos.items():
        ty = t.get("type")
        district = (t.get("blockname") or "").split("_", 2)[-1]
        if ty in ("LH_TURNOUT", "RH_TURNOUT", "WYE_TURNOUT"):
            a, b, c = pt(t, "A"), pt(t, "B"), pt(t, "C")
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            nodes[ident] = dict(kind="switch", label="", xy=list(mid), district=district,
                                hand=1 if cross((b[0] - a[0], b[1] - a[1]), (c[0] - a[0], c[1] - a[1])) > 0 else -1,
                                dirs={k: unit(p[0] - mid[0], p[1] - mid[1]) for k, p in zip("ABC", (a, b, c))})
            for leg in "ABC":
                portmap[(ident, leg)] = (ident, leg)
        elif ty == "DOUBLE_XOVER":      # tracks A-B and D-C, both crossings
            a, b, c, d = (pt(t, leg) for leg in "ABCD")
            mid = (float(t.get("xcen")), float(t.get("ycen")))
            nodes[ident] = dict(kind="dx", label="", xy=list(mid), district=district,
                                hand=1 if cross((b[0] - a[0], b[1] - a[1]), (d[0] - a[0], d[1] - a[1])) > 0 else -1,
                                dirs={k: unit(p[0] - mid[0], p[1] - mid[1]) for k, p in zip("ABCD", (a, b, c, d))})
            for leg in "ABCD":
                portmap[(ident, leg)] = (ident, leg)
        elif ty in ("LH_XOVER", "RH_XOVER"):     # a single crossover: two turnouts joined by a short link
            a, b, c, d = (pt(t, leg) for leg in "ABCD")
            m1, m2 = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), ((c[0] + d[0]) / 2, (c[1] + d[1]) / 2)
            # The crossing route is A-C on a right-handed crossover and B-D on a left-handed one (the diagonal JMRI
            # draws slants that way on the default shape, and on a left-handed export). Each turnout has its points at
            # the leg that route starts from, goes straight to the other leg of its track, and the link joins the two.
            pa, pb = ((a, b), (c, d)) if ty == "RH_XOVER" else ((b, a), (d, c))      # (points leg, straight leg) per track
            legs = ("AB", "CD") if ty == "RH_XOVER" else ("BA", "DC")
            for k, (m, (p, q), far) in enumerate(((m1, pa, m2), (m2, pb, m1)), 1):
                nodes[f"{ident}.{k}"] = dict(
                    kind="switch", label="", xy=list(m), district=district, xover=ident,
                    hand=1 if cross((q[0] - p[0], q[1] - p[1]), (far[0] - p[0], far[1] - p[1])) > 0 else -1,
                    dirs={"A": unit(p[0] - m[0], p[1] - m[1]), "B": unit(q[0] - m[0], q[1] - m[1]),
                          "C": unit(far[0] - m[0], far[1] - m[1])})
                portmap[(ident, legs[k - 1][0])] = (f"{ident}.{k}", "A")
                portmap[(ident, legs[k - 1][1])] = (f"{ident}.{k}", "B")
            edges.append(dict(u=f"{ident}.1", up="C", v=f"{ident}.2", vp="C", names=[], cm=math.dist(m1, m2), link=False,
                              main=False, district=district, hidden=False))
        else:
            raise PlanError(f"unsupported turnout type {ty} at {ident}")

    def cut_reason(name):
        el = others.get(name)
        if el is None:
            return "part not read"
        if el.tag == "levelxing":
            return "level crossing (diamond) not read"
        if el.tag == "layoutturntable":
            return "turntable not read"
        return f"{(el.get('slipType') or 'slip').lower().replace('_', ' ')} not read"

    def num(el, attr):
        try:
            return number(el, attr)
        except PlanError:
            return None

    def cut_point(name, ty):
        """Where a leg of a part that is not read meets its track, in export px: the part's own leg point, or None
        when the export does not give it."""
        el = others.get(name)
        if el is None:
            return None
        cx, cy = num(el, "xcen"), num(el, "ycen")
        if cx is None or cy is None:
            return None
        if el.tag == "layoutturntable":
            ray = next((r for r in el.iter("raytrack") if r.get("index") == ty.rsplit("_", 1)[-1]), None)
            ang, r = (num(ray, "angle") if ray is not None else None), num(el, "radius")
            if ang is None or r is None:
                return cx, cy
            return cx + r * math.sin(math.radians(ang)), cy - r * math.cos(math.radians(ang))
        xa, ya, xb, yb = (num(el, k) for k in ("xa", "ya", "xb", "yb"))
        if None in (xa, ya, xb, yb):
            return cx, cy
        return {"A": (xa, ya), "B": (xb, yb), "C": (2 * cx - xa, 2 * cy - ya),
                "D": (2 * cx - xb, 2 * cy - yb)}.get(ty[-1], (cx, cy))

    def where(name, ty):
        """The leg's point in export px, or None when the export does not place it."""
        if not name or not ty:
            return None
        if ty.startswith("TURNOUT") and (name, ty[-1]) in portmap:
            return pt(tos[name], ty[-1])
        if name in pps:
            p = pps[name]
            return number(p, "x"), number(p, "y")
        if name in tos:
            return pt(tos[name], ty[-1])
        return cut_point(name, ty)

    def seg_pts(s):
        """The segment's known points in order (an end the export does not place is left out)."""
        ends = [where(s.get("connect1name"), s.get("type1")), where(s.get("connect2name"), s.get("type2"))]
        if None in ends:
            unplaced.add(next(s.get(f"connect{i + 1}name") for i, e in enumerate(ends) if e is None))
        mid = [(float(c.get("x")), float(c.get("y"))) for c in s.iter("controlpoint")]
        return [p for p in [ends[0]] + mid + [ends[1]] if p is not None], None in ends

    def seg_px(s):
        pts, partial = seg_pts(s)
        chord = math.dist(pts[0], pts[-1]) if pts else 0.0
        poly = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
        px = (chord + poly) / 2      # a Bezier lies between its chord and its control polygon
        return max(px, PX_PER_CM) if partial else px     # a missing end leaves a stub of about a centimetre at least

    def ends_of(s):
        return [(s.get("connect1name"), s.get("type1")), (s.get("connect2name"), s.get("type2"))]

    def facing(seg, n):
        """The unit direction the track leaves `seg` at its end `n`, or None when the export does not place enough of it."""
        pts, partial = seg_pts(seg)
        if partial or len(pts) < 2:
            return None
        end2 = seg.get("connect2name") == n
        (x1, y1), (x0, y0) = (pts[-1], pts[-2]) if end2 else (pts[0], pts[1])
        dx, dy = x1 - x0, y1 - y0
        if len(pts) == 2 and seg.get("arc") == "yes" and seg.get("circle") == "yes" and num(seg, "angle"):
            # a circular arc leaves each end half its angle off its chord, to the side the arc bulges (flip says which)
            turn = math.radians(num(seg, "angle")) / 2 * (-1 if seg.get("flip") == "yes" else 1) * (1 if end2 else -1)
            dx, dy = dx * math.cos(turn) - dy * math.sin(turn), dx * math.sin(turn) + dy * math.cos(turn)
        return unit(dx, dy)

    def follow(seg, frm):
        px, blocks, dashed = seg_px(seg), [seg.get("blockname")], seg.get("dashed") == "yes"
        walked.add(seg.get("ident"))
        while True:
            n, ty = next(e for e in ends_of(seg) if e[0] != frm)
            if ty.startswith("TURNOUT") and (n, ty[-1]) in portmap:
                return portmap[(n, ty[-1])], px, blocks, dashed
            pp = pps.get(n)
            if pp is None:          # a crossing, slip, turntable or odd turnout: the track is cut here
                cuts.setdefault(n, cut_reason(n))
                key = f"END:{n}:{ty}"
                known = seg_pts(seg)[0]        # a part with no position: the end sits where its track last was known
                cut_ends[key] = list(cut_point(n, ty) or (known[-1] if known else (0.0, 0.0)))
                return (key, "E"), px, blocks, dashed
            nxt = [x for x in (pp.get("connect1name"), pp.get("connect2name")) if x and x != seg.get("ident")]
            if nxt and nxt[0] not in segs:      # the export names a track piece it does not hold: the track ends here
                dangling.add(n)
                nxt = []
            if pp.get("type") == "END_BUMPER" or not nxt:
                end_dir["END:" + n] = facing(seg, n)
                return ("END:" + n, "E"), px, blocks, dashed
            frm, seg = n, segs[nxt[0]]
            walked.add(seg.get("ident"))
            px += seg_px(seg)
            dashed = dashed or seg.get("dashed") == "yes"
            if seg.get("blockname") != blocks[-1]:
                blocks.append(seg.get("blockname"))

    seen = set()
    for s in segs.values():
        for n, ty in ends_of(s):
            if not ty.startswith("TURNOUT") or (n, ty[-1]) not in portmap or portmap[(n, ty[-1])] in seen:
                continue
            start = portmap[(n, ty[-1])]
            (v, vp), px, blocks, dashed = follow(s, n)
            seen.update((start, (v, vp)))
            if v in cut_ends:
                nodes[v] = dict(kind="end", sub="cut", label="", xy=cut_ends[v])
            elif v.startswith("END:"):
                ex, ey = float(pps[v[4:]].get("x")), float(pps[v[4:]].get("y"))
                nodes[v] = dict(kind="end", sub="bumper", label="", xy=[ex, ey])
            district = collections.Counter(b for b in blocks if b).most_common(1)
            district = district[0][0].split("_", 2)[-1] if district else ""
            edges.append(dict(u=start[0], up=start[1], v=v, vp=vp, names=[], cm=px, link=False,
                              main=main_section in district, district=district, hidden=dashed))

    joined, joins = join_free_ends(nodes, edges, end_dir)
    nodes, edges = filter_sections(nodes, edges, skip)
    nodes, edges, dropped = keep_pieces(nodes, edges, skip, bool(skip or z_range))
    order = sorted((n for n, d in nodes.items() if d["kind"] != "end"), key=lambda n: int(nodes[n]["label"]))
    notes = [f"joined {joined} pairs of track ends that met"]
    px_per_cm = PX_PER_CM
    if parts:           # label junctions with the plan's part numbers and heights
        plan = []
        for i, p in enumerate(parts):
            e = [q for q in p["eps"] if abs(q["x"]) < 5000]
            if len(e) >= 3 and (z_range is None or z_range[0] <= max(q["z"] for q in e) <= z_range[1]):
                plan.append((i, part_centres(e), max(q["z"] for q in e)))
        if not plan:
            raise PlanError("no switch parts in parts.json" + (f" within heights {z_range}" if z_range else ""))
        mine = [(n, *nodes[n]["xy"], nodes[n]["hand"]) for n in order if "xover" not in nodes[n]]
        # a single crossover is two nodes but one part: not matched
        seed, (sx, ox), (sy, oy), count = best_match(mine, plan)
        most = min(len(mine), len(plan))
        if count < MIN_MATCHED * most:
            raise PlanError(f"only {count} of the export's {len(mine)} switches line up with the {len(plan)} switches of "
                            "the parts list, too few to trust its scale, numbers or heights. Check that the export and "
                            "the parts come from the same save of the plan, and that the sections and heights kept "
                            "cover the same track")
        mine = [(n, x / PX_PER_CM / seed, y / PX_PER_CM / seed, hand) for n, x, y, hand in mine]
        mine_xy = {n: (x, y) for n, x, y, _ in mine}
        plan_xy = {i: centres for i, centres, _ in plan}
        near_parts = {n: sorted((math.hypot(x - (sx * u + ox), y - (sy * v + oy)), i, z)
                                for i, centres, z in plan for u, v in (centres[hand],))
                      for n, x, y, hand in mine}

        cand = []
        for n, near in near_parts.items():
            close = [c for c in near if c[0] <= MATCH_REACH_CM]
            ways = list(nodes[n]["dirs"].values())
            # parts lying over each other (two levels): another whose legs lie much better. A part with fewer ends than
            # the junction has legs (a turnout over a double crossover) cannot be it
            turned = {c: pair_legs(ways, parts[c[1]]["eps"])[0] for c in close
                      if c[0] <= close[0][0] + COINCIDE_CM and len(parts[c[1]]["eps"]) >= len(ways)}
            best = min(turned, key=turned.get, default=None)
            if best and turned[best] + LEGS_TURN < turned.get(close[0], math.inf):
                close.remove(best)
                close.insert(0, best)
            cand += [(rank, dist, n, i, z) for rank, (dist, i, z) in enumerate(close)]
        used_n, used_i, hits, matched = set(), set(), 0, []
        for _, dist, n, i, z in sorted(cand):   # best fit first, then nearest; one plan part per junction
            if n in used_n or i in used_i:
                continue
            used_n.add(n)
            used_i.add(i)
            hits += 1
            nodes[n]["label"], nodes[n]["z"] = f"T{i}", round(z, 1)
            matched.append((mine_xy[n], plan_xy[i][nodes[n]["hand"]]))
        px_per_cm = PX_PER_CM * seed * uniform_scale(matched)
        notes.append(f"scale correction {round(sx, 4)} {round(sy, 4)}")
        notes.append(f"matched {hits} of {len(mine)} junctions to plan parts")
        notes.append(f"lengths at {px_per_cm:.4f} px per cm, fitted to the parts" +
                     (f" (export searched at {seed:.3f} times the usual size)" if seed != 1.0 else ""))
    else:
        notes.append(f"lengths at {px_per_cm:.4f} px per cm, the usual export size (no parts to fit it to)")
    for j in joins:
        j["gap_cm"] = round(j.pop("gap_px") / px_per_cm, 1)
        notes.append(f"joined two track ends {j['gap_cm']} cm apart that face each other")
    why = "cut off by the section filter" if skip else "outside the heights"
    notes += [f"left out: piece of {k} switches, {why}" for k in dropped]
    for e in edges:     # `cm` held export pixels until the scale was known
        e["cm"] = round(e["cm"] / px_per_cm, 1)
    for i, e in enumerate(edges):
        e["id"] = f"e{i}"
    kinds = collections.Counter(d["kind"] for d in nodes.values())
    notes.append(f"{dict(kinds)} {len(edges)} edges; districts: "
                 f"{dict(collections.Counter(e['district'] for e in edges).most_common())}")
    cut_list = [dict(part=n, reason=r, ends=sum(k.startswith(f"END:{n}:") and k in nodes for k in cut_ends))
                for n, r in sorted(cuts.items())]
    for c in cut_list:
        notes.append(f"track cut at {c['part']}: {c['reason']} ({c['ends']} track ends left)")
    if unplaced:
        notes.append(f"position unknown for {len(unplaced)} track parts the export does not place; "
                     "their track ends where it was last known")
    if dangling:
        notes.append(f"{len(dangling)} track points name a track piece the export does not hold; the track ends there")
    def bare_pieces():
        """Track no switch's track runs over, grouped into pieces by the points they share: [{cm, segments}]."""
        rest = [s for i, s in segs.items() if i not in walked]
        parent, fresh = {}, iter(range(10 ** 9))

        def end(s, i):      # an end the export does not name is its own point
            return s.get(f"connect{i}name") or f"?{next(fresh)}"

        def root(x):
            while parent.setdefault(x, x) != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        ends = {id(s): (end(s, 1), end(s, 2)) for s in rest}
        for s in rest:
            parent[root(ends[id(s)][0])] = root(ends[id(s)][1])
        pieces = {}
        for s in rest:
            p = pieces.setdefault(root(ends[id(s)][0]), dict(cm=0.0, segments=0))
            p["cm"] += seg_px(s) / px_per_cm
            p["segments"] += 1
        return [dict(cm=round(p["cm"], 1), segments=p["segments"]) for p in sorted(pieces.values(), key=lambda p: -p["cm"])]

    out = dict(nodes=nodes, edges=edges, notes=notes, cuts=cut_list)
    if joins:
        out["joins"] = joins
    if dropped:
        out["dropped"] = [dict(switches=k) for k in dropped]
    left = [] if (skip or z_range) else bare_pieces()      # a filtered read leaves track out on purpose
    if left:
        out["left_out"] = left
        notes += [f"left out: a piece with no switches, {p['cm']} cm of track" for p in left]
    return out
