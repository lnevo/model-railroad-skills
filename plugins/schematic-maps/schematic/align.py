"""The `align_column` preference (layer 3): a switch drawn in the same column of the page as a switch of another band.

    "align_column": {"20": "5"}                                 # switch 20 straight above or below switch 5
    "align_column": {"20": {"switch": "5", "band": "Upper"}}    # the 5 of that band, where several bands have one
    "align_column": {"20@30": "5"}                              # of the two 20s of a crossover, the one a track joins to 30

The switch named by the key moves, the one in the value does not. It slides along its run as `column_offset` slides one
by a number (along.py), as many columns as put it nearest the other's place on the page, and what hangs off it goes
along: a switch that hangs off another aligned one, or off one that `column_offset` moves, moves by both. Everything else
stays where it is as far as it can. What is in the way is pushed only as far as it must go, tracks ahead being drawn
shorter first, and switches that stood in one column are kept in one where there is room; the band gets wider only when
that is not enough. No row changes and the order along each row stays. Bands start at different places on the page (each
is centred, say), so what is left, half a column as a rule and never more than one, is made up by drawing the whole band
that much further left or right (its "nudge"). The place on the page counts `band_align`, `band_shift`, `band_cell`,
`equal_width` and `rotate_bands`, and the bands' widths as the slides leave them.

It is applied once every band is laid out, so on the drawing that `mirror`, `switch_side` and `row_offset` left, and
before mileposts, numbers, names, station bars and the fault report. `column_offset` is worked out again together with
it: a switch it names still ends up exactly so far along, or both stop.

A band can be shifted once only. Where a second switch of the band cannot then be exactly in line, which happens only
between bands whose columns are not as wide as each other, or in line with two other bands, it goes to the nearest
column. Page folding cuts a band into rows that each start at the left, so a pair on a folded band is not in line as a
rule. What the finished page shows is measured (on_page), and each pair that is not in line is reported as a fault, not
refused.
"""
import math

from . import along
from .columns import refs
from .core import SchematicError, tidy
from .offsets import switches_named

IDLE = 8                # how many times the bands are gone over with no switch nearer its place before that is given up
WIDEST = 200            # columns: a band is not made wider than by this,
APART = 30              # nor than by this only to part two switches
AT = "_align_at"         # in an input's options: {label: {switch it names there: how to name that one alone, or None}}
NEAR = 0.1              # drawing units: closer than the page can show, as it is written with one decimal


class AlignError(SchematicError):
    """An `align_column` that cannot be drawn: the message names the switches at fault."""


def read(opts):
    """The `align_column` preference as {switch label: (label of the switch to line up with, its band or None)}, empty
    when absent, its shape checked."""
    got = opts.get("align_column")
    if got is None:
        return {}
    if not isinstance(got, dict):
        raise AlignError("align_column must be an object of switch label to the switch of another band to line it up "
                         f"with, as {{\"20\": \"5\"}}, not {got!r}")
    out = {}
    for label, to in got.items():
        if not isinstance(label, str) or not label.strip():
            raise AlignError(f"align_column: a switch label must be a non-empty string, not {label!r}")
        band = None
        if isinstance(to, dict):
            if set(to) != {"switch", "band"}:
                raise AlignError(f"align_column for switch {label}: an object value holds \"switch\" and \"band\", both, as "
                                 f"{{\"switch\": \"5\", \"band\": \"Upper\"}}, not {sorted(map(str, to))}")
            to, band = to["switch"], to["band"]
            if not isinstance(band, str) or not band.strip():
                raise AlignError(f"align_column for switch {label}: \"band\" must be a band's title or its first word, "
                                 f"not {band!r}")
        if not isinstance(to, str) or not to.strip():
            raise AlignError(f"align_column for switch {label}: the switch to line it up with must be a switch label, a "
                             f"non-empty string, not {to!r}")
        out[label] = (to, band)
    return out


def find(g, label):
    """The switches of `g`, an input's prepared graph, that `label` names: as offsets.switches_named, or, as the plan
    overrides name one (edits.by_label), "35@39", the 35 that a track joins to switch 39, or "35@East Lead", the 35 that a
    track of that name leaves, the name as in the plan or as drawn: the halves of a crossover share one number."""
    nodes = g["nodes"]
    hits = switches_named(nodes, label)
    if hits or "@" not in label:
        return hits
    number, other = label.split("@", 1)
    ends = lambda n: [e for e in g["edges"] if n in (e["u"], e["v"])]
    near = {n for n, d in nodes.items() if d["kind"] != "end" and other in refs(nodes, n)}
    mine = switches_named(nodes, number)
    by_track = [n for n in mine if any(other.upper() in track_names(e) for e in ends(n))]
    by_other = [n for n in mine if any(near & ({e["u"], e["v"]} - {n}) for e in ends(n))]
    if by_track and by_other and set(by_track) != set(by_other):
        raise AlignError(f"align_column: {label} reads two ways: {other} is a track name and a switch joined to {number}, and "
                         "they answer different switches; name the switch another way")
    return by_track or by_other


