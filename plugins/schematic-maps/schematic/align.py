"""The `align_column` preference (layer 3): a switch drawn in the same column of the page as a switch of another band.

    "align_column": {"20": "5"}                                 # switch 20 straight above or below switch 5
    "align_column": {"20": {"switch": "5", "band": "Upper"}}    # the 5 of that band, where several bands have one

The switch named by the key moves, the one in the value does not. It slides along its run as `column_offset` slides one
by a number (along.py), as many columns as put it nearest the other's place on the page: what hangs off it goes along,
what is in its way is pushed only as far as it must go, no row changes and the order along each row stays. Bands start
at different places on the page (each is centred, say), so what is left, half a column as a rule and never more than
one, is made up by drawing the whole band that much further left or right (its "nudge"). The place on the page counts `band_align`, `band_shift`,
`band_cell`, `equal_width` and `rotate_bands`, and the bands' widths as the slides leave them.

It is applied once every band is laid out, so on the drawing that `mirror`, `switch_side` and `row_offset` left, and
before mileposts, numbers, names, station bars and the fault report. `column_offset` is worked out again together with
it: a switch it names still ends up exactly so far along, or both stop.

A band can be shifted once only. Where a second switch of the band cannot then be exactly in line, which happens only
between bands whose columns are not as wide as each other, or in line with two other bands, it goes to the nearest
column. Page folding cuts a band into rows that each start at the left, so a pair on a folded band is not in line as a
rule. What the finished page shows is measured (on_page), and each pair that is not in line is reported as a fault, not
refused.
"""
from . import along
from .core import SchematicError
from .offsets import switches_named

IDLE = 8                # how many times the bands are gone over with no switch nearer its place before that is given up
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


def on_band(nodes, opts):
    """The `align_column` keys that name a switch of `nodes`, in label order."""
    return [label for label in sorted(read(opts)) if switches_named(nodes, label)]


def check(prepared, optlist, names):
    """Before any layout: stop on a misshapen value, a key that no input giving it has a switch for (one given for the
    whole sheet reaches every input), a value no input has, two keys for one switch, and a switch that `column_offset`
    names too. `prepared` is each input's graph and `names` its name."""
    given, found = {}, set()
    for g, opts, name in zip(prepared, optlist, names):
        seen = {}
        slid = {n: k for k in along.read(opts) for n in switches_named(g["nodes"], k)}
        for label, (to, _) in read(opts).items():
            given.setdefault(label, name)
            for n in switches_named(g["nodes"], label):
                found.add(label)
                if seen.setdefault(n, label) != label:
                    raise AlignError(f"{name}: align_column names switch {label} and switch {seen[n]}, which are the same "
                                     "switch: keep one")
                if n in slid:
                    raise AlignError(f"{name}: align_column and column_offset both say where switch {label} goes along "
                                     "its run: keep one")
            if not any(switches_named(other["nodes"], to) for other in prepared):
                raise AlignError(f"{name}: align_column for switch {label} names switch {to}, which no input of the sheet "
                                 "has (a switch number, as drawn; a double crossover cannot be named)")
    for label, name in given.items():
        if label not in found:
            raise AlignError(f"{name}: align_column names switch {label}, which this input does not have (a switch number, "
                             "as drawn; a double crossover cannot be named)")


def one_of(band, title, label, what):
    """The one switch of a band that `label` names."""
    hits = switches_named(band["nodes"], label)
    if len(hits) > 1:
        raise AlignError(f"{what}: {len(hits)} switches of {title} have the number {label} (the halves of a crossover "
                         "share one); it cannot say which (a plan part number can)")
    return hits[0]


