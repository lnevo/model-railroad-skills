"""Drawing: bands, masts and the page, as SVG in the NYAMR Physical Characteristics Book style."""
import collections
import datetime
import itertools
import math
from xml.sax.saxutils import escape

from . import capacity, direction, fold, label_check, labels, mileposts, stations, tags
from .core import SchematicError, dedupe, dx_tracks, helix_order, legs, other_end, shown_name  # noqa: F401
from .layout import paths
from .offsets import switches_named



def can_grow(band, k):
    """A strand R12 can lengthen: not a slope (its length follows the rows) and not a connector stub."""
    nodes, strands = band["nodes"], band["strands"]
    return k in strands and k not in band["R"]["diag"] and not any(
        nodes[t].get("sub") == "link" for t in (strands[k]["src"][0], strands[k]["dst"][0]))


def band_key(title):
    """The word that names a band in the preferences: the first word of its title."""
    words = (title or "").split()
    return words[0] if words else ""


BAND_SETTINGS = ("band_legend", "track_arrows", "rotate_bands", "band_cell", "band_align", "band_shift",
                 "band_width", "band_order", "title_align", "connector_side")      # settings that name bands by their key

PAGE_LEFT = 40              # where the widest band starts, and with it the titles of the bands: the page's left margin
TITLE_ALIGN = ("band", "margin")
CONNECTOR_SIDE = ("auto", "beside", "above", "below")

LEGENDS = {"normal": {"west": "left"}, "reversed": {"west": "right"}, "none": None}


def band_legend(opts, title):
    """The band's own direction legend as (west side, arrows shown), or None for no band legend.

    `band_legend` in the preferences, by band: "normal" (west to the left), "reversed" (west to the right), "none",
    or {"west": "left" or "right", "show": "both", "west" or "east"}; "show" names one arrow for a band whose
    traffic runs one way. Once any band declares one, the page legend is not drawn (`_band_legends`) and a band
    that declares nothing is "normal", or "reversed" when it is turned end for end (`rotate_bands`)."""
    spec = opts.get("band_legend", {}).get(band_key(title))
    if spec is None:
        turned = band_key(title) in opts.get("rotate_bands", ())
        spec = ("reversed" if turned else "normal") if opts.get("_band_legends") else "none"
    if isinstance(spec, str):
        if spec not in LEGENDS:
            raise SchematicError(f"band_legend for {band_key(title)} must be normal, reversed, none or "
                                 f"{{\"west\": ..., \"show\": ...}}, not {spec!r}")
        spec = LEGENDS[spec]
    if spec is None:
        return None
    if not isinstance(spec, dict):
        raise SchematicError(f"band_legend for {band_key(title)} must be a word or an object, not {spec!r}")
    west, show = spec.get("west", "left"), spec.get("show", "both")
    if west not in ("left", "right") or show not in ("both", "west", "east"):
        raise SchematicError(f"band_legend for {band_key(title)}: west is left or right and show is both, "
                             f"west or east, not {spec!r}")
    return west, show


def band_word(opts, name, title, words):
    """The word that the setting `name` ({band: word}) gives this band, the first of `words` where it gives none."""
    given = opts.get(name) or {}
    if not isinstance(given, dict):
        raise SchematicError(f"{name} must be an object of band to word, as {{\"Upper\": \"{words[1]}\"}}, not {given!r}")
    word = given.get(band_key(title), words[0])
    if word not in words:
        raise SchematicError(f"{name} for {band_key(title)} must be {', '.join(words[:-1])} or {words[-1]}, not {word!r}")
    return word


def legend_texts(opts, west, show):
    """[(text, which)] left to right, e.g. [("\u2190 WEST", "west"), ("EAST \u2192", "east")]."""
    w, e = opts["left"].upper(), opts["right"].upper()
    pieces = ([(f"\u2190 {w}", "west"), (f"{e} \u2192", "east")] if west == "left"
              else [(f"\u2190 {e}", "east"), (f"{w} \u2192", "west")])
    return [pc for pc in pieces if show in ("both", pc[1])]


def track_way(s):
    """Which way trains run on a drawn strand, from its `way` (layer 1 track_directions): True to the right,
    False to the left, None both ways or not known. A strand's src is its left end; a fold half or a half cut
    at a level boundary holds only one end of its track, so the end it does hold decides."""
    way = s.get("way")
    if not way or way == "both":
        return None
    frm, to = way
    p, q = s["src"][0], s["dst"][0]
    if to == q or frm == p:
        return True
    if to == p or frm == q:
        return False
    return None


def track_runs(band, drawn, mode):
    """[(row, x from, x to, way, [strands])] for the track arrows: every strand with a declared way, and with
    `track_arrows` "main" every main strand too (two ways where none is declared). Level pieces of at least one
    cell that meet end to end on a row with the same way are one run, so a straight line carries one arrow. A
    strand drawn only on a slope (of at least one cell across) has no level piece: its arrow sits on the middle of
    its longest sloped piece, pointing the way the slope runs across the page, and strands on the same slope share
    it. Such a run carries a sixth item, the rows at its two ends, for placing the arrow along the slope."""
    strands = band["strands"]
    pieces, sloped = [], {}
    for k, pts in drawn.items():
        s = strands.get(k)
        if s is None or (s.get("way") is None and not (mode == "main" and s["main"])):
            continue
        way = track_way(s)
        segs = list(zip(pts, pts[1:]))
        level = [(r1, min(c1, c2), max(c1, c2), way, k) for (c1, r1), (c2, r2) in segs
                 if r1 == r2 and abs(c2 - c1) >= 1]
        pieces += level
        slopes = [] if level else [sg for sg in segs if sg[0][1] != sg[1][1] and abs(sg[1][0] - sg[0][0]) >= 1]
        if slopes:
            (c1, r1), (c2, r2) = max(slopes, key=lambda sg: abs(sg[1][0] - sg[0][0]))
            lo, hi = min(c1, c2), max(c1, c2)
            xa, xb = lo + (hi - lo) / 4, hi - (hi - lo) / 4
            row_at = lambda x: r1 + (r2 - r1) * (x - c1) / (c2 - c1)
            ra, rb = row_at(xa), row_at(xb)
            key = tuple(round(v, 6) for v in (xa, xb, ra, rb)) + (way,)
            if key in sloped:
                sloped[key][4].append(k)
            else:
                sloped[key] = ((ra + rb) / 2, xa, xb, way, [k], (ra, rb))
    return direction.merge_runs(pieces) + list(sloped.values())


ARROWS = {True: "\u2192", False: "\u2190", None: "\u2194"}


def arrow_mark(svg, P, xy, way, size):
    """A track arrow in the box a two-character label would take at (x, baseline y): a shaft with a head at the
    end trains run toward, or at both ends for a track run both ways."""
    w = labels.text_width(ARROWS[way] * 2, size, "bold", 0.0)
    x, y = xy[0], xy[1] - 0.33 * size
    a, b, h = x - w / 2, x + w / 2, 0.3 * size
    d = f"M{a:.1f},{y:.1f} L{b:.1f},{y:.1f}"
    if way in (True, None):
        d += f" M{b - h:.1f},{y - h:.1f} L{b:.1f},{y:.1f} L{b - h:.1f},{y + h:.1f}"
    if way in (False, None):
        d += f" M{a + h:.1f},{y - h:.1f} L{a:.1f},{y:.1f} L{a + h:.1f},{y + h:.1f}"
    svg.append(f'<path d="{d}" stroke-width="1.3"/>')
    P.box(labels.text_box(xy[0], xy[1], "middle", ARROWS[way] * 2, size, "bold"))


def mileposts_mark(P, svg, label, spot, text, room, lead, size=6.5):
    """A milepost: a stalk on the track with a small diamond on it and the count beyond, above the track if there
    is room, else below. The stalk and diamond are kept clear along with the number, from `lead` px off the track
    line outward. A mark with no room moves a little along its level stretch before the track grows."""
    x, y, x0, x1 = spot
    cands, reach = [], []
    for off in (0, 6, -6, 12, -12, 20, -20):
        if not x0 <= x + off <= x1:
            continue
        for sign in (-1, 1):
            cands.append((x + off, y + sign * 12.4 + (-2 if sign < 0 else 2 + 0.72 * size), "middle"))
            reach.append(y + sign * lead)
    P.ask("milepost", text, size, cands, room=room, reach=reach,
          emit=lambda xy: _draw_milepost(svg, label, xy[0], y, xy, text, size))


def _draw_milepost(svg, label, x, y, xy, text, size):
    sign = -1 if xy[1] < y else 1
    cy = y + sign * 9.2
    svg.append(f'<path d="M{x:.1f},{y:.1f} L{x:.1f},{y + sign * 6:.1f}" stroke-width="1"/>')
    svg.append(f'<path d="M{x:.1f},{cy - 3.2:.1f} L{x + 3.2:.1f},{cy:.1f} L{x:.1f},{cy + 3.2:.1f} L{x - 3.2:.1f},{cy:.1f} Z" '
               f'stroke-width="1" fill="#fff"/>')
    label(xy[0], xy[1], text, size, anchor=xy[2])


# A helix tag over or under its coil, with the words HELIX TO X between the tag and the coil or under the tag: the baselines
# of the tag and of the words, from the track. The coil with its line reaches 9.8 units from the track.
COIL_TAG = {"above": (-21, -13), "below": (20, 28)}
COIL_MID = 14               # the coil's middle, from the track's end
TAG_PX, WORDS_PX = 10, 6.5
TAG_ROOM = 8                # how much further out a station bar or the band's title stands where a stacked tag needs it


def helix_words(d):
    return "HELIX TO " + d.get("to", "").upper()