def track_names(e):
    """What a label may call the track `e` of a graph, in capitals: each of its names, whole, by the parts of a joined
    "A / B" one, and as it is drawn (core.tidy)."""
    names = [*e["names"], *tidy(e["names"])]
    return {part.upper() for name in names for part in (name, *name.split(" / "))}


def form(g, label, n):
    """How a label can name switch `n` alone, of those that `label` names: by a switch or a named track it is joined to."""
    number, tracks = label if switches_named(g["nodes"], label) else label.split("@", 1)[0], []
    for e in g["edges"]:
        if n in (e["u"], e["v"]):
            other = g["nodes"][e["v"] if e["u"] == n else e["u"]]
            tracks += [(0, str(other["label"]))] if other["kind"] != "end" and other.get("label") else []
            tracks += [(1, name) for name in tidy(e["names"])]
    for _, other in sorted(tracks):
        try:
            if find(g, f"{number}@{other}") == [n]:
                return f"{number}@{other}"
        except AlignError:
            pass
    return None


def named(g, label, opts):
    """The switches of `g`, a graph or a band cut or laid out from an input's, that `label` names. check has looked the
    label up on the whole prepared graph: a band may have lost what an "@" one goes by, a track's second name or a switch
    on another level."""
    if AT in opts:
        return [n for n in opts[AT].get(label, ()) if n in g["nodes"]]
    return switches_named(g["nodes"], label)


def on_band(g, opts):
    """The `align_column` keys that name a switch of `g` (a graph or a band), in label order."""
    return [label for label in sorted(read(opts)) if named(g, label, opts)]


def check(prepared, optlist, names):
    """Before any layout: stop on a misshapen value, a key that no input giving it has a switch for (one given for the
    whole sheet reaches every input), a value no input has, two keys for one switch, and a switch that `column_offset`
    names too. `prepared` is each input's graph and `names` its name. What each label names is left in the options (AT)."""
    labels = {label for opts in optlist for key, (to, _) in read(opts).items() for label in (key, to)}
    for g, opts in zip(prepared, optlist) if labels else ():
        found = {label: find(g, label) for label in labels}
        opts[AT] = {label: {n: form(g, label, n) if len(hits) > 1 else None for n in hits} for label, hits in found.items()}
    given, found = {}, set()
    for g, opts, name in zip(prepared, optlist, names):
        seen = {}
        slid = {n: k for k in along.read(opts) for n in switches_named(g["nodes"], k)}
        for label, (to, _) in read(opts).items():
            given.setdefault(label, name)
            for n in named(g, label, opts):
                found.add(label)
                if seen.setdefault(n, label) != label:
                    raise AlignError(f"{name}: align_column names switch {label} and switch {seen[n]}, which are the same "
                                     "switch: keep one")
                if n in slid:
                    raise AlignError(f"{name}: align_column and column_offset both say where switch {label} goes along "
                                     "its run: keep one")
            if not any(named(other, to, o) for other, o in zip(prepared, optlist)):
                raise AlignError(f"{name}: align_column for switch {label} names switch {to}, which no input of the sheet "
                                 "has (a switch number, as drawn; a double crossover cannot be named)")
    for label, name in given.items():
        if label not in found:
            raise AlignError(f"{name}: align_column names switch {label}, which this input does not have (a switch number, "
                             "as drawn; a double crossover cannot be named)")


def one_of(band, title, label, what, opts):
    """The one switch of a band that `label` names."""
    hits = named(band, label, opts)
    if len(hits) > 1:
        forms = [f for f in (opts.get(AT, {}).get(label, {}).get(n) for n in hits) if f]
        raise AlignError(f"{what}: {len(hits)} switches of {title} have the number {label} (the halves of a crossover "
                         "share one); say which by a switch or a named track it is joined to, as "
                         + (" or ".join(forms) or "20@30 or 20@East Lead"))
    return hits[0]


