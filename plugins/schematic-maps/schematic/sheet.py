"""Sheet: the single entry point. Plan graphs plus the layer files in one folder become bands and one SVG page.

    inputs = [("plan_a.json", "yard"), ("plan_b.json", "main")]     # (graph, name of its layer files)
    sheet = build(inputs, data_dir)
    sheet.write("out.svg")

Every input is treated the same way: its layer files are read (layers.py), its plan overrides are applied,
its helix tracks and main route are marked, and a graph that has `levels` in its overrides is cut into one
band per level. The options of the last input also set the page (title, band order, widths), unless a
`sheet.preferences.json` is present, which is merged over them.
"""
import copy
import json
import pickle
from pathlib import Path

from . import (align, along, cache, columns, direction, draw, edits, helix_sides, layers, layout, mileposts, mirror,
               offsets, sides, stations, tags)
from .core import SchematicError, helix_order
from .draw import DEFAULTS

ROOM_ROUNDS = 3     # how many times labels may claim more room before the sheet is drawn as it stands


class Sheet:
    def __init__(self, bands, opts, log):
        self.bands, self.opts, self.log = bands, opts, log
        self._svg = None

    def svg(self):
        if self._svg is None:           # drawing is the slow part; the room check and write share one render
            self.log.extend(self.redraw())
        return self._svg

    def redraw(self):
        """Draw the page from the options as they are now; returns the fold lines (svg() logs the first drawing's)."""
        o = dict(self.opts, title=self.opts.get("system_title", self.opts["title"]), _folds=[])
        if any("aligned" in band for _, band, _ in self.bands):         # `align_column`: see what the page made of it
            o["_placed"] = []
        self._svg = draw.page_svg(self.bands, o)
        return o["_folds"] + (align.on_page(self.bands, o["_placed"]) if "_placed" in o else [])

    def write(self, out):
        Path(out).write_text(self.svg())

    def faults(self):
        """{band title: [drawing fault text]}: lines that cross or lie on top of each other."""
        return {title: layout.check(band) for title, band, _ in self.bands}


def options(name, data, preferences=True, hints=False):
    return dict(DEFAULTS, **layers.load(name, data, preferences, hints))


def mark_helix(g, opts):
    """Each helix switch named in layer 1 gets its longest track to a track end marked as the helix track."""
    N, side = g["nodes"], opts.get("helix_side", "west")
    each = isinstance(side, dict)       # a side for each helix track: helix_sides.mark writes them all
    switches = helix_sides.switches(g, side) if each else {}        # read before the tracks take their helix names
    for ref, name in opts.get("helix", {}).items():
        sw = edits.by_label(g, ref)
        ends = [(e, e["v"] if e["u"] == sw else e["u"]) for e in g["edges"] if sw in (e["u"], e["v"])]
        ends = [(e, n) for e, n in ends if N[n]["kind"] == "end"]
        if not ends:
            continue
        e, end = max(ends, key=lambda t: t[0]["cm"])
        e["names"], e["main"] = [name], True
        N[end].update(sub="helix", to=opts.get("helix_to", ""), side=None if each else side)
    if each:
        helix_sides.mark(g, side, switches)
    elif opts.get("helix_side"):       # helix ends made by an `end` edit take the level's helix side too
        for d in N.values():
            if d["kind"] == "end" and d.get("sub") == "helix" and not d.get("side"):
                d["side"] = opts["helix_side"]


def mark_ways(g, specs):
    """Layer 1 `track_directions`: [from, to] is a track trains run one way on, from switch `from` toward `to`;
    [a, b, "both"] runs both ways. The way rides on the track through the cut into levels and folds."""
    for spec in specs:
        extra = list(spec[2:]) if isinstance(spec, list) else []
        both = extra[:1] == ["both"]
        rest = extra[1:] if both else extra
        port = rest[0] if rest else None
        if not isinstance(spec, list) or len(spec) < 2 or len(rest) > 1 or port not in (None, "A", "B", "C", "D"):
            raise SchematicError('track_directions entry must be [from, to], [from, to, leg] or [a, b, "both"(, leg)], '
                                 f"leg being the switch leg at the first switch (A to D), not {spec!r}")
        e, n0, n1 = edits.edge_between(g, str(spec[0]), str(spec[1]), port, unique=True)
        e["way"] = "both" if both else (n0, n1)