def tag_room(band, title, opts, X, bars, turned):
    """(top, bottom, title): the room, in drawing units, that tags over or under their coils (`helix_tag_side`) take
    beyond the outermost rows, each 0 where nothing is in their way: `top` and `bottom` push out the station bars on
    those sides of the band as laid out (before a turn), `title` the first row from the band's title."""
    if opts.get("helix_style") != "coil":
        return 0, 0, 0
    x, rows = band["x"], band["R"]["srow"].values()
    push = {"above": 0, "below": 0}
    title_room, left = 0, X(min(x.values()))
    title_end = left + labels.text_width((title or "").upper(), 12, "bold", 1.5)
    for n, d in band["nodes"].items():
        side = d.get(tags.SIDE)
        if side not in COIL_TAG:
            continue
        laid = side if not turned else {"above": "below", "below": "above"}[side]
        if band["R"]["nrow"][n] != (min(rows) if laid == "above" else max(rows)):
            continue
        mid = X(x[n]) + COIL_MID * (1 if d["ins"] else -1)
        tag = labels.text_width(d[tags.TAG], TAG_PX, "bold", 0.0) / 2 + 2
        half = max(tag, labels.text_width(helix_words(d), WORDS_PX, "normal", 0.0) / 2 + 2)
        if any(s == {"above": "top", "below": "bottom"}[laid] and a < mid + half and b > mid - half for _, s, a, b, _ in bars):
            push[laid] = TAG_ROOM
        if side == "above" and title:
            at = mid if not turned else left + X(max(x.values())) - mid
            if at - tag < title_end and at + tag > left:
                title_room = TAG_ROOM
    return push["above"], push["below"], title_room


def title_at(opts, title, x):
    """The options to draw a band with where the page's left margin is at `x`: with `title_align` "margin" its title
    stands there. A band that is only measured is drawn without, its title at its own first column."""
    return dict(opts, _title_x=x) if band_word(opts, "title_align", title, TITLE_ALIGN) == "margin" else opts