def resolve(bands, log, undrawn=()):
    """{(band index, switch): (label, (band index, switch) to line it up with, its label)} for `bands`, [(title, band,
    options)] of the whole sheet. A pair whose second switch is on a piece that was not drawn (`undrawn`: their titles)
    is left out, and `log`, a function of (band index, text), told."""
    out, titles = {}, [t for t, *_ in bands]
    called = lambda title, on: on is None or on in (title, (title.split() or [""])[0])
    for i, (title, band, opts) in enumerate(bands):
        for label, (to, on) in sorted(read(opts).items()):
            if not named(band, label, opts):
                continue
            who = f"align_column for switch {label}"
            n = one_of(band, title, label, who, opts)
            there = [j for j in range(len(bands)) if called(titles[j], on)]
            lost = on is not None and any(called(t, on) for t in undrawn)
            if not there and not lost:
                raise AlignError(f"{who}: there is no band {on} to find switch {to} on (bands: {', '.join(titles)})")
            hits = [j for j in there if named(bands[j][1], to, bands[j][2])]
            others = [j for j in hits if j != i]
            if not others and hits:
                if any(named(b, label, o) for j, (_, b, o) in enumerate(bands) if j != i and label in read(o)):
                    continue            # the key is for the switch of that number on another band
                raise AlignError(f"{who}: switch {to} is on the same band, {title}; name a switch of another band (within "
                                 "a band, column_offset moves a switch along)")
            if not others:
                if on is not None and not lost and any(named(b, to, o) for _, b, o in bands):
                    raise AlignError(f"{who}: {on} has no switch {to}")
                log(i, f"align_column: switch {label} is not lined up with switch {to}, which is on a piece that was not drawn")
                continue
            if len({titles[j] for j in others}) < len(others):
                raise AlignError(f"{who}: {len(others)} bands have a switch {to}, and more than one of them is titled "
                                 f"{next(t for t in titles if sum(titles[j] == t for j in others) > 1)}, so \"band\" cannot say "
                                 "which; give each input a title of its own (level_title)")
            if len(others) > 1:
                raise AlignError(f"{who}: {' and '.join(titles[j] for j in others)} each have a switch {to}; say which, as "
                                 f"{{\"{label}\": {{\"switch\": \"{to}\", \"band\": \"{titles[others[0]]}\"}}}}")
            j = others[0]
            out[i, n] = (label, (j, one_of(bands[j][1], titles[j], to, who, bands[j][2])), to)
    for start in sorted(out):
        ring, at = [start], out[start][1]
        while at in out and at not in ring:
            ring.append(at)
            at = out[at][1]
        if at == start:
            raise AlignError(f"align_column for switch {' and switch '.join(out[k][0] for k in ring)}: each is lined up with "
                             "the other, so neither stays; leave one of them out")
    return out