def level_bands(g, opts, level_name):
    """[(title, subgraph)] for one input: cut into levels when layer 1 says how, else one band for each piece of track."""
    if opts.get("levels") and opts["levels"].get("bands"):
        out, seen = [], {}
        for title, sub in edits.split_levels(g, opts["levels"]):      # two pieces on one level keep their titles apart
            seen[title] = seen.get(title, 0) + 1
            out.append((title if seen[title] == 1 else f"{title}, piece {seen[title]}", sub))
        return out
    title = opts.get("level_title", level_name.replace("_", " ").capitalize() + " level")
    pieces = edits.split_pieces(g)      # pieces of track that do not join are one band each, the largest first
    return [(title if i == 0 else f"{title}, piece {i + 1}", sub) for i, sub in enumerate(pieces)]


def prepare(graph, opts, tracks):
    """One input's whole graph with its edits, helix tracks, main route and track directions applied."""
    opts["helix_tracks"] = tracks
    g = copy.deepcopy(graph if isinstance(graph, dict) else json.load(open(graph)))
    edits.apply_edits(g, opts["edits"])
    mark_helix(g, opts)
    if opts.get("main_route"):
        keep = {e["id"] for e in g["edges"] if e["names"] and e["main"]}
        edits.mark_main(g, opts["main_route"])
        for e in g["edges"]:
            e["main"] = e["main"] or e["id"] in keep
    mark_ways(g, opts.get("track_directions", ()))
    return g


def build_input(graph, name, opts, tracks, log, milepost=None, prepared=None):
    """The bands of one input: [(title, band, options)]. `milepost` is its table from mileposts.compute; `prepared` is
    the graph already through `prepare`, which is then copied rather than prepared again."""
    g = copy.deepcopy(prepared) if prepared is not None else prepare(graph, opts, tracks)
    opts["helix_tracks"] = tracks
    offsets.check_labels(g["nodes"], opts, name)        # `row_offset`: its shape and its switches, before any layout
    sides.check_labels(g["nodes"], opts, name)          # `switch_side`, likewise
    mirror.check_labels(g["nodes"], opts, name)         # `mirror`
    along.check_labels(g["nodes"], opts, name)          # and `column_offset`
    columns.mark_relabelled(g["nodes"], opts)
    draw.check_number_sides(g["nodes"], opts, name)     # `switch_number_side`
    columns.check_min_cells(opts, name)                 # `min_cells` to a bumper
    columns.check_shorten(opts, name)                   # `shorten`: its shape; check_run_hints says what it reaches
    rail = {}
    if opts.get("main_route") and (opts.get("facing_letters") or opts.get("direction_arrows")):
        rail, conflicts = direction.east(g, opts["main_route"], lambda r: edits.by_label(g, r))
        line = (f"{name}: main track turns back at " +
                ", ".join(sorted(g["nodes"][n].get("label") or n for n in conflicts)))
        if conflicts and line not in log:   # build_input runs again in each room round: say it once
            log.append(line)
    out, skipped, untagged = [], set(), {}
    layout.turnback_names(opts)         # its shape; check_turnbacks says whether some input has each track
    for title, sub in level_bands(g, opts, name):
        w = []
        try:
            band = layout.layout(sub, opts, w)
        except SchematicError as e:
            pinned = (offsets.RowOffsetError, sides.SwitchSideError, mirror.MirrorError, along.ColumnOffsetError)
            if not sub.get("piece") or isinstance(e, pinned):       # the largest piece (or the only one)
                raise                       # must draw, and a piece is never dropped because of one of these; a smaller
                #                             piece that cannot be laid out is said in the log, and the other pieces draw
            lost = offsets.on_band(sub["nodes"], opts)      # a preference that goes undrawn with the piece: say so
            unturned = sides.on_band(sub["nodes"], opts)
            unmirrored = mirror.on_band(sub["nodes"], opts)
            unslid = along.on_band(sub["nodes"], opts)
            unaligned = align.on_band(sub, opts)
            log.append(f"{title}: not drawn, {e}" + "".join(
                f"; its {key} for switch {', '.join(labels)} is not applied"
                for key, labels in (("mirror", unmirrored), ("switch_side", unturned), ("row_offset", lost),
                                    ("column_offset", unslid), ("align_column", unaligned)) if labels)
                       + (f"; helix tag {', '.join(tags.on_band(sub))} is not shown on it" if tags.on_band(sub) else ""))
            untagged.setdefault(draw.band_key(title), set()).update(tags.on_band(sub))
            skipped |= {str(d.get("label")) for d in sub["nodes"].values() if d["kind"] != "end" and d.get("label")}
            continue
        if milepost:
            band["mp"], band["mp_origin"], band["mp_branch"] = (milepost[k] for k in ("edges", "origin", "branch"))
        mine = {n: v for n, v in rail.items() if n in band["nodes"]}
        if opts.get("facing_letters") or opts.get("direction_arrows"):
            band["rail"] = dict(direction.drawn(band, direction.east_left(band, rail)), **mine)
        if opts.get("facing_letters"):
            for n, letter in direction.letters(band["nodes"], band["rail"]).items():
                band["nodes"][n]["facing"] = letter
        tags.place(band, draw.band_key(title), opts)
        out.append((title, band, opts))
        if isinstance(opts.get("helix_side"), dict):
            w += helix_sides.not_kept(band)
        log.append(layout.summary(title, band, w))
    for key, verb, label in ([("mirror", "names", k) for k in mirror.read(opts)]
                             + [("switch_side", "turns", k) for k in sides.read(opts)]
                             + [("row_offset", "moves", k) for k in offsets.read(opts)]
                             + [("column_offset", "moves", k) for k in along.read(opts)]):
        titles = [t for t, b, _ in out if offsets.switches_named(b["nodes"], label)]
        line = f"{name}: {key} {label} {verb} a switch of that number in each of {' and '.join(titles)}"
        if len(titles) > 1 and line not in log:
            log.append(line)
    if any(untagged.values()):
        opts[tags.LOST] = untagged
    if skipped:         # a switch in a piece that was not drawn cannot be asked of the checks below: leave it out, say so
        opts = without_switches(opts, skipped, log)
    draw.check_control_points(opts, out, name)
    columns.check_run_hints([b for _, b, _ in out], opts)
    log += [f"{title}: {line}" for title, band, _ in out for line in columns.idle_bumper_hints(band, opts)]
    return out