def draw_band(band, title, opts, top, left):
    cell, rowh = opts["cell"], opts["rowh"]
    cell = opts.get("band_cell", {}).get(band_key(title), cell)      # a band can be stretched along its length
    legend = band_legend(opts, title)
    lead = 18 if legend else 0              # the band's own legend sits above its title, inside the band
    nodes, strands, R, x = band["nodes"], band["strands"], band["R"], band["x"]
    srow, nrow, diag = R["srow"], R["nrow"], R["diag"]
    x0, y0 = min(x.values()), min(srow.values())
    svg, text = [], []
    connector_side = band_word(opts, "connector_side", title, CONNECTOR_SIDE)       # checked with or without a connector

    def X(c):
        return left + (c - x0) * cell

    # a band can be turned end for end (180 degrees): the line work is rotated, the lettering stays upright
    turned = band_key(title) in opts.get("rotate_bands", ())
    pre = opts.get("precomputed", {})              # a detail sheet is handed the whole band's counts
    totals = pre["totals"] if "totals" in pre else capacity.station_totals(band, opts, x, turned)
    drawn = paths(band)
    close = close_bars(band, opts, X, drawn, totals, turned)
    low = (max(srow.values()) - y0) * rowh
    out_top = max([bar_reach(c["name"], totals) - c["y"] for c in close if c["side"] == "top"], default=0)
    out_low = max([bar_reach(c["name"], totals) + c["y"] - low for c in close if c["side"] == "bottom"], default=0)
    lane_h = 40 if totals else 30
    bars = plan_bars(band, opts, X, totals, turned, close, lane_h, low)
    n_top = 1 + max((b[4] for b in bars if b[1] == "top"), default=-1)
    if turned:       # the turn brings the bars below the tracks to the top, where the title is: keep room on that side too
        n_top = max(n_top, 1 + max((b[4] for b in bars if b[1] == "bottom"), default=-1))
    shift = 42 + (n_top - 1) * lane_h if n_top else 0       # room above the first track for the bars on top
    push_top, push_bottom, title_room = tag_room(band, title, opts, X, bars, turned)
    shift += max(push_top, push_bottom if turned else 0) if n_top else title_room
    shift = max(shift, (max(out_top, out_low) if turned else out_top) - TITLE_CLEAR)        # a close bar past the first row

    def Y(r):
        return top + 30 + lead + shift + (r - y0) * rowh

    cx = (X(x0) + X(max(x.values()))) / 2
    cy = (Y(y0) + Y(max(srow.values()))) / 2

    P = labels.Placer()

    unturned = set()                        # boxes of fixed text (title, band legend): never turned with the band

    def label(xp, yp, s, size, anchor="middle", weight="normal", extra="", fixed=False):
        sp = float(extra.split('letter-spacing="')[1].split('"')[0]) if "letter-spacing" in extra else 0.0
        P.box(labels.text_box(xp, yp, anchor, str(s), size, weight, sp))
        if fixed:
            unturned.add(len(P.boxes) - 1)
        if turned and not fixed:
            xp, yp = 2 * cx - xp, 2 * cy - yp + size * 0.7
            anchor = {"start": "end", "end": "start"}.get(anchor, anchor)
        text.append(f'<text x="{xp:.1f}" y="{yp:.1f}" font-size="{size}" text-anchor="{anchor}" '
                    f'font-weight="{weight}" fill="#000" stroke="none" {extra}>{escape(str(s))}</text>')

    helix = []
    if legend:
        xl = left
        for txt, _ in legend_texts(opts, *legend):
            label(xl, top + 4, txt, 11, anchor="start", weight="bold", extra='letter-spacing="1.5"', fixed=True)
            xl += labels.text_width(txt, 11, "bold", 1.5) + 24
    if title:
        label(opts.get("_title_x", left), top + 4 + lead, title.upper(), 12, anchor="start", weight="bold",
              extra='letter-spacing="1.5"', fixed=True)

    cars = pre["cars"] if "cars" in pre else capacity.counts(band, opts)    # yard and stub tracks: cars each holds
    for k, pts in drawn.items():
        s = strands.get(k)
        wd = opts["main_w"] if (s is None or s["main"]) else opts["side_w"]
        if s is None:
            wd = max(opts["main_w"] if strands[q]["main"] else opts["side_w"] for q in strands
                     if k in (strands[q]["src"][0], strands[q]["dst"][0]))
        d = "M" + " L".join(f"{X(px):.1f},{Y(py):.1f}" for px, py in pts)
        dash = ' stroke-dasharray="7 5"' if s and s["hidden"] else ""
        svg.append(f'<path d="{d}" stroke-width="{wd}"{dash}/>')
        for (c1, r1), (c2, r2) in zip(pts, pts[1:]):
            P.line((X(c1), Y(r1)), (X(c2), Y(r2)), wd)
        if s and (s["name"] or k in cars) and k not in diag:
            shown = " ".join(t for t in (shown_name(s["name"], opts).upper(), f"({cars[k]})" if k in cars else "")
                             if t)
            su, sv, _ = band["need"][k]
            xa, xb, yr = X(x[s["src"][0]] + su), X(x[s["dst"][0]] - sv), Y(srow[k])
            mid, q = (xa + xb) / 2, (xb - xa) / 4
            cands = [(xx, yr + dy, "middle") for dy in (-5, 5 + 0.72 * opts["name_px"] + 1)
                     for xx in (mid, mid - q, mid + q, xa + 0.6 * q, xb - 0.6 * q)]
            P.ask("track", shown, opts["name_px"], cands, spacing=0.4, room=[k] if can_grow(band, k) else [],
                  emit=lambda xy, t=shown: label(xy[0], xy[1], t, opts["name_px"], anchor=xy[2],
                                                               extra='letter-spacing="0.4"'))
    mp_step = mileposts.band_step(opts, band_key(title))
    if mp_step and band.get("mp"):                      # mileposts: a diamond on a stalk, the count above or below it
        for sid in sorted(strands):
            if sid in diag:
                continue
            pts = [(X(c), Y(r)) for c, r in drawn[sid]]
            for spot, value in mileposts.placed(band, sid, mp_step, pts):
                mileposts_mark(P, svg, label, spot, mileposts.number(value),
                               [sid] if can_grow(band, sid) else [], opts["main_w"] / 2 + 1.5)
    if opts.get("direction_arrows") and not turned:   # a band that runs east to the left somewhere: an arrow per main run
        for row, xa, xb, right, run in direction.main_runs(band, drawn):
            a, b = X(xa), X(xb)
            arrow = f"{opts['right'].upper()} \u2192" if right else f"\u2190 {opts['right'].upper()}"
            q = (b - a) / 6
            cands = [(xx, Y(row) + dy, "middle") for dy in (-5, 5 + 0.72 * 7.5 + 1)
                     for xx in ((a + q, a + 2 * q, (a + b) / 2) if right else (b - q, b - 2 * q, (a + b) / 2))]
            P.ask("track", arrow, 7.5, cands, weight="bold", spacing=0.4, room=[k for k in run if can_grow(band, k)],
                  emit=lambda xy, t=arrow: label(xy[0], xy[1], t, 7.5, anchor=xy[2], weight="bold", extra='letter-spacing="0.4"'))
    mode = opts.get("track_arrows", {}).get(band_key(title))
    if mode not in (None, "main", "listed"):
        raise SchematicError(f"track_arrows for {band_key(title)} must be main or listed, not {mode!r}")
    for row, xa, xb, way, run, *slope in track_runs(band, drawn, mode):     # which way trains run on each track
        a, b = X(xa), X(xb)
        q = (b - a) / 4
        line = (lambda xx: Y(row)) if not slope else (lambda xx: Y(slope[0][0]) + (Y(slope[0][1]) - Y(slope[0][0])) * (xx - a) / (b - a))
        cands = [(xx, line(xx) + dy, "middle") for dy in (-5, 5 + 0.72 * 11 + 1)
                 for xx in ((a + b) / 2, a + q, b - q, a + 0.6 * q, b - 0.6 * q)]
        # placed like a label (its box is two arrow characters wide), drawn as line work so a turned band turns it
        P.ask("track", ARROWS[way] * 2, 11, cands, weight="bold", room=[k for k in run if can_grow(band, k)],
              emit=lambda xy, w=way: arrow_mark(svg, P, xy, w, 11))
    switch_numbers, switch_strands = {}, {}
    number_side = {n: way for lab, way in number_sides(opts).items() for n in switches_named(nodes, lab)}
    for n, d in nodes.items():
        if d["kind"] == "switch":
            up, lo = legs(nodes, n)
            a_row = nrow[n]
            low = lo in diag and nrow[other_end(strands, lo, n)] > a_row or lo not in diag and srow[lo] > a_row
            high = up in diag and nrow[other_end(strands, up, n)] < a_row or up not in diag and srow[up] < a_row
            dy = -7 if low and not high else 13
            xs, ys, sg_ = X(x[n]), Y(a_row), d["sig"] or 1
            lab = d.get("label") or ""
            dys = (dy, 20 - dy)
            if held := number_side.get(n):
                dys = (-7 if (held == "above") != turned else 13,)         # as the reader sees it, also on a turned band
            mine = [(xs + ddx * sg_, ys + ddy, "middle") for ddy in dys
                    for ddx in (-7, 0, -13, 7, 13, -19)]
            base, star = (lab[:-1], "*") if lab.endswith("*") else (lab, "")
            shown = base + d.get("facing", "") + star             # R or L: which way the points face, when asked for
            switch_numbers.setdefault(shown, []).append((xs, ys, mine, held))
            points = d["ins"].get("A") or d["outs"].get("A")     # the number sits by the points: that track grows
            switch_strands.setdefault(shown, set()).update(q for q in (points,) if can_grow(band, q))
        elif d["kind"] == "dx":
            (iu_, _), (il_, _) = dx_tracks(nodes, n)
            r1, r2 = sorted((srow[iu_], srow[il_]))
            h = (Y(r2) - Y(r1)) / 2
            svg.append(f'<path d="M{X(x[n]) - h:.1f},{Y(r1):.1f} L{X(x[n]) + h:.1f},{Y(r2):.1f} '
                       f'M{X(x[n]) - h:.1f},{Y(r2):.1f} L{X(x[n]) + h:.1f},{Y(r1):.1f}" stroke-width="{opts["side_w"]}"/>')
            label(X(x[n]), Y(r1) - 6, d["label"], opts["num_px"], weight="bold")
        elif d["kind"] == "end":
            xe, ye = X(x[n]), Y(nrow[n])
            dirx = 1 if d["ins"] else -1
            style = opts.get("helix_style", "box")
            tag = ""
            if d.get(tags.TAG):                 # `helix_tags` or `helix_tag_side`: written on the end by tags.py
                tag = d[tags.TAG]
            elif d.get("sub") == "helix":       # the same letter for the same track on every level
                tracks = opts.get("helix_tracks") or helix_order(
                    {strands[q]["name"] for q in strands for e_ in (strands[q]["src"][0], strands[q]["dst"][0])
                     if nodes[e_].get("sub") == "helix"}, opts)
                mine = next(strands[q]["name"] for q in strands if n in (strands[q]["src"][0], strands[q]["dst"][0]))
                if mine not in tracks:          # a helix end added by an `end` edit, after the declared ones
                    tracks = list(tracks) + [mine]
                tag = "H" + str(1 + tracks.index(mine))
            if d.get("sub") == "helix" and style == "box":
                helix.append((xe, ye, d.get("to", ""), dirx))
            elif d.get("sub") == "helix" and style == "coil":       # three turns of a coil on the track, then its letter
                for k in range(3):
                    svg.append(f'<ellipse cx="{xe + (7 + 7 * k) * dirx:.1f}" cy="{ye:.1f}" rx="6" ry="9" stroke-width="1.6"/>')
                P.box((min(xe + dirx, xe + 27 * dirx), ye - 10, max(xe + dirx, xe + 27 * dirx), ye + 10))
                side = d.get(tags.SIDE, "beside")
                if side == "beside":
                    label(xe + 34 * dirx, ye + 3.5, tag, 10, anchor="start" if dirx == 1 else "end", weight="bold")
                    words = max(50, 37 + labels.text_width(tag, 10, "bold", 0.0)) if d.get(tags.TAG) else 50
                    label(xe + words * dirx, ye + 3, helix_words(d), 6.5, anchor="start" if dirx == 1 else "end")
                else:       # tag and words stacked on the coil's middle, over or under it as the reader sees a turned band
                    for s, px, wt, dy in zip((tag, helix_words(d)), (TAG_PX, WORDS_PX), ("bold", "normal"), COIL_TAG[side]):
                        dy = 0.7 * px - dy if turned else dy            # what `label` makes dy again on a turned band
                        label(xe + COIL_MID * dirx, ye + dy, s, px, weight=wt, extra=label_check.IN_FRAME)
            elif d.get("sub") == "helix" and style == "letters":    # a lettered connector, like the rise
                svg.append(f'<circle cx="{xe + 9 * dirx:.1f}" cy="{ye:.1f}" r="8" stroke-width="1.4" fill="#fff"/>')
                label(xe + 9 * dirx, ye + 3, tag, 8, weight="bold")
                label(xe + 21 * dirx, ye + 3, "HELIX TO " + d.get("to", "").upper(), 6.5,
                      anchor="start" if dirx == 1 else "end")
            elif d.get("sub") == "helix":                           # arrow: plain arrowhead and words
                svg.append(f'<path d="M{xe - 6 * dirx:.1f},{ye - 5:.1f} L{xe:.1f},{ye:.1f} L{xe - 6 * dirx:.1f},{ye + 5:.1f}" stroke-width="1.8"/>')
                label(xe + 6 * dirx, ye + 3, tag + " HELIX TO " + d.get("to", "").upper(), 6.5,
                      anchor="start" if dirx == 1 else "end", weight="bold")
            elif d.get("sub") == "link":
                svg.append(f'<circle cx="{xe + 9 * dirx:.1f}" cy="{ye:.1f}" r="8" stroke-width="1.4" fill="#fff"/>')
                P.box((xe + 9 * dirx - 9, ye - 9, xe + 9 * dirx + 9, ye + 9))
                label(xe + 9 * dirx, ye + 3.5, d["label"], 10, weight="bold")
                cx_, txt = xe + 9 * dirx, "TO " + d["to"].upper()      # under the circle, or above it, or beside it
                spots = [(cx_, ye + 19, "middle"), (cx_, ye - 12, "middle"),
                         (cx_ + 11 * dirx, ye + 19, "start" if dirx == 1 else "end"),
                         (cx_ - 11 * dirx, ye + 19, "end" if dirx == 1 else "start"),
                         (cx_, ye + 29, "middle"), (cx_, ye - 21, "middle"),
                         (cx_ + 11 * dirx, ye - 12, "start" if dirx == 1 else "end"),
                         (cx_ - 11 * dirx, ye - 12, "end" if dirx == 1 else "start")]
                want = connector_side
                if want == "beside":            # past the circle, on the side the track ends toward, level with its letter
                    spots = [(cx_ + 12 * dirx, ye + 2.2, "start" if dirx == 1 else "end")]
                elif want != "auto":            # as the reader sees it, also on a turned band
                    spots = [s for s in spots if (s[1] < ye) == ((want == "above") != turned)]
                P.ask("connector", txt, 6, spots,
                      emit=lambda xy, t=txt: label(xy[0], xy[1], t, 6, anchor=xy[2]))
            elif d.get("sub") in ("open", "cut"):       # a cut end (a part not drawn) shows the track goes on
                if opts.get("show_limits"):        # a limit bracket must not land on the arrowhead
                    ab = (min(xe, xe - 6 * dirx) - 5, ye - 5, max(xe, xe - 6 * dirx) + 5, ye + 5)
                    P.box(ab)
                    P.arrows = getattr(P, "arrows", []) + [ab]
                svg.append(f'<path d="M{xe:.1f},{ye:.1f} m{-6 * dirx},-5 l{6 * dirx},5 l{-6 * dirx},5" stroke-width="1.6"/>')
                P.line((xe - 6 * dirx, ye - 5), (xe, ye), 1.6)           # the labels keep clear of the arrowhead
                P.line((xe, ye), (xe - 6 * dirx, ye + 5), 1.6)
                if d.get("label"):
                    label(xe + 8 * dirx, ye + 3, d["label"].upper(), opts["name_px"],
                          anchor="start" if dirx == 1 else "end", weight="bold")
            else:
                svg.append(f'<path d="M{xe:.1f},{ye - 5:.1f} L{xe:.1f},{ye + 5:.1f}" stroke-width="2.4"/>')
                P.line((xe, ye - 5), (xe, ye + 5), 2.4)
    # the helix box and the station brackets are drawn before the labels are placed, so labels keep clear of them
    if helix:          # one box where this band's helix tracks end
        east = helix[0][3] == 1         # the box sits beyond the end, on the side the track ends toward
        bx = max(h[0] for h in helix) + 6 if east else min(h[0] for h in helix) - 6 - 58
        mid_x = bx + 29
        y1, y2 = min(h[1] for h in helix) - 12, max(h[1] for h in helix) + 12
        for xe, ye, *_ in helix:
            far = bx if east else bx + 58
            svg.append(f'<path d="M{xe:.1f},{ye:.1f} L{far:.1f},{ye:.1f}" stroke-width="{opts["main_w"]}"/>')
            P.line((xe, ye), (far, ye), opts["main_w"])
        svg.append(f'<rect x="{bx:.1f}" y="{y1:.1f}" width="58" height="{y2 - y1:.1f}" rx="5" fill="#fff" stroke-width="1.8"/>')
        P.box((bx - 1, y1 - 1, bx + 59, y2 + 1))
        label(mid_x, (y1 + y2) / 2 + 1, "HELIX", 10, weight="bold", extra='letter-spacing="1.5"')
        label(mid_x, (y1 + y2) / 2 + 11, "TO " + helix[0][2].upper(), 5.5)
    bottom = Y(max(srow.values()))
    for name, side, a, b, lane in bars:
        sign = 1 if side == "bottom" else -1
        yb = bottom + 34 + push_bottom + lane * lane_h if side == "bottom" else Y(y0) - 34 - push_top - lane * lane_h
        bracket(svg, P, f"M{a:.1f},{yb - 6 * sign} L{a:.1f},{yb} L{b:.1f},{yb} L{b:.1f},{yb - 6 * sign}",
                [(a, yb - 6 * sign), (a, yb), (b, yb), (b, yb - 6 * sign)])
        bar_words(label, name, totals, side, (a + b) / 2, yb)
    draw_close_bars(close, totals, Y, y0, svg, label, P, band, drawn, X)
    lows = [b[4] for b in bars if b[1] == "bottom"]
    bottom = max(bottom + out_low, bottom + (34 + push_bottom + (1 + max(lows)) * lane_h if lows else 0))
    if opts.get("signals"):
        draw_signals(band, drawn, opts, X, Y, svg, label, P)
    for num, spots in switch_numbers.items():      # a crossover's two halves share one number, printed once
        cands = []
        if len(spots) == 2 and not spots[0][3]:         # held above or below: over or under one of the halves
            (x1, y1, *_), (x2, y2, *_) = spots
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            cands += [(mx + 6, my + 3, "start"), (mx - 6, my + 3, "end")]
        for _, _, mine, _ in spots:
            cands += mine
        P.ask("switch", num, opts["num_px"], cands, weight="bold", room=sorted(switch_strands.get(num, ())),
              emit=lambda xy, t=num: label(xy[0], xy[1], t, opts["num_px"], anchor=xy[2], weight="bold"))
    draw_control_points(band, drawn, opts, X, Y, svg, label, P)    # after every other ask, before the solve
    for a, xy in P.solve():
        a["emit"](xy)
    band["short"] = set(P.short)
    band["unplaced"] = list(P.unplaced)
    if opts.get("band_gap") is not None:   # measured to the lowest label or mark, not just the lowest track row
        ends = [b[3] for b in P.boxes] + [max(a[1], b[1]) + w / 2 for a, b, w in P.lines]
        if turned:                          # turned end for end: what was highest is now lowest
            ends = [b[3] if i in unturned else 2 * cy - b[1] for i, b in enumerate(P.boxes)]
            ends += [2 * cy - min(a[1], b[1]) + w / 2 for a, b, w in P.lines]
        bottom = max([bottom] + ends)
    pts = []                                # every box and line end as finally drawn: the band's real extent
    for i, b in enumerate(P.boxes):
        if turned and i not in unturned:
            b = (2 * cx - b[2], 2 * cy - b[3], 2 * cx - b[0], 2 * cy - b[1])
        pts += [(b[0], b[1]), (b[2], b[3])]
    for a, b, w in P.lines:
        if turned:
            a, b = (2 * cx - a[0], 2 * cy - a[1]), (2 * cx - b[0], 2 * cy - b[1])
        pts += [(min(a[0], b[0]) - w / 2, min(a[1], b[1]) - w / 2), (max(a[0], b[0]) + w / 2, max(a[1], b[1]) + w / 2)]
    band["extent"] = (min(p_[0] for p_ in pts), min(p_[1] for p_ in pts), max(p_[0] for p_ in pts), max(p_[1] for p_ in pts))
    if turned:
        svg = [f'<g transform="rotate(180 {cx:.1f} {cy:.1f})">'] + svg + ["</g>"]
    allrows = list(srow.values()) + list(nrow.values())
    band["fold"] = dict(      # what page folding needs to choose a cut; coordinates as drawn here
        boxes=list(P.boxes), lines=list(P.lines), track_y=(Y(min(allrows)), Y(max(allrows))),
        zones=[(X(x[n]) - rowh * 0.6, X(x[n]) + rowh * 0.6) for n, d in nodes.items() if d["kind"].startswith("turn")] +
              [(X(x[n]) - rowh * 1.2, X(x[n]) + rowh * 1.2) for n, d in nodes.items() if d["kind"] == "dx"] +
              [(X(x[n]) - rowh * 0.8, X(x[n]) + rowh * 0.8) for n, d in nodes.items() if d["kind"] == "switch"],
        head=labels.text_width(f"{(title or '').upper()} (CONTINUED)", 12, "bold", 1.5) if title else 0,
        head_y=(top + 4 + lead - 10, top + 4 + lead + 4))      # the title a continued row repeats, and its room
    return svg + text, X(max(x.values())) + 110, bottom - top + 14