class Slide:
    """One band with `align_column` switches: where they stand, and what sliding them takes."""

    def __init__(self, i, title, band, opts, pairs):
        self.i, self.title, self.opts = i, title, opts
        self.pairs = {n: pair for (k, n), pair in sorted(pairs.items(), key=lambda t: (t[0][0], t[1][0])) if k == i}
        self.stash = s = band["sliding"]
        self.before = b = s["before"]
        self.x, self.base = band["x"], along.apply(
            b["R"], b["nodes"], b["strands"], b["x"], b["need"], s["enclosed"],
            [w for w in s["wanted"] if w[2] not in along.ENDS], opts, [])       # what the numbers of `column_offset` give
        self.by = dict.fromkeys(self.pairs, 0)
        self.hold = dict(labels=[p[0] for p in self.pairs.values()], cell=opts["cell"], grow=(0, 0), free=frozenset())
        self.placed = False             # the switches have not been put anywhere yet
        self.short, self.idle, self.first, self.lean = None, 0, None, 0
        parts = {}
        for n, label in [(n, p[0]) for n, p in self.pairs.items()] + [(n, label) for n, label, *_ in s["wanted"]]:
            try:
                parts[n] = along.moving(b["R"], b["nodes"], b["strands"], n, label)[0]
            except along.ColumnOffsetError as e:
                raise self.error(e, [n]) from None
        # the other switches it hangs off, which move it too
        self.over = {n: [m for m in self.pairs if m != n and n in parts[m]] for n in self.pairs}
        self.ends = dict.fromkeys(self.pairs, 0)            # what the switches sent to an end move each by

    def error(self, e, nodes):
        """AlignError for along's `e`, naming the switches of `nodes` it is about. `column_offset` is mentioned for a
        switch it slides only."""
        said = str(e)
        about, _, rest = said.partition(": ")
        if about.startswith("column_offset for "):
            about = about[len("column_offset for "):].split(" and ")
            nodes = [n for n in nodes if f"switch {self.pairs[n][0]}" in about] or nodes
            slid = [f"switch {label}" for _, label, *_ in self.stash["wanted"] if f"switch {label}" in about]
            e = f"with column_offset for {' and '.join(slid)}, {rest}" if slid else rest
        text = " and ".join(f"switch {self.pairs[n][0]} (to line up with switch {self.pairs[n][2]})" for n in nodes
                            if n in self.pairs)
        return AlignError(f"align_column for {text or ' and '.join(f'switch {p[0]}' for p in self.pairs.values())}: {e}")

    def go(self, x, by, cell):
        """The columns with the switches of this band `by` ({switch: columns}) further along than they stand in the columns
        `x`, a column being drawn `cell` wide. along.NoRoom when they do not fit (widen says what to do then)."""
        self.hold = dict(self.hold, cell=cell)
        for _ in self.pairs:            # a switch may hang off another of them, and that one off a third
            for n in self.pairs:
                self.by[n] = (x[n] + by[n] - self.base[n] - self.ends[n]
                              - sum(self.by[m] for m in self.over[n]))
        out = self.slid(lambda wanted: along.apply(self.before["R"], self.before["nodes"], self.before["strands"],
                                                   self.before["x"], self.before["need"], self.stash["enclosed"], wanted,
                                                   self.opts, [], self.hold))
        for n in self.pairs:
            self.ends[n] = out[n] - self.base[n] - self.by[n] - sum(self.by[m] for m in self.over[n])
        self.placed = True
        return out

    def slid(self, how):
        try:
            return how(self.stash["wanted"] + [(n, p[0], self.by[n], False) for n, p in self.pairs.items()])
        except along.NoRoom:
            raise
        except along.ColumnOffsetError as e:
            raise self.error(e, list(self.pairs)) from None

    def widen(self, e, want, stretched):
        """After along.NoRoom `e`: let the band's edge go as much further as is short, or what stands at an edge leave it,
        and give the columns the band then has, an outline to measure it by. None when that brings the switches no nearer.
        `want`: where the first switch should stand, not rounded to a column. `stretched`: the columns get narrower as
        the band gets wider, so that can also part two switches."""
        (left, right), at = self.hold["grow"], e.fixed
        low, high = at[along.LEFT], at[along.RIGHT]
        if at.get(e.right) == high:
            way, right = 1, right + e.short
        elif at.get(e.left) == low:
            way, left = -1, left + e.short
        elif e.right in at or e.left in at:         # it has to come away from the edge it stands at
            self.hold = dict(self.hold, free=self.hold["free"] | {e.right if e.right in at else e.left})
            return self.outline()
        elif stretched:
            if left + right >= APART:
                raise self.error(e, list(self.pairs)) from None
            self.hold = dict(self.hold, grow=(left, right + 1))
            return self.outline()
        else:
            raise self.error(e, list(self.pairs)) from None
        self.first = self.first or (way, e.short)
        short = way * (want - self.x[next(iter(self.pairs))]) - (right if way > 0 else left)     # not rounded
        if self.short is None or short < self.short - 1e-6:
            self.short, self.idle = short, 0
        else:
            self.idle += 1
        if self.idle >= IDLE or left + right > WIDEST:
            return None
        self.hold = dict(self.hold, grow=(left, right))
        return self.outline()

    def again(self, lean):
        """Start over, the switches to stand `lean` columns short of their place, which a shift of the band makes up."""
        self.hold = dict(self.hold, grow=(0, 0), free=frozenset())
        self.short, self.idle, self.lean = None, 0, lean
        return self.x

    def outline(self):
        low, high, (left, right) = min(self.x.values()), max(self.x.values()), self.hold["grow"]
        return {n: c - left if c == low else c + right if c == high else c for n, c in self.x.items()}

    def finish(self, band, nudge):
        """(the band as it is drawn, its warnings)."""
        from . import layout            # layout imports this module
        s, notes = self.stash, []
        out = self.slid(lambda wanted: layout.slide_along(
            s["before"], s["g"], self.opts, notes, wanted, s["order"], s["enclosed"], s["crowd"], self.hold))
        band = {k: v for k, v in band.items() if k not in ("sliding", "crowded")}
        band.update({k: out[k] for k in ("x", "crowded") if k in out})
        if nudge:
            band["nudge"] = nudge
        return band, [w for w in s["warnings"] if w not in s["notes"]] + notes