def without_switches(opts, labels, log):
    """The options as the sheet-wide checks should see them when the pieces holding `labels` were not drawn: control
    points and run hints that name such a switch are left out of the check (each said in the log)."""
    opts = dict(opts)
    cps = {}
    for cp_name, cp in opts.get("control_points", {}).items():
        keep = [r for r in cp["switches"] if draw.cp_ref(r) not in labels]
        if len(keep) != len(cp["switches"]):
            log.append(f"control point {cp_name}: not checked for switches in a piece that was not drawn")
        if keep:
            cps[cp_name] = dict(cp, switches=keep)
    if "control_points" in opts:
        opts["control_points"] = cps
    for kind in ("min_cells", "shorten"):
        if opts.get(kind):
            opts[kind] = [h for h in opts[kind] if not ({str(h[0]), str(h[1])} & labels)]
    return opts


def in_order(per_input, optlist):
    """Every input's bands, top to bottom by the last input's `band_order`."""
    rank = {w: i for i, w in enumerate(optlist[-1].get("band_order", []))}
    return sorted((b for bands in per_input for b in bands), key=lambda b: rank.get(draw.band_key(b[0]), 9))


def check_turnbacks(prepared, optlist, names):
    """Stop when a `turnbacks` preference names a track that no input of the sheet has (a sheet-wide preference
    reaches every input, so a track on one input only is fine)."""
    have = {n for g in prepared for e in g["edges"] for n in e["names"]}
    for o, name in zip(optlist, names):
        lost = sorted(set(layout.turnback_names(o)) - have)
        if lost:
            raise SchematicError(f"{name}: turnbacks names {', '.join(lost)}, which no track of the sheet has")


def track_labels(optlist, names):
    """The sheet-wide `track_labels` preference ({track name: the label drawn for it}): every input's, merged, and
    given to every input's options, as helix_style is, so a track drawn on several inputs (a helix track) shows one
    label on each. Stops on a value that is not an object of non-empty strings, two inputs giving one track two
    labels, or a key that is no track name of the sheet (an input's `names`, its section name in the messages)."""
    merged, where = {}, {}
    for o, name in zip(optlist, names):
        got = o.get("track_labels")
        if got is None:
            continue
        if not isinstance(got, dict) or not all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
                                                for k, v in got.items()):
            raise SchematicError(f"{name}: track_labels is an object of track name to label, both non-empty "
                                 f"strings, not {got!r}")
        for track, label in got.items():
            if merged.setdefault(track, label) != label:
                raise SchematicError(f"track_labels gives {track} the label {merged[track]!r} in {where[track]} and "
                                     f"{label!r} in {name}")
            where.setdefault(track, name)
    for o in optlist:
        if merged:
            o["track_labels"] = merged
    return merged