TITLE_CLEAR = 22            # how far past the first row a station bar may reach before the rows are moved down


def number_sides(opts):
    """The `switch_number_side` preference, {switch label: "above" or "below"}, its shape checked."""
    got = opts.get("switch_number_side")
    if got is None:
        return {}
    if not isinstance(got, dict):
        raise SchematicError(f"switch_number_side must be an object of switch label to side, as {{\"20\": \"above\"}}, not {got!r}")
    for label, side in got.items():
        if side not in ("above", "below"):
            raise SchematicError(f"switch_number_side for switch {label}: the side must be above or below, not {side!r}")
    return got


def check_number_sides(nodes, opts, where):
    """Stop when `switch_number_side` names no switch of `nodes`, an input's whole graph, or one switch twice (with and
    without the star of a moved switch); `where` is its name."""
    seen, lost = {}, []
    for label in sorted(number_sides(opts)):
        hits = switches_named(nodes, label)
        lost += [] if hits else [label]
        for n in hits:
            if seen.setdefault(n, label) != label:
                raise SchematicError(f"{where}: switch_number_side names switch {label} and switch {seen[n]}, which are the "
                                     "same switch: keep one")
    if lost:
        raise SchematicError(f"{where}: switch_number_side names switch {', '.join(lost)}, which this input does not have "
                             "(a switch number, as drawn; a double crossover's stands over its middle)")


def bar_span(band, e, X):
    """(left x, right x) of a station's bar: over its switches and the whole of the tracks it lists that touch them;
    None when the band has none of its switches."""
    nodes, strands, x = band["nodes"], band["strands"], band["x"]
    xs = [X(x[n]) for n, d in nodes.items() if d["kind"] == "switch" and d["label"] in e["switches"]]
    if not xs:
        return None
    xs += [X(x[n]) for sid in stations.listed_strands(band, e)
           for n in (strands[sid]["src"][0], strands[sid]["dst"][0]) if n in x]
    return min(xs) - 10, max(xs) + 10


def bar_reach(name, totals):
    """How far a station's name, and its car count when it has one, reach beyond its bar."""
    return 28 if totals.get(name) else 17


BAR_PAD = 2                 # clear space between a station bar with its words and the next


def bar_box(name, side, a, b, y, totals, push=0):
    """(left x, right x, highest y, lowest y) that a station bar at `y` takes with its ticks, name and car count;
    `push`: how much further out it may still be moved."""
    half, reach = labels.text_width(name.upper(), 12, "bold", 1) / 2, bar_reach(name, totals) + push
    mid = (a + b) / 2
    return (min(a, mid - half), max(b, mid + half)) + ((y - reach, y + 6) if side == "top" else (y - 6, y + reach))


def overlaps(p, q):
    """Whether two bar_box boxes come closer than BAR_PAD."""
    return p[0] < q[1] + BAR_PAD and q[0] < p[1] + BAR_PAD and p[2] < q[3] + BAR_PAD and q[2] < p[3] + BAR_PAD


def close_bars(band, opts, X, drawn, totals, turned=False):
    """[{"name", "side", "a", "b", "y", "gap", "past"}] of the bars that stand close to the tracks (stations.py, `at`
    tracks or span), from left x `a` to right x `b`, `y` below the band's top row: `gap` units beyond the row they stand
    over. `side` is the side as laid out, as plan_bars gives it. Two that would lie on each other are kept apart: the
    outer one moves further out, past the other, and `past` names those it was moved past."""
    y0, rowh, out = min(band["R"]["srow"].values()), opts["rowh"], []
    for name, e in stations.entries(opts).items():
        ends = bar_span(band, e, X) if e["at"] != "band" else None
        if ends is None:
            continue
        a, b = ends
        side = e["side"] if not turned else {"top": "bottom", "bottom": "top"}[e["side"]]
        rows = stations.own_rows(band, e, drawn) if e["at"] == "tracks" else [
            r for pts in drawn.values() for p, q in zip(pts, pts[1:]) for r in rows_within(p, q, X, a, b)]
        y = (min(rows) - y0) * rowh - e["gap"] if side == "top" else (max(rows) - y0) * rowh + e["gap"]
        out.append({"name": name, "side": side, "a": a, "b": b, "y": y, "gap": e["gap"], "past": []})
    box = lambda c: bar_box(c["name"], c["side"], c["a"], c["b"], c["y"], totals)
    done = []
    for c in sorted(out, key=lambda c: -c["y"] if c["side"] == "top" else c["y"]):      # the innermost keeps its place
        while hit := next((d for d in done if overlaps(box(c), box(d))), None):
            _, _, high, low = box(hit)
            c["y"] = high - BAR_PAD - 6 if c["side"] == "top" else low + BAR_PAD + 6
            c["past"].append(hit["name"])
        done.append(c)
    return out


def rows_within(p, q, X, a, b):
    """The rows at the two ends of the part of a drawn line p to q (column, row) that lies between a and b across the
    page; empty when none does."""
    (x1, r1), (x2, r2) = sorted(((X(p[0]), p[1]), (X(q[0]), q[1])))
    lo, hi = max(a, x1), min(b, x2)
    if lo > hi:
        return []
    return [r1, r2] if x1 == x2 else [r1 + (r2 - r1) * (v - x1) / (x2 - x1) for v in (lo, hi)]