def order_of(slides, pairs):
    """The bands to slide, each after those it is lined up with where that can be."""
    left, out = dict(slides), []
    while left:
        i = next((i for i in left if not any(k == i and j in left for (k, _), (_, (j, _), _) in pairs.items())), next(iter(left)))
        out.append(left.pop(i))
    return out


def whole(columns):
    """The nearest whole number of columns; of two as near, the smaller move, so that bands lined up both ways settle."""
    return int(math.copysign(max(0, math.ceil(abs(columns) - 0.5 - 1e-6)), columns))


def settle(bands, slides, pairs, page):
    """Find how far each switch of the bands `slides` goes (left in Slide.by) and how far each band is shifted on the
    page (returned, {band index: (drawing units, how wide a column is drawn)}) for the switches to stand where they
    should. The bands are gone over in turn, again and again, since a slide can widen a band, which moves the others.
    AlignError when a switch stays more than half a column off."""
    from . import draw
    now = {i: (b["x"], 0) for i, (_, b, _) in enumerate(bands)}

    def places():
        return draw.page_places([(t, dict(b, x=now[i][0], nudge=now[i][1]), o) for i, (t, b, o) in enumerate(bands)], page)

    def off(at, i, n):
        """How far switch `n` of band `i` is right of the switch it is lined up with, in drawing units."""
        j, m = pairs[i, n][1]
        return at[i][0] + at[i][1] * now[i][0][n] - at[j][0] - at[j][1] * now[j][0][m]

    def worst():
        at = places()
        return max(abs(off(at, i, n) / at[i][1]) for i, n in pairs)

    def far(i, n, columns, by):
        """The error for a switch that stays `columns` off; a `by` further shift of the band on the page would mend it."""
        label, (j, _), to = pairs[i, n]
        key = draw.band_key(bands[i][0])
        return AlignError(f"align_column for switch {label}: it cannot be brought in line with switch {to} of {bands[j][0]}: "
                          f"however far it slides it stays {columns:.2g} column{'s' * (columns != 1)} off, since switch {to}, "
                          f"or the place of {bands[i][0]} on the page, moves as much (another align_column key, band_align or "
                          "equal_width can do that); line up the other switch instead, or try band_shift "
                          f"{{\"{key}\": {page.get('band_shift', {}).get(key, 0) + by:.0f}}}")

    def put(s):
        """Put the switches of one band where they should stand, the other bands being as they are; whether that moved
        anything."""
        while True:
            at, (x, nudge) = places(), now[s.i]
            cell, by, shift = at[s.i][1], {}, None
            for n in s.pairs:
                gap = off(at, s.i, n) - nudge           # were the band not shifted
                if shift is None:
                    first = gap                         # the first switch says how far the band is shifted
                    shift = (whole(gap / cell) + s.lean) * cell - gap
                    shift = 0 if abs(shift) < 1e-6 else shift
                by[n] = -whole((gap + shift) / cell)
            if abs(shift) > abs(cell) + 1e-6:
                raise far(s.i, next(iter(s.pairs)), 1, s.lean * cell)
            if s.placed and not any(by.values()):
                now[s.i] = (x, shift)
                return abs(shift - nudge) > 1e-6
            try:
                now[s.i] = (s.go(x, by, abs(cell)), shift)
                return True
            except along.NoRoom as e:
                x = s.widen(e, x[next(iter(s.pairs))] - first / cell, page.get("equal_width"))
                if x is None:
                    way, short = s.first
                    if s.lean or short > 1:
                        raise far(s.i, next(iter(s.pairs)), short, way * short * cell) from None
                    x = s.again(way)
                now[s.i], s.placed = (x, nudge), False

    best, idle = None, 0
    while idle < IDLE:
        moved = any([put(s) for s in slides])
        score, idle = worst(), idle + 1
        if best is None or score < best[0] - 1e-6:
            best, idle = (score, dict(now), [(dict(s.by), s.hold) for s in slides]), 0
        if not moved:
            break
    score, now, states = best
    for s, state in zip(slides, states):
        s.by, s.hold = state
    at = places()
    if score > 0.5 + 1e-6:
        i, n = max(sorted(pairs), key=lambda k: abs(off(at, *k) / at[k[0]][1]))
        raise far(i, n, abs(off(at, i, n) / at[i][1]), -off(at, i, n))
    return {s.i: (now[s.i][1], abs(at[s.i][1])) for s in slides}