def check_track_labels(prepared, labels):
    """Stop when `track_labels` names a track that no input of the sheet has, or when two tracks of the sheet would
    draw the same text (a label and another track's label or unlabelled name), naming both."""
    have = {n for g in prepared for e in g["edges"] for n in e["names"]}
    lost = sorted(set(labels) - have)
    if lost:
        raise SchematicError(f"track_labels names {', '.join(lost)}, which no track of the sheet has")
    if not labels:
        return
    drawn = {}
    for name in sorted(have):
        text = labels.get(name, name)
        other = drawn.setdefault(text, name)
        if other != name and (name in labels or other in labels):
            raise SchematicError(f"tracks {other} and {name} would both be drawn as {text!r}; give track_labels "
                                 "labels no other track of the sheet draws")


def helix_tracks(declared, prepared, opts):
    """Every helix track of the sheet in letter order (core.helix_order): the `helix` preference's tracks and the ones
    an `end` edit makes (a track to a helix end), sheet-wide, so a track has one letter on every band."""
    ended = {n for g in prepared for e in g["edges"] for n in e["names"]
             if any(g["nodes"][x].get("sub") == "helix" for x in (e["u"], e["v"]))}
    return helix_order(set(declared) | ended, opts)


def build_bands(inputs, optlist, log):
    """The drawn bands, top to bottom: [(title, band, options)]."""
    labels = track_labels(optlist, [n for _, n in inputs])
    declared = [v for o in optlist for v in o.get("helix", {}).values()]
    prepared = [prepare(g, o, helix_order(declared, optlist[-1])) for (g, _), o in zip(inputs, optlist)]
    log += stations.from_layers(prepared, optlist, [n for _, n in inputs])
    check_turnbacks(prepared, optlist, [n for _, n in inputs])
    check_track_labels(prepared, labels)
    align.check(prepared, optlist, [n for _, n in inputs])
    tracks = helix_tracks(declared, prepared, optlist[-1])
    tags.assign(prepared, optlist, [n for _, n in inputs], tracks)
    per = [build_input(g, name, o, tracks, log, prepared=p) for (g, name), o, p in zip(inputs, optlist, prepared)]
    tags.check_sides(per, optlist, draw.band_key)
    per, shown = align.apply(per, optlist, [log])
    log[:] = shown[0]
    return in_order(per, optlist)


def build(inputs, data, preferences=True, hints=False):
    """Read and lay out every input. `inputs` is a list of (graph or path to its JSON, layer-file name).
    With SCHEMATIC_CACHE set, a sheet solved before from the same inputs is read back instead (cache.py)."""
    where = cache.folder()
    k = cache.key(inputs, data, preferences, hints) if where is not None else None
    if k is None:
        return solve(inputs, data, preferences, hints)
    sheet = cache.load(where, k)
    if sheet is not None:
        retitle(sheet, inputs, data, preferences, hints)
        return sheet
    sheet = solve(inputs, data, preferences, hints)    # solve renders the sheet, so the SVG is kept too
    stored = cache.store(where, k, sheet)
    if stored is not None:
        sheet = pickle.loads(stored)                   # its own copy: the caller may change what it gets
    return sheet


def page_options(inputs, data, preferences=True, hints=False):
    """Each input's options as the solve starts from them: its layer files, sheet.preferences.json merged over."""
    optlist = [options(name, data, preferences, hints) for _, name in inputs]
    sheet_file = Path(data) / "sheet.preferences.json"
    if preferences and sheet_file.exists():        # the sheet's own look reaches every band, not just the last input
        sheet_prefs = json.load(open(sheet_file))
        optlist = [layers.merge(o, sheet_prefs) for o in optlist]
    return optlist


def retitle(sheet, inputs, data, preferences, hints):
    """A cached sheet takes the title block's fields (cache.TITLE_FIELDS, left out of its key) from the files as
    they are now, in every input's options, and its page is drawn again if one changed."""
    if len(sheet.optlist) != len(inputs):
        raise SchematicError(f"cached sheet has {len(sheet.optlist)} inputs' options for {len(inputs)} inputs")
    changed = False
    for have, now in zip(sheet.optlist, page_options(inputs, data, preferences, hints)):
        for f in cache.TITLE_FIELDS:
            if have.get(f, cache) != now.get(f, cache):     # cache: a marker for "not set"
                changed = True
                if f in now:
                    have[f] = now[f]
                else:
                    del have[f]
    if changed:
        sheet.redraw()