def draw_close_bars(close, totals, Y, y0, svg, label, P, band, drawn, X):
    """The bars of close_bars, with their names and car counts beyond them; `y0`: the band's top row. A bar that would lie
    on a track stops, with the station's name: only its `gap` can clear it. One moved out past another bar onto a track
    stops with both names. What its name lands on is a label fault, as any label's."""
    for c in close:
        name, side, a, b = c["name"], c["side"], c["a"], c["b"]
        sign = 1 if side == "bottom" else -1
        yb = Y(y0) + c["y"]
        for pts in drawn.values():
            for p, q in zip(pts, pts[1:]):
                at = [Y(r) for r in rows_within(p, q, X, a, b)]
                if at and min(at) < max(yb, yb - 6 * sign) + 1 and max(at) > min(yb, yb - 6 * sign) - 1:
                    if c["past"]:
                        raise SchematicError(f"station_side for {name} and {' and '.join(c['past'])}: their bars would lie on "
                                             f"each other, and {name}'s, moved clear, would lie on a track; give one another "
                                             "gap or side")
                    raise SchematicError(f"station_side for {name}: its bar, {c['gap']:g} from its row, would lie on a track; "
                                         "give it another gap, or at span to stand beyond every track over its length")
        bracket(svg, P, f"M{a:.1f},{yb - 6 * sign:.1f} L{a:.1f},{yb:.1f} L{b:.1f},{yb:.1f} L{b:.1f},{yb - 6 * sign:.1f}",
                [(a, yb - 6 * sign), (a, yb), (b, yb), (b, yb - 6 * sign)])
        bar_words(label, name, totals, side, (a + b) / 2, yb)


def bar_words(label, name, totals, side, mid, yb):
    """A station's name beyond its bar at `yb`, and beyond that its car count when it has one."""
    dy, dc = (14, 25) if side == "bottom" else (-7, -21)        # the name is nearest the bar and the count outside it
    label(mid, yb + dy, name.upper(), 12, weight="bold", extra='letter-spacing="1"')
    if totals.get(name):
        label(mid, yb + dc, f"{totals[name]} CARS", 8, extra='letter-spacing="0.5"')


def plan_bars(band, opts, X, totals, turned=False, close=(), lane_h=30, low=0):
    """[(station, side, left x, right x, lane)] for each station bar. A bar spans its switches, and the whole of
    the tracks it lists that touch its switches; bars that overlap along the band stack in lanes, on each side
    separately. `side` is the side as drawn, so on a band turned end for end the bar is laid out on the opposite side
    and the turn brings it to the side asked for. A bar that stands close to the tracks is close_bars'; a bar
    here takes the first lane where it also clears those (`close`), lanes being `lane_h` apart and the lowest row `low`
    below the top one."""
    lanes = {"top": [], "bottom": []}
    beside = [bar_box(c["name"], c["side"], c["a"], c["b"], c["y"], totals) for c in close]

    def clear(name, side, a, b, lane):      # TAG_ROOM: a stacked helix tag may still push these bars out that much
        y = -34 - lane * lane_h if side == "top" else low + 34 + lane * lane_h
        return not any(overlaps(bar_box(name, side, a, b, y, totals, TAG_ROOM), c) for c in beside)

    found = []
    for name, e in stations.entries(opts).items():
        ends = bar_span(band, e, X) if e["at"] == "band" else None
        if ends is None:
            continue
        a, b = ends
        side = e["side"] if not turned else {"top": "bottom", "bottom": "top"}[e["side"]]
        taken = lanes[side]
        lane = next(i for i in itertools.count() if clear(name, side, a, b, i) and
                    all(b < p or a > q for p, q in (taken[i] if i < len(taken) else ())))
        taken.extend([] for _ in range(lane + 1 - len(taken)))
        taken[lane].append((a - 30, b + 30))
        found.append((name, side, a, b, lane))
    return found


def bracket(svg, P, d, pts, w=1.4):
    """A square bracket (a station bar or an interlocking limit): its path, and its segments as obstacles."""
    svg.append(f'<path d="{d}" stroke-width="{w}"/>')
    for a, b in zip(pts, pts[1:]):
        P.line(a, b, w)


def cp_ref(ref):
    """A switch as a control point lists it: text, without the star of a moved switch."""
    return str(ref).rstrip("*")


def cp_nodes(nodes, refs):
    """{ref: [node ids]} of the switches and double crossovers a control point lists (a crossover's two halves
    share one number, so one ref can name two nodes)."""
    want = {cp_ref(r) for r in refs}
    found = {r: [] for r in want}
    for n, d in nodes.items():
        if d["kind"] in ("switch", "dx") and cp_ref(d.get("label") or "") in want:
            found[cp_ref(d["label"])].append(n)
    return found


def check_control_points(opts, bands, name):
    """Every switch of every control point must be on a track of this input, and all on one band: a bracket
    pair cannot be drawn across two sheets. `bands`: [(title, band, options)]. Raises SchematicError."""
    for cp_name, cp in opts.get("control_points", {}).items():
        where = {}
        for title, band, _ in bands:
            for ref, ids in cp_nodes(band["nodes"], cp["switches"]).items():
                if ids:
                    where.setdefault(ref, set()).add(title)
        missing = sorted({cp_ref(r) for r in cp["switches"]} - set(where))
        if missing:
            raise SchematicError(f"control point {cp_name} ({name}): switch {', '.join(missing)} is not on the plan")
        titles = sorted(set().union(*where.values()))
        if len(titles) > 1:
            raise SchematicError(f"control point {cp_name} ({name}) has switches on more than one band "
                                 f"({', '.join(titles)}); a limit bracket needs one band")


def _bracket_lines(ex, top, bot):
    return [((ex, top), (ex, bot), 1.4)]


def _unplaced(P, extra):
    """How many pending labels would find no free position if the lines `extra` were added: the label solve is
    tried on a copy of the placer, so nothing is changed."""
    t = labels.Placer()
    t.lines, t.boxes, t.asks = P.lines + extra, list(P.boxes), P.asks
    t.solve()
    return len(t.unplaced)


OFFSETS = (14, 20, 26, 32, 40, 50, 62, 76, 92, 110)      # how far outside the outermost switch a limit bracket may stand
SERIF = 5


def draw_control_points(band, drawn, opts, X, Y, svg, label, P):
    """Interlocking limits (layer 1 `control_points`: {name: {"code": optional, "switches": [labels]}}).

    A square bracket stands across the tracks just outside the outermost switch at each end, from the top
    to the bottom of the tracks that run through the interlocking's switches, serifs turned inward. It stops
    short of the next switch that is not the interlocking's and of a neighbour's bracket, and stands clear of
    marks already placed (masts, helix box). The quoted name, with the short code in brackets, is asked of the
    label placer like any other label, above the brackets first, then below. Nothing is drawn when
    `control_points` is not set, `show_limits` is off (the overall sheet) or the band lacks one of the switches."""
    nodes, x, srow, nrow = band["nodes"], band["x"], band["R"]["srow"], band["R"]["nrow"]
    strands = band["strands"]
    taken = []                                    # x of every bracket drawn on this band so far
    if not opts.get("show_limits"):               # limits belong on detail sheets: the overall sheet leaves them out
        return
    for name, cp in opts.get("control_points", {}).items():
        found = cp_nodes(nodes, cp["switches"])
        if not all(found.values()):               # a limit pair is drawn only where the whole interlocking is
            continue
        mine = [n for ids in found.values() for n in ids]
        xs = [X(x[n]) for n in mine]
        others = [X(x[n]) for n, d in nodes.items() if d["kind"] in ("switch", "dx") and n not in mine]
        through = {k for k in drawn if k in mine or (k in strands and (strands[k]["src"][0] in mine
                                                                         or strands[k]["dst"][0] in mine))}

        def span(ex):
            """Heights at which the interlocking's tracks cross x = ex, and those strands."""
            found = []
            for k in through:
                for (c1, r1), (c2, r2) in zip(drawn[k], drawn[k][1:]):
                    a, b = (X(c1), Y(r1)), (X(c2), Y(r2))
                    if min(a[0], b[0]) <= ex <= max(a[0], b[0]):
                        t = (ex - a[0]) / (b[0] - a[0]) if b[0] != a[0] else 0.0
                        found.append((a[1] + t * (b[1] - a[1]), k))
            return found

        free = []                                 # each pending label's free boxes, counted once per control point
        for ask in P.asks:
            boxes = [labels.text_box(px, py, an, ask["s"], ask["size"], ask["weight"], ask["spacing"])
                     for px, py, an in ask["cands"]]
            ok = [bx for bx in boxes if P.clear(bx)]
            if ok:
                free.append(ok)

        ends, ys, room = [], [], set()
        drawn_lines = []                          # this control point's brackets chosen so far
        for sign, edge in ((-1, min(xs)), (1, max(xs))):
            stops = [abs(o - edge) for o in others + taken if sign * (o - edge) > 0]
            cap = min(stops, default=OFFSETS[-1]) - 6      # stop before a neighbouring switch or bracket
            offs = [o for o in OFFSETS if o <= cap] or [max(cap, 3)]
            best = None
            for off in offs:
                ex = edge + sign * off
                found = span(ex)
                if not found:                      # a limit stands across a drawn track of its interlocking, or not at all
                    continue
                top, bot = min(y for y, _ in found) - 9, max(y for y, _ in found) + 9
                blocked = any(labels.boxes_overlap((ex - 0.7, top, ex + 0.7, bot), b, 1.0) for b in P.boxes) or any(
                    abs(a[0] - ex) < 4 and abs(b[0] - a[0]) < 0.5 and min(a[1], b[1]) < bot and max(a[1], b[1]) > top
                    for a, b, _ in P.lines)            # not on a bumper or another upright line
                hit = [[labels.seg_box_within((ex, top), (ex, bot), bx, 1.4 / 2 + labels.PAD) for bx in ok] for ok in free]
                harm = (_unplaced(P, drawn_lines + _bracket_lines(ex, top, bot)), sum(map(sum, hit)))   # then places lost
                onto = any(labels.boxes_overlap((ex - 0.7, top, ex + 0.7, bot), b, 1.0) for b in getattr(P, "arrows", ()))
                key = (onto, blocked or harm[0] > 0, harm[0], blocked, harm[1])   # never on an arrow; then clean; then fewest faults
                if best is None or key < best[0]:
                    best = (key, ex, top, bot, found)
                if not key[0] and key[1] is False and not harm[1]:
                    break
            if best is None:                   # no track of the interlocking reaches out: stand at its own switches
                rows = [Y(nrow[n]) if n in nrow else Y(srow[t]) for n in mine
                        for t in ([nodes[n]['ins'].get('A') or nodes[n]['outs'].get('A')]
                                  if n in nrow else [i for i, _ in dx_tracks(nodes, n)])]
                best = (None, edge + sign * 3, min(rows) - 9, max(rows) + 9, [])
            ex, top, bot, found = best[1:]
            free = [[bx for bx in ok if not labels.seg_box_within((ex, top), (ex, bot), bx, 1.4 / 2 + labels.PAD)]
                    for ok in free]
            free = [ok for ok in free if ok]
            ends.append((ex, top, bot, -SERIF * sign))
            drawn_lines += _bracket_lines(ex, top, bot)
            ys += [top, bot]
            room.update(k for _, k in found)
        for ex, top, bot, dx in ends:
            bracket(svg, P, f"M{ex + dx:.1f},{top:.1f} L{ex:.1f},{top:.1f} L{ex:.1f},{bot:.1f} L{ex + dx:.1f},{bot:.1f}",
                    [(ex + dx, top), (ex, top), (ex, bot), (ex + dx, bot)])
            taken.append(ex)
        y1, y2 = min(ys), max(ys)
        text = f'"{name.upper()}"' + (f" [{cp['code']}]" if cp.get("code") else "")
        lo, hi = ends[0][0], ends[1][0]
        mid, size, quarter = (lo + hi) / 2, opts["name_px"], (hi - lo) / 4
        cands = [(mx, yy, "middle") for yy in (y1 - 3, y1 - 3 - size - 2, y2 + size + 2, y2 + 2 * size + 4)
                 for mx in (mid, mid - quarter, mid + quarter)]
        P.ask("control point", text, size, cands, weight="bold", spacing=0.4,
              room=sorted(k for k in room if can_grow(band, k)),
              emit=lambda xy, t=text: label(xy[0], xy[1], t, size, anchor=xy[2], weight="bold",
                                            extra='letter-spacing="0.4"'))