def apply(per, optlist, logs):
    """(bands, logs) with the `align_column` switches lined up. `per` is every input's bands, [[(title, band, options)]],
    as sheet.build_input leaves them, and `logs` the lists of log lines that name them (one for each input, or one for
    all); neither is changed. The last options are the page's. AlignError when a value cannot be had."""
    bands = [b for bands_ in per for b in bands_]
    logs, notes = [list(lines) for lines in logs], []
    if not any(on_band(b, o) for _, b, o in bands):
        return per, logs
    of = [k for k, bands_ in enumerate(per) for _ in bands_]
    log_of = lambda i: logs[min(of[i], len(logs) - 1)]
    undrawn = [line.split(": not drawn, ")[0] for lines in logs for line in lines if ": not drawn, " in line]
    pairs = resolve(bands, lambda i, text: notes.append((i, text)), undrawn)
    slides = order_of({i: Slide(i, *bands[i], pairs) for i in sorted({i for i, _ in pairs})}, pairs)
    nudges = settle(bands, slides, pairs, optlist[-1]) if slides else {}
    out = [(t, {k: v for k, v in b.items() if k != "sliding"}, o) for t, b, o in bands]
    for s in slides:
        title, band, opts = bands[s.i]
        nudge, cell = nudges[s.i]
        new, warnings = s.finish(band, nudge)
        new["aligned"] = [(n, label, bands[j][0], m, to) for n, (label, (j, m), to) in s.pairs.items()]
        lines = log_of(s.i)
        lines[lines.index(layout_line(title, band))] = layout_line(title, new, warnings)
        for n, (label, (j, _), to) in s.pairs.items():
            by = new["x"][n] - band["x"][n]
            notes.append((s.i, f"align_column: switch {label} is drawn " + (
                f"{abs(by):g} column{'s' * (abs(by) != 1)} further {'right' if by > 0 else 'left'} along {title}" if by else
                f"where it was along {title}") + f", to line up with switch {to} of {bands[j][0]}"))
        if nudge:
            notes.append((s.i, f"align_column: {title} is drawn "
                               f"{f'{abs(nudge) / cell:.2g} of a' if abs(nudge) < 0.995 * cell else 'a'} column further "
                               f"{'right' if nudge > 0 else 'left'} on the page for it"))
        out[s.i] = (title, new, opts)
    for i, text in notes:
        log_of(i).append(text)
    rest = iter(out)
    return [[next(rest) for _ in bands_] for bands_ in per], logs


def layout_line(title, band, warnings=None):
    """The log line of a band; as it was laid out, when no other `warnings` are given."""
    from . import layout
    return layout.summary(title, band, band["sliding"]["warnings"] if warnings is None else warnings)


def on_page(bands, placed):
    """Lines for the log, one for each pair that the finished page does not show in line; each is left on its band as
    "unaligned" too, for the fault report. `placed`: draw.page_svg's note of where it put each row of the page."""
    rows, out = {}, []
    for i, start, seg, cell, turned in placed:
        x = bands[i][1]["x"].values()
        rows.setdefault(i, []).append((start, seg, cell, turned, min(x), max(x)))

    def at(i, n):
        """(where switch `n` of band `i` is drawn, a column there, whether the band is folded)."""
        for start, seg, cell, turned, x0, x1 in rows[i]:
            c = bands[i][1]["x"][n]
            along_ = (x1 - c if turned else c - x0) * cell
            if seg is None:
                return start + along_, cell, False
            s, e = seg
            if (s is None or s <= along_) and (e is None or along_ < e):
                return start + along_ - (s or 0.0), cell, True

    for i, (title, band, _) in enumerate(bands):
        if "aligned" not in band:
            continue
        band["unaligned"] = []
        for n, label, other, m, to in band["aligned"]:
            (a, cell, folded), (b, _, folded2) = at(i, n), at(next(
                j for j, (t, b, _) in enumerate(bands) if t == other and j != i and m in b["nodes"]), m)
            if abs(a - b) > NEAR:
                band["unaligned"].append(
                    f"not in line: switch {label} is drawn {abs(a - b) / cell:.2g} columns {'right' if a > b else 'left'} of "
                    f"switch {to} ({other})" + (", as a folded band's rows each start at the left" if folded or folded2 else ""))
        out += [f"align_column: {title}: {line}" for line in band["unaligned"]]
    return out