def solve(inputs, data, preferences=True, hints=False):
    """build without the cache."""
    optlist = page_options(inputs, data, preferences, hints)
    for o in optlist[:-1]:
        o["helix_style"] = optlist[-1].get("helix_style", "box")
    optlist[-1].setdefault("helix_style", "box")
    labels = track_labels(optlist, [n for _, n in inputs])          # one set for the sheet, as helix_style
    declared = [v for o in optlist for v in o.get("helix", {}).values()]
    tracks = helix_order(declared, optlist[-1])
    logs = [[] for _ in inputs]
    pref = next((o["mileposts"] for o in reversed(optlist) if mileposts.preference(o) is not None), None)
    for o in optlist:                   # one switch for the sheet, set in any input's preferences
        if pref is not None:
            o["mileposts"] = pref
    posts = [None] * len(inputs)
    prepared = [prepare(g, o, tracks) for (g, _), o in zip(inputs, optlist)]
    made = stations.from_layers(prepared, optlist, [n for _, n in inputs])      # `station_layers`
    stations.check(optlist)
    check_turnbacks(prepared, optlist, [n for _, n in inputs])
    check_track_labels(prepared, labels)
    align.check(prepared, optlist, [n for _, n in inputs])
    tracks = helix_tracks(declared, prepared, optlist[-1])
    tags.assign(prepared, optlist, [n for _, n in inputs], tracks)      # `helix_tags`
    if pref is not None:
        posts = mileposts.compute(prepared, optlist)
    laid = [build_input(g, name, o, tracks, logs[i], posts[i], prepared[i])
            for i, ((g, name), o) in enumerate(zip(inputs, optlist))]
    tags.check_sides(laid, optlist, draw.band_key)      # `helix_tag_side`
    per, shown = align.apply(laid, optlist, logs)       # `align_column` needs every band; `laid` is kept for the next round
    if pref is not None:
        step = mileposts.choose_step(per, optlist[-1])
        for o in optlist:
            o["_mp_step"] = step
        own = (mileposts.preference(optlist[-1]) or {}).get("band_step", {})
        logs[-1].append(f"mileposts: every {step:g} mile" + "".join(f", {k} every {v:g}" for k, v in own.items()))
        shown[-1].append(logs[-1][-1])
    grown = []
    best = full = None
    for rnd in range(ROOM_ROUNDS + 1):
        # R12: a label with no free position claims a cell on its track, and that input is laid out again.
        sheet = Sheet(in_order(per, optlist), optlist[-1], made + [line for lg in shown for line in lg] + grown)
        sheet.svg()
        left = sum(len(band.get("unplaced", ())) for bands in per for _, band, _ in bands)
        if best is not None and left >= best[0]:
            break                       # more room did not help: keep the earlier drawing
        best = (left, sheet)
        claims = [{band["strands"][sid]["edge"] for _, band, _ in bands for sid in band.get("short", ())}
                  for bands in per]
        if not left or not any(claims) or rnd == ROOM_ROUNDS:
            break
        for i, edges_ in enumerate(claims):
            if not edges_:
                continue
            room = optlist[i].setdefault("_room", {})
            for e in sorted(edges_):
                room[e] = room.get(e, 0) + 1
            grown.append(f"R12 round {rnd + 1}: {inputs[i][1]} runs lengthened for labels: {', '.join(sorted(edges_))}")
            was, logs[i] = logs[i], []
            try:
                laid[i] = build_input(inputs[i][0], inputs[i][1], optlist[i], tracks, logs[i], posts[i], prepared[i])
            except along.ColumnOffsetError as e:        # the room for labels took the columns a number asks for
                full, logs[i] = e, was
                break
        if not full:
            try:
                per, shown = align.apply(laid, optlist, logs)
            except align.AlignError as e:
                full = e
        if full:
            sheet.log.append(f"R12 round {rnd + 1} not kept, the earlier drawing stands: {full}")
            break
    left, sheet = best
    sheet.optlist = optlist             # each input's options, which its bands hold: retitle updates them
    if left:
        sheet.log.append(f"R12: {left} labels still have no free position")
    return sheet