def _along(pts, dist):
    """The point at a distance along a polyline, and the unit direction of the segment it falls on."""
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        L = math.hypot(x2 - x1, y2 - y1)
        if L and dist <= L:
            t = dist / L
            return (x1 + t * (x2 - x1), y1 + t * (y2 - y1)), ((x2 - x1) / L, (y2 - y1) / L)
        dist -= L
    (x1, y1), (x2, y2) = pts[-2], pts[-1]
    L = math.hypot(x2 - x1, y2 - y1) or 1
    return (x2, y2), ((x2 - x1) / L, (y2 - y1) / L)


def signal_spot(pts, cm, edge_cm, cell, slide=0.0):
    """Where on a drawn run (screen polyline starting at the switch or end the move is heading for) a mast goes.

    A mast at the switch (cm 0) stands just outside the points, on the first level stretch. A mast out on the
    run goes at its share of the run's real length, moved onto the nearest level stretch. Returns the point and
    the direction of the governed move (back toward the start of the polyline)."""
    segs, d0 = [], 0.0
    if not any(_level(a, b) and b != a for a, b in zip(pts, pts[1:])):
        return None                 # no level stretch on this run: the caller draws the mast along the slope
    for a, b in zip(pts, pts[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L and _level(a, b):
            segs.append((d0, d0 + L))
        d0 += L
    total = d0
    if not segs:
        segs = [(0.0, total)]
    if cm <= 0.5:
        want = segs[0][0] + min((0.7 + slide) * cell, (segs[0][1] - segs[0][0]) * 0.8)
    else:
        want = total * min(max(cm / max(edge_cm, 1), 0.0), 1.0)
        a, b = min(segs, key=lambda sg: 0 if sg[0] <= want <= sg[1] else min(abs(want - sg[0]), abs(want - sg[1])))
        margin = min(0.7 * cell, (b - a) / 2)
        want = min(max(want + slide * cell, a + margin), b - margin)
    p, u = _along(pts, want)
    return p, (-u[0], -u[1])


LONG_SLOPE_CELLS = 2.5      # a mast at the points stays on its run's first level stretch unless the slope before
                            # it is longer than this: then the level stretch is too far from the switch it guards


def _level(a, b):
    return abs(b[1] - a[1]) < 0.01


def _length(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def leading_slope(pts):
    """The sloped stretch a run leaves its start on, as a polyline, or None when the run starts level."""
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        if a == b:
            continue
        if _level(a, b):
            break
        out.append(b)
    return out if len(out) > 1 else None


def slope_at_points(pts, cm, cell):
    """The slope a mast at the points (cm about 0) is drawn on: the run's leading slope when it is longer than
    LONG_SLOPE_CELLS cells, else None (the mast goes on the first level stretch as usual)."""
    lead = leading_slope(pts) if cm <= 0.5 else None
    return lead if lead and _length(lead) > LONG_SLOPE_CELLS * cell else None


def draw_sloped_signal(sg, pts, half, heads, r, arm, stem, gap, dash, opts, svg, label, P, strict=False):
    """A mast on a run that is all slope (a ladder link): the symbol is drawn along the slope, on the right-hand
    side of the move; its name stays level, in line behind the stem (as the Book has it) or beside the symbol.
    The other side of the track is used only when the right-hand side has no room at all. With `strict`, a
    mast that fits nowhere on the slope is not drawn and False is returned, so the caller can place it elsewhere."""
    L = _length(pts)
    length = arm + 2 * r * heads
    size = opts["num_px"]
    w = labels.text_width(sg["mast"], size, "normal", 0.0)

    def name_cands(t):
        """Where the name may go: in line behind the stem, in line beyond the circles, then level beside."""
        cx, cy, deg, box = t
        c, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        reach = (w * abs(c) + 0.72 * size * abs(sn)) / 2       # half the name's extent along the slope
        out = []
        for d in (-(reach + 2.5), length + reach + 2.5, -(reach + 5)):
            for k in (0, 1.5, -1.5, 3, -3, 4.5, -4.5):      # also shifted across the slope, toward the middle of a gap
                mx, my = cx + c * d - sn * k, cy + sn * d + c * k
                out.append((mx, my + 0.36 * size, "middle"))
        mx, my = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        out += [(box[2] + 2, my + 0.36 * size, "start"), (box[0] - 2, my + 0.36 * size, "end"),
                (mx, box[3] + 0.72 * size + 1.5, "middle"), (mx, box[1] - 1.5, "middle")]
        return out

    def fits(t):
        """The symbol's own shape (stem, circles) clear of every line, and room for the name on one side."""
        cx, cy, deg, box = t
        c, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        at = lambda a, b: (cx + a * c - b * sn, cy + a * sn + b * c)
        spots = [(at(0, -stem / 2), 0.5), (at(0, stem / 2), 0.5), (at(0, 0), 0.5)]
        spots += [(at(arm + r + 2 * r * h, 0), r) for h in range(heads)]
        for a, b, w in P.lines:
            if any(labels.seg_point(a, b, q) < rad + w / 2 + 0.6 for q, rad in spots):
                return False
        if any(labels.boxes_overlap(box, o, 0.6) for o in P.boxes):
            return False
        return any(P.clear(labels.text_box(x, y, an, sg["mast"], size, "normal"), 0.6)
                   for x, y, an in name_cands(t))

    tries = []
    for hand in (1, -1):                        # right-hand side first; the other side only when it is blocked
        for f in (1 / 3, 1 / 2, 2 / 3):
            (px, py), u = _along(pts, L * f)
            tx, ty = -u[0], -u[1]               # the governed move runs back toward the start of pts
            nx, ny = -ty * hand, tx * hand      # hand 1: right-hand side of that move (screen y points down)
            off = half + gap + r
            cx, cy = px + nx * off, py + ny * off
            deg = math.degrees(math.atan2(ty, tx))
            c, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
            xy = [(cx + a * c - b * sn, cy + a * sn + b * c) for a, b in ((0, -stem / 2), (0, stem / 2), (length, -r), (length, r))]
            box = (min(p[0] for p in xy), min(p[1] for p in xy), max(p[0] for p in xy), max(p[1] for p in xy))
            tries.append((cx, cy, deg, box))
            if fits(tries[-1]):
                break
        else:
            continue
        break
    if strict and not fits(tries[-1]):
        return False
    cx, cy, deg, box = tries[-1] if fits(tries[-1]) else tries[0]
    parts = [f'<path d="M0,{-stem / 2} L0,{stem / 2} M0,0 L{arm},0" stroke-width="0.9"/>']
    parts += [f'<circle cx="{arm + r + 2 * r * h:.1f}" cy="0" r="{r}" stroke-width="0.9" fill="#fff"{dash}/>'
              for h in range(heads)]
    svg.append(f'<g transform="translate({cx:.1f},{cy:.1f}) rotate({deg:.1f})">' + "".join(parts) + "</g>")
    P.box(box)
    P.ask("mast", sg["mast"], size, name_cands((cx, cy, deg, box)),        # on a slope: no track to lengthen
          emit=lambda q, t=sg["mast"]: label(q[0], q[1], t, size, anchor=q[2]))
    return True


def mast_piece(sg, strands, nodes):
    """The drawn piece a mast stands on: (strand, cm from the piece's start, piece cm, start node), or None when
    the mast is on a part of its run that this band does not draw. A run that joins two levels is cut into halves
    `x` and `y`, one on each band, and the mast goes on the half its distance falls in. A run that doubles back is
    drawn as two fold halves joined at a turnback; the mast stays on the half its toward end is on, and on a loop
    (a run with both ends at one switch) on the half that leaves that switch from the mast's `leg`
    (loop_leg_piece). `nodes` are the band's."""
    edge, tn, cm = sg["_edge"], sg["_toward_node"], sg["cm_from_toward"]
    pieces = [k for k, st in strands.items() if st["edge"] in (edge, edge + "x", edge + "y")]
    if not pieces:
        return None
    length = {k: strands[k].get("cut_cm", strands[k]["cm"] / 2 if k.endswith((".0", ".1")) else strands[k]["cm"])
              for k in pieces}      # a track cut short on a detail sheet counts only the part drawn
    ends = {k: (strands[k]["src"][0], strands[k]["dst"][0]) for k in pieces}
    leg_piece = loop_leg_piece(sg, pieces, strands, nodes)
    if leg_piece is not None and tn not in ends[leg_piece]:
        raise SchematicError(f"mast {sg['mast']}: its leg {sg['leg']} is on track {strands[leg_piece]['name'] or leg_piece}"
                             f", which does not reach the node it is measured from ({tn})")
    first = leg_piece or next((k for k in pieces if tn in ends[k]), None)
    if first is None:                       # the toward end is on another band: start at this band's cut end
        first = pieces[0]
        start = next((n for n in ends[first] if n.startswith("LINK:")), ends[first][0])
        cm -= sg["edge_cm"] - sum(length.values())
    else:
        start = tn
    if cm < -0.5:
        return None
    if first.endswith((".0", ".1")):        # fold halves are drawn equal, which the real halves rarely are, so a
        return first, min(max(cm, 0.0), length[first]), length[first], start   # mast keeps to its toward end's half
    if cm > length[first] + 0.5:            # past this band's cut end: drawn on the other band
        return None
    return first, max(cm, 0.0), length[first], start


def loop_leg_piece(sg, pieces, strands, nodes):
    """The piece of a loop a mast stands on, by its signals entry's `leg`, or None when its run is no loop as drawn
    here. A loop is a run whose two ends are legs of one switch (a balloon loop: both its fold halves end at that
    switch); nothing else says which half a mast is on, so its `leg`, the switch's leg (port, as the plan graph
    names it) its half leaves from, must name one of the two. Stops when it is missing or names neither; a loop
    drawn as one piece (both ends of one strand at the switch) cannot show which end a mast stands at, and stops
    too. On a run that is no loop a `leg`, if given, must name the leg the run meets its toward switch at."""
    at = collections.defaultdict(set)       # switch -> {(port, piece)}: the run's ends at a switch
    for k in pieces:
        for n, port in (strands[k]["src"], strands[k]["dst"]):
            if n in nodes and not nodes[n]["kind"].startswith("turn") and not n.startswith("LINK:"):
                at[n].add((str(port), k))
    leg = sg.get("leg")
    loops = {n: ends for n, ends in at.items() if len({p for p, _k in ends}) > 1}
    if not loops:
        mine = {p for p, _k in at.get(sg["_toward_node"], ())}
        if leg is not None and mine and str(leg) not in mine:
            raise SchematicError(f"mast {sg['mast']}: leg {leg!r} is not where its run meets switch "
                                 f"{sg.get('toward') or sg['_toward_node']} (leg {', '.join(sorted(mine))})")
        return None
    if len(loops) > 1:
        raise SchematicError(f"mast {sg['mast']}: its run {sg['_edge']} has two ends at each of "
                             f"{', '.join(sorted(loops))}: no leg can tell its pieces apart")
    (switch, ends), = loops.items()
    legs = sorted({p for p, _k in ends})
    name = nodes[switch].get("label") or switch
    if not isinstance(leg, str) or leg not in legs:
        raise SchematicError(f"mast {sg['mast']}: its run {sg['_edge']} is a loop with both ends at switch {name} "
                             f"(legs {' and '.join(legs)}), so its signals entry must name the leg its half leaves "
                             f"from in \"leg\" ({' or '.join(legs)}); it has {leg!r}")
    hits = sorted({k for p, k in ends if p == leg})
    if len(hits) != 1 or any(p != leg for p, k in ends if k == hits[0]):
        raise SchematicError(f"mast {sg['mast']}: the loop {sg['_edge']} at switch {name} is drawn as one piece "
                             "with both ends at the switch, so its leg cannot pick the end the mast stands at")
    return hits[0]


def draw_signals(band, drawn, opts, X, Y, svg, label, P):
    """Masts in the style of the NYAMR Physical Characteristics Book: a stem across the mast's foot, a short arm,
    one open circle per head pointing the way the mast governs, the name beyond the stem. Each sits on the
    right-hand side of the track for its direction of travel. Virtual masts are not drawn; planned ones are
    dashed."""
    nodes, strands = band["nodes"], band["strands"]
    r, arm, stem, gap = 3.6, 4.0, 8.0, 2.0
    for sg in opts["signals"]:
        if sg["kind"] == "virtual":
            continue
        spot = mast_piece(sg, strands, nodes)
        if spot is None:                    # its run, or the part of it the mast stands on, is on another band
            continue
        k, at, piece_cm, start = spot
        at_points = sg["cm_from_toward"] <= 0.5     # the mast's own distance, before a cut or fold shifts it
        sg = dict(sg, cm_from_toward=at, edge_cm=piece_cm)
        pts = [(X(c), Y(rw)) for c, rw in drawn[k]]
        if strands[k]["dst"][0] == start:
            pts = pts[::-1]
        half = (opts["main_w"] if strands[k]["main"] else opts["side_w"]) / 2
        heads = sg.get("heads", 1)
        dash = ' stroke-dasharray="1.6 1.2"' if sg["kind"] == "planned" else ""
        if signal_spot(pts, sg["cm_from_toward"], sg["edge_cm"], opts["cell"]) is None:
            draw_sloped_signal(sg, pts, half, heads, r, arm, stem, gap, dash, opts, svg, label, P)
            continue
        at_points = at_points and start == sg["_toward_node"]       # not a cut end on another band's side
        lead = slope_at_points(pts, sg["cm_from_toward"], opts["cell"]) if at_points else None
        if lead and draw_sloped_signal(sg, lead, half, heads, r, arm, stem, gap, dash, opts, svg, label, P, strict=True):
            continue        # at the points, on a long slope: stand on it, not on a level stretch far from the switch
        best = None
        for slide in (0.0, 0.5, 1.0, -0.4, 1.5, 2.0):      # slide along the level stretch until the symbol is clear
            cm = sg["cm_from_toward"]
            (px, py), (tx, ty) = signal_spot(pts, cm, sg["edge_cm"], opts["cell"], slide)
            tx = 1.0 if tx >= 0 else -1.0
            side = 1 if tx > 0 else -1             # right-hand side: below for a move to the right, above to the left
            cy = py + side * (half + gap + r)
            xs = (px, px + tx * (arm + 2 * r * heads))
            sym = (min(xs), cy - max(r, stem / 2), max(xs), cy + max(r, stem / 2))
            if P.clear(sym, 0.8):
                best = (px, py, tx, cy, sym)
                break
            best = best or (px, py, tx, cy, sym)
        px, py, tx, cy, sym = best
        P.box(sym)
        svg.append(f'<path d="M{px:.1f},{cy - stem / 2:.1f} L{px:.1f},{cy + stem / 2:.1f} '
                   f'M{px:.1f},{cy:.1f} L{px + tx * arm:.1f},{cy:.1f}" stroke-width="0.9"/>')
        for h in range(sg.get("heads", 1)):
            cx = px + tx * (arm + r + 2 * r * h)
            svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" stroke-width="0.9" fill="#fff"{dash}/>')
        far = px + tx * (arm + 2 * r * heads)
        yb = cy + opts["num_px"] * 0.36
        near_an, far_an = ("end", "start") if tx > 0 else ("start", "end")
        out_y = cy + (1 if cy > py else -1) * (r + 1 + 0.72 * opts["num_px"])     # outside the symbol, away from the track
        cands = [(px - tx * 2.5, yb, near_an), (far + tx * 2, yb, far_an),
                 ((px + far) / 2, out_y + (0.72 * opts["num_px"] if cy > py else 0), "middle")]
        P.ask("mast", sg["mast"], opts["num_px"], cands, room=[k] if can_grow(band, k) else [],
              emit=lambda xy, t=sg["mast"]: label(xy[0], xy[1], t, opts["num_px"], anchor=xy[2]))


MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def title_fields(opts):
    """The title block's own fields, from the options `date` (YYYY-MM-DD), `revision` and `sheet` ("1 of 1"):
    e.g. ["NOV 14, 2026", "REV 1", "SHEET 1 OF 1"]. Each is left out when not set; none set, no column."""
    out = []
    if opts.get("date"):
        try:
            d = datetime.date.fromisoformat(str(opts["date"]))
        except ValueError:
            raise SchematicError(f"preference date must be a real date written YYYY-MM-DD, not {opts['date']!r}") from None
        out.append(f"{MONTHS[d.month - 1]} {d.day}, {d.year}")
    if opts.get("revision") not in (None, ""):
        out.append(f"REV {opts['revision']}")
    if opts.get("sheet"):
        out.append(f"SHEET {str(opts['sheet']).upper()}")
    return out


def stretch(widest, share, w):
    """How many times longer `equal_width` draws a band `w` wide, `share` of the widest being asked for."""
    return min(2.5, widest * share / max(w, 1))


def left_of(opts, key, w, total_w):
    """Where a band `w` wide starts on a page `total_w` wide when it is not folded, by its band_align and band_shift."""
    room = total_w - 120 - w
    side = opts.get("band_align", {}).get(key, "centre")
    return PAGE_LEFT + {"left": 0, "right": room}.get(side, room / 2) + opts.get("band_shift", {}).get(key, 0)


def page_places(bands, opts):
    """[(a, k)] for each of `bands`, [(title, band, options)]: column c stands at a + k * c on the page, in drawing units,
    when no band is folded; k is negative on a band turned end for end. As page_svg places them, without drawing."""
    sized = []
    for title, band, o in bands:
        x, key = band["x"].values(), band_key(title)
        cell = o.get("band_cell", {}).get(key, o["cell"])
        sized.append([key, min(x), max(x), cell, key in o.get("rotate_bands", ()), band.get("nudge", 0)])
    if opts.get("equal_width"):
        widest = max((x1 - x0) * cell for _, x0, x1, cell, *_ in sized)
        for s in sized:
            s[3] *= stretch(widest, opts.get("band_width", {}).get(s[0], 1.0), (s[2] - s[1]) * s[3])
    total_w = max((x1 - x0) * cell for _, x0, x1, cell, *_ in sized) + 120
    out = []
    for key, x0, x1, cell, turned, nudge in sized:
        left = left_of(opts, key, (x1 - x0) * cell, total_w) + nudge
        out.append((left + x1 * cell, -cell) if turned else (left - x0 * cell, cell))
    return out


def page_svg(bands, opts):
    """The finished page as SVG text."""
    pw, ph, m = 1056, 816, 48
    names = {band_key(title) for title, *_ in bands}
    seen = set()
    for o in [opts] + [own[0] for _, _, *own in bands if own]:   # a band named in these settings must exist
        if id(o) in seen:
            continue
        seen.add(id(o))
        for key in BAND_SETTINGS:
            unknown = set(o.get(key) or ()) - names
            if unknown:
                raise SchematicError(f"{key} names {', '.join(sorted(unknown))}, which is not a band "
                                     f"(bands: {', '.join(sorted(names))})")
    own_legends = any(band_key(title) in (own[0] if own else opts).get("band_legend", {})
                      or band_key(title) in (own[0] if own else opts).get("rotate_bands", ())
                      for title, _, *own in bands)        # a turned band needs its own legend too
    top, foot = (56 if own_legends else 96), 100       # clear of the page's direction legend and the title block
    sized = []
    for title, band, *own in bands:           # measure first, so every band can be centred
        o = own[0] if own else opts
        if own_legends:                       # each band says its own direction; no page legend
            o = dict(o, _band_legends=True)
        if opts.get("band_gap") is not None:  # a page setting: every band is measured to its lowest label
            o = dict(o, band_gap=opts["band_gap"])
        _, w, bottom = draw_band(band, title, o, 0, 0)
        sized.append([title, band, o, w - 110, bottom])
    if opts.get("equal_width"):               # stretch the narrower bands along their length to match the widest
        widest = max(w for *_, w, _ in sized)
        for item in sized:
            title, band, o, w, _ = item
            key = band_key(title)
            cell = o.get("band_cell", {}).get(key, o["cell"])
            share = opts.get("band_width", {}).get(key, 1.0)        # owner's hint: this band a little narrower
            factor = stretch(widest, share, w)
            item[2] = dict(o, band_cell=dict(o.get("band_cell", {}), **{key: cell * factor}))
            _, w2, bottom = draw_band(band, title, item[2], 0, 0)
            item[3], item[4] = w2 - 110, bottom
    gap = opts.get("band_gap", 78)            # band_gap also measures each band to its lowest label (draw_band)
    total_h = sum(h for *_, h in sized) + gap * (len(sized) - 1) + 30
    total_w = max(w for *_, w, _ in sized) + 120

    def scale_of(tw, th):
        return min(opts.get("max_scale", 1.0), (pw - 2 * m) / tw, (ph - top - foot) / th)

    scale = scale_of(total_w, total_h)
    rows = [(i, None, 0, 1) for i in range(len(sized))]      # (band, its part of the row, which row of it, rows)
    chosen = fold.plan(sized, opts, scale_of, band_key)      # style rule 24: bands too long for the page fold into rows
    if chosen:
        rows, scale, total_w, total_h = chosen["entries"], chosen["scale"], chosen["total_w"], chosen["total_h"]
        shifted = {sized[i][0] for i, seg, *_ in rows
                   if seg and opts.get("band_align", {}).get(band_key(sized[i][0]), "centre") != "centre"}
        opts["_folds"].append(
            f"page folding: scale {chosen['base']:.2f} -> {chosen['scale']:.2f}; " +
            "; ".join(f"{t} cut at {', '.join(f'{c:.0f}' for c in cl)}" + ("" if ok else " (through something)")
                      for t, cl, ok in chosen["notes"]) +
            (f"; band_align ignored for {', '.join(sorted(shifted))}" if shifted else ""))
    centred = None
    if opts.get("centre") and len(sized) == 1 and not chosen:     # one band centred by what is really drawn (detail sheets)
        title_, band_, o_ = sized[0][:3]
        draw_band(band_, title_, o_, 0, 0)
        x0, y0, x1, y1 = band_["extent"]
        w_, h_ = x1 - x0 + 20, y1 - y0 + 20
        scale = scale_of(w_, h_)
        centred = ((pw - w_ * scale) / 2 - (x0 - 10) * scale, top + ((ph - top - foot) - h_ * scale) / 2 - (y0 - 10) * scale)
    infos = {i: sized[i][1].get("fold") for i, *_ in rows}     # as drawn at the origin, before any later draw
    once = {}                                  # a folded band is drawn once; each row is a window onto that drawing
    body, y = [], 0 if centred else 30
    for i, seg, number, count in rows:
        title, band, o, w, h = sized[i]
        if seg is None:
            left = left_of(opts, band_key(title), w, total_w) + band.get("nudge", 0)       # `align_column`'s part of a column
            if centred:
                left = 0
            start = left
            part, _, _ = draw_band(band, title, o if centred else title_at(o, title, PAGE_LEFT), y, left)
            body += part
        else:
            if i not in once:
                margin = PAGE_LEFT - fold.ROW_LEFT - fold.shift_of(opts, band_key(title))      # as the first row sees it
                once[i] = draw_band(band, title, title_at(o, title, margin), 0, 0)[0]
            s, e = seg
            first, last = s is None, e is None
            s0 = 0.0 if first else s
            start = fold.ROW_LEFT + fold.shift_of(opts, band_key(title))       # where this row's first column sits
            xa = -5000 if first else start
            xb = 100000 if last else start + (e - s0)
            body.append(f'<clipPath id="fold{i}_{number}"><rect x="{xa:.1f}" y="-5000" width="{xb - xa:.1f}" height="100000"/></clipPath>')
            body.append(f'<g clip-path="url(#fold{i}_{number})"><g transform="translate({start - s0:.1f},{y:.1f})">')
            body += once[i]
            body.append("</g></g>")
            if number:                         # the title again at the head of a continued row
                lead = 18 if band_legend(o, title) else 0
                at = title_at(o, title, PAGE_LEFT).get("_title_x", start)
                body.append(f'<text x="{at:.1f}" y="{y + 4 + lead:.1f}" font-size="12" font-weight="bold" '
                            f'letter-spacing="1.5" fill="#000" stroke="none">{escape(title.upper())} (CONTINUED)</text>')
            fold.arrows(body, infos[i], o, y, seg, number, count, start)
        if "_placed" in opts:                  # where each row of the page stands: (band, start, its part of the band, cell, turned)
            key = band_key(title)
            opts["_placed"].append((i, start, seg, o.get("band_cell", {}).get(key, o["cell"]), key in o.get("rotate_bands", ())))
        y += h + gap
    ox = (pw - total_w * scale) / 2
    oy = top + ((ph - top - foot) - total_h * scale) / 2
    if centred:
        ox, oy = centred
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {pw} {ph}" width="{pw}" height="{ph}" '
           f'font-family="\'Helvetica Neue\',Helvetica,Arial,sans-serif">',
           f'<rect width="{pw}" height="{ph}" fill="#fff"/>',
           f'<rect x="24" y="24" width="{pw - 48}" height="{ph - 48}" fill="none" stroke="#000" stroke-width="1.5"/>',
           f'<g transform="translate({ox:.1f},{oy:.1f}) scale({scale:.4f})" fill="none" '
           f'stroke="#000" stroke-linecap="round" stroke-linejoin="round">'] + body + ["</g>"]
    cx = pw / 2
    if not own_legends:                       # one legend for the page, east to the right (style rule 12)
        svg.append(f'<text x="{cx - 20}" y="62" font-size="15" text-anchor="end" font-weight="bold" letter-spacing="2">'
                   f'&#8592; {escape(opts["left"].upper())}</text>')
        svg.append(f'<text x="{cx + 20}" y="62" font-size="15" text-anchor="start" font-weight="bold" letter-spacing="2">'
                   f'{escape(opts["right"].upper())} &#8594;</text>')
    bx, by = 24, ph - 24 - 64
    fields = title_fields(opts)
    tw = max([330] + [math.ceil(labels.text_width(line.upper(), 14 if i == 0 else 11, "bold" if i == 0 else "normal", 1)) + 20
                      for i, line in enumerate(opts["title"])])      # the box grows for a long title line
    svg.append(f'<rect x="{bx}" y="{by}" width="{tw}" height="64" fill="#fff" stroke="#000" stroke-width="1.5"/>')
    for i, line in enumerate(opts["title"]):
        svg.append(f'<text x="{bx + 10}" y="{by + 20 + i * 18}" font-size="{14 if i == 0 else 11}" '
                   f'font-weight="{"bold" if i == 0 else "normal"}" letter-spacing="1">{escape(line.upper())}</text>')
    if fields:                                # date, revision and sheet in a ruled column at the right of the box
        cx0 = bx + tw
        cw = max([104] + [math.ceil(labels.text_width(t, 9.5, "normal", 1)) + 16 for t in fields])
        svg.append(f'<rect x="{cx0}" y="{by}" width="{cw}" height="64" fill="#fff" stroke="#000" stroke-width="1.5"/>')
        for i, text in enumerate(fields):
            if i:
                svg.append(f'<path d="M{cx0},{by + i * 64 / 3:.1f} L{cx0 + cw},{by + i * 64 / 3:.1f}" stroke="#000" stroke-width="0.8"/>')
            svg.append(f'<text x="{cx0 + 8}" y="{by + 14.5 + i * 64 / 3:.1f}" font-size="9.5" letter-spacing="1">{escape(text)}</text>')
    svg.append("</svg>")
    return "\n".join(svg)





DEFAULTS = dict(cell=28, rowh=28, name_px=8.5, num_px=8, main_w=3.2, side_w=1.4, left="West", right="East",
                title=["Schematic diagram"], stations={}, left_end=None, ends={}, edits=[], levels=None)