def resolve(bands, log):
    """{(band index, switch): (label, (band index, switch) to line it up with, its label)} for `bands`, [(title, band,
    options)] of the whole sheet. A pair whose second switch is on a piece that was not drawn is left out, and `log`, a
    function of (band index, text), told."""
    out, titles = {}, [t for t, *_ in bands]
    for i, (title, band, opts) in enumerate(bands):
        for label, (to, on) in sorted(read(opts).items()):
            if not switches_named(band["nodes"], label):
                continue
            who = f"align_column for switch {label}"
            n = one_of(band, title, label, who)
            there = [j for j in range(len(bands)) if on is None or on in (titles[j], (titles[j].split() or [""])[0])]
            if not there:
                raise AlignError(f"{who}: there is no band {on} to find switch {to} on (bands: {', '.join(titles)})")
            hits = [j for j in there if switches_named(bands[j][1]["nodes"], to)]
            others = [j for j in hits if j != i]
            if not others and hits:
                if any(switches_named(b["nodes"], label) for j, (_, b, o) in enumerate(bands) if j != i and label in read(o)):
                    continue            # the key is for the switch of that number on another band
                raise AlignError(f"{who}: switch {to} is on the same band, {title}; name a switch of another band (within "
                                 "a band, column_offset moves a switch along)")
            if not others:
                if on is not None and any(switches_named(b["nodes"], to) for _, b, _ in bands):
                    raise AlignError(f"{who}: {on} has no switch {to}")
                log(i, f"align_column: switch {label} is not lined up with switch {to}, which is on a piece that was not drawn")
                continue
            if len(others) > 1:
                raise AlignError(f"{who}: {' and '.join(titles[j] for j in others)} each have a switch {to}; say which, as "
                                 f"{{\"{label}\": {{\"switch\": \"{to}\", \"band\": \"{titles[others[0]]}\"}}}}")
            j = others[0]
            out[i, n] = (label, (j, one_of(bands[j][1], titles[j], to, who)), to)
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
        self.by = dict.fromkeys(self.pairs, 0)
        # what else moves each switch: the numbers of the parts it belongs to
        parts = {}
        for n, label in [(n, p[0]) for n, p in self.pairs.items()] + [(n, label) for n, label, *_ in s["wanted"]]:
            try:
                parts[n] = along.moving(b["R"], b["nodes"], b["strands"], n, label)[0]
            except along.ColumnOffsetError as e:
                raise self.error(e, [n]) from None
        self.fixed = {n: sum(by for m, _, by, _ in s["wanted"] if by not in along.ENDS and n in parts[m]) for n in self.pairs}
        self.over = {n: [m for m in self.pairs if m != n and n in parts[m]] for n in self.pairs}
        self.ends = dict.fromkeys(self.pairs, 0)            # what the switches sent to an end move each by

    def error(self, e, nodes):
        text = " and ".join(f"switch {self.pairs[n][0]} (to line up with switch {self.pairs[n][2]})" for n in nodes
                            if n in self.pairs)
        return AlignError(f"align_column for {text or ' and '.join(f'switch {p[0]}' for p in self.pairs.values())}: {e}")

    def go(self, x, by):
        """Take the switches of this band `by` ({switch: columns}) further along than they stand in the columns `x`."""
        for _ in self.pairs:            # a switch may hang off another of them, and that one off a third
            for n in self.pairs:
                self.by[n] = (x[n] + by[n] - self.before["x"][n] - self.fixed[n] - self.ends[n]
                              - sum(self.by[m] for m in self.over[n]))
        out = self.slid(lambda *a: along.apply(self.before["R"], self.before["nodes"], self.before["strands"],
                                               self.before["x"], self.before["need"], self.stash["enclosed"], a[0],
                                               self.opts, [], a[1]))
        for n in self.pairs:
            self.ends[n] = out[n] - self.before["x"][n] - self.fixed[n] - self.by[n] - sum(self.by[m] for m in self.over[n])
        return out

    def slid(self, how):
        labels = [p[0] for p in self.pairs.values()]
        wanted = self.stash["wanted"] + [(n, p[0], self.by[n], False) for n, p in self.pairs.items()]
        try:
            return how(wanted, labels)
        except along.ColumnOffsetError as e:
            raise self.error(e, list(self.pairs)) from None

    def finish(self, band, nudge):
        """(the band as it is drawn, its warnings)."""
        from . import layout            # layout imports this module
        s, notes = self.stash, []
        out = self.slid(lambda wanted, labels: layout.slide_along(
            s["before"], s["g"], self.opts, notes, wanted, s["order"], s["enclosed"], s["crowd"], labels))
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


def settle(bands, slides, pairs, page):
    """Find how far each switch of the bands `slides` goes (left in Slide.by) and how far each band is shifted on the
    page (returned, {band index: drawing units}) for the switches to stand where they should. The bands are gone over in
    turn, again and again, since a slide can widen a band, which moves the others. AlignError when a switch stays more
    than half a column off."""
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

    best, idle = None, 0
    while idle < IDLE:
        moved = False
        for s in slides:
            at, (x, nudge) = places(), now[s.i]
            cell, by, shift = at[s.i][1], {}, None
            for n in s.pairs:
                gap = off(at, s.i, n) - nudge           # were the band not shifted
                if shift is None:                       # the first switch says how far the band is shifted
                    shift = round(gap / cell) * cell - gap
                    shift = 0 if abs(shift) < 1e-6 else shift
                by[n] = -round((gap + shift) / cell)
            if any(by.values()) or abs(shift - nudge) > 1e-6:
                now[s.i], moved = (s.go(x, by) if any(by.values()) else x, shift), True
        score, idle = worst(), idle + 1
        if best is None or score < best[0] - 1e-6:
            best, idle = (score, dict(now), [dict(s.by) for s in slides]), 0
        if not moved:
            break
    now = best[1]
    for s, by in zip(slides, best[2]):
        s.by = by
        if best[0] <= 1 + 1e-6:         # the last column, where a slide takes the whole band along: shift the band by it
            shift = now[s.i][1] - off(places(), s.i, next(iter(s.pairs)))
            now[s.i] = (now[s.i][0], 0 if abs(shift) < 1e-6 else shift)
    if worst() > 0.5 + 1e-6:
        at = places()
        i, n = max(sorted(pairs), key=lambda k: abs(off(at, *k) / at[k[0]][1]))
        label, (j, _), to = pairs[i, n]
        key = draw.band_key(bands[i][0])
        raise AlignError(f"align_column for switch {label}: it cannot be brought in line with switch {to} of {bands[j][0]}: "
                         f"however far it slides it stays {abs(off(at, i, n) / at[i][1]):.2g} columns off, since switch {to}, "
                         f"or the place of {bands[i][0]} on the page, moves as much (another align_column key, band_align or "
                         "equal_width can do that); line up the other switch instead, or try band_shift "
                         f"{{\"{key}\": {page.get('band_shift', {}).get(key, 0) - off(at, i, n):.0f}}}")
    return {s.i: now[s.i][1] for s in slides}


def apply(per, optlist, logs):
    """(bands, logs) with the `align_column` switches lined up. `per` is every input's bands, [[(title, band, options)]],
    as sheet.build_input leaves them, and `logs` the lists of log lines that name them (one for each input, or one for
    all); neither is changed. The last options are the page's. AlignError when a value cannot be had."""
    bands = [b for bands_ in per for b in bands_]
    logs, notes = [list(lines) for lines in logs], []
    if not any(on_band(b["nodes"], o) for _, b, o in bands):
        return per, logs
    of = [k for k, bands_ in enumerate(per) for _ in bands_]
    log_of = lambda i: logs[min(of[i], len(logs) - 1)]
    pairs = resolve(bands, lambda i, text: notes.append((i, text)))
    slides = order_of({i: Slide(i, *bands[i], pairs) for i in sorted({i for i, _ in pairs})}, pairs)
    nudges = settle(bands, slides, pairs, optlist[-1]) if slides else {}
    out = [(t, {k: v for k, v in b.items() if k != "sliding"}, o) for t, b, o in bands]
    for s in slides:
        title, band, opts = bands[s.i]
        new, warnings = s.finish(band, nudges[s.i])
        new["aligned"] = [(n, label, bands[j][0], m, to) for n, (label, (j, m), to) in s.pairs.items()]
        lines = log_of(s.i)
        lines[lines.index(layout_line(title, band))] = layout_line(title, new, warnings)
        cell = opts.get("band_cell", {}).get((title.split() or [""])[0], opts["cell"])
        for n, (label, (j, _), to) in s.pairs.items():
            by = new["x"][n] - band["x"][n]
            notes.append((s.i, f"align_column: switch {label} is drawn " + (
                f"{abs(by):g} column{'s' * (abs(by) != 1)} further {'right' if by > 0 else 'left'} along {title}" if by else
                f"where it was along {title}") + f", to line up with switch {to} of {bands[j][0]}"))
        if nudges[s.i]:
            notes.append((s.i, f"align_column: {title} is drawn {abs(nudges[s.i]) / cell:.2g} of a column further "
                               f"{'right' if nudges[s.i] > 0 else 'left'} on the page for it"))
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
