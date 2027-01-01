"""Every mast of a solved sheet: one process for every level.

plan() places the masts of the levels drawn, from the sheet and its tracks (mast_rule.Drawn), the owner's facts
(mast_rule.Rules), the block layer (block_layer.layer) and the railroad's names (Naming):

1. Home masts (mast_rule.home_masts).
2. Intermediates, in pairs, as absolute permissive block has them: at each block boundary inside a running track with an
   end in an interlocking, where both blocks hold a train. Running track is as mast_rule has it, and here also a track
   that comes back to the interlocking it left. Each is named from its
   milepost in tenths, odd westbound and even eastbound, after its level's line code. West is toward the lower milepost;
   on a balloon loop, which starts and ends at one switch, the eastbound mast faces half 1. A number another
   intermediate holds moves on to the next free one (assign_numbers).
3. Virtual masts, hidden ones that only end a route: every route of each home mast is walked to the first visible mast
   (mast_routes.route_ends), and one that reaches a buffer stop first gets a mast there, facing it. Nothing else does.

It prints each home mast on the main with no signal governing the approach to it (no_approach_signal).
"""
from __future__ import annotations

import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Literal, NamedTuple, NotRequired, TypedDict

from .block_layer import LOOP_HALF, BandBlocks, Layer
from .core import JUNCTION, TAU, SchematicError, crossover_halves, number_order, switch_number
from .mast_routes import approach_unsignalled, route_ends
from .mast_rule import Drawn, HomeMast, Rules, home_masts, mast_legs, rail_of, running_names
from .mileposts import MILE_IN, edge_of
from .plan_tracks import Band, Bands, Joined, Leg, Track, by_leg, end_leg, end_order, runs

CM_PER_IN = 2.54
LOOP_FIRST = next(leg for leg, half in LOOP_HALF.items() if half == 1)

Direction = Literal["west", "east"]


class Line(NamedTuple):
    """How a level's intermediates are numbered: the line `code` before the number, and the `last` number it may have
    (None: any)."""
    code: str = ""
    last: int | None = None


class Naming(NamedTuple):
    """The railroad's names for the masts that are not home masts: `lines` {level: Line}; `scale_ratio`, what the
    mileposts are counted in (mileposts' option); `virtual`, the name of a virtual mast from the block it faces, with a
    ValueError for a block it cannot name one from."""
    lines: Mapping[int, Line]
    scale_ratio: float
    virtual: Callable[[str], str]


class BlockRun(NamedTuple):
    """One run of a band (run_blocks): its start and end, and its blocks in order from the start."""
    start: Leg
    blocks: list[str]
    end: Leg


BandRuns = Mapping[int, Sequence[BlockRun]]     # {band: its runs}


class Intermediate(TypedDict):
    """An intermediate mast: the blocks it protects and faces, its milepost, the run's start and end, `to` (the end it
    heads for), toward and other (their switch numbers), dist (cm from `to` to the boundary), total (the run's cm) and
    cp (the interlocking of `toward`, else of `other`). `id` is the caller's to fill."""
    name: str
    level: int
    band: int
    dir: Direction
    protects: str
    facing: str
    milepost: float
    start: Leg
    end: Leg
    to: Leg
    toward: str
    other: str
    dist: float
    total: float
    cp: str
    id: NotRequired[str]


class Pending(NamedTuple):
    """An intermediate waiting for its name: its line, its number by milepost (signal_number), the milepost and the
    mast's other fields."""
    line: Line
    number: int
    mp: float
    mast: dict[str, Any]


class VirtualMast(TypedDict):
    """A virtual mast: node and leg are the switch leg the track to the buffer stop `bumper` leaves, switch its number,
    facing the block next to the buffer stop, seq the blocks from the switch to it, total their cm, and needed_by the
    home masts whose routes end there. `id` is the caller's to fill."""
    name: str
    level: int
    band: int
    node: str
    leg: str
    switch: str
    bumper: str
    dir: Direction
    facing: str
    seq: list[str]
    total: float
    needed_by: list[str]
    id: NotRequired[str]


class MastPlan(TypedDict):
    """plan's masts by kind."""
    home: list[HomeMast]
    intermediates: list[Intermediate]
    virtual: list[VirtualMast]


def plan(drawn: Drawn, rules: Rules, layer: Layer, naming: Naming, *, home: list[HomeMast] | None = None) -> MastPlan:
    """Every mast of `drawn.levels` (see the module text). `layer` gives the blocks (`bands`) of every band of those
    levels and their lengths (`cm`). `home`: home_masts' masts, where the caller has them already, since the block layer
    reads where they stand. It stops on a band with no blocks and on a name given twice."""
    bands = drawn.bands
    wanted = [bi for bi, (title, _b, _o) in enumerate(bands) if title in drawn.levels]
    if missing := [bands[bi][0] for bi in wanted if bi not in layer.bands]:
        raise SchematicError(f"no block layer for band(s) {missing}")
    band_runs = {bi: run_blocks(bands[bi][1], layer.bands[bi]) for bi in wanted}
    if home is None:
        home = home_masts(drawn, rules)
    got = MastPlan(home=home, intermediates=intermediates(drawn, rules, layer, naming, band_runs),
                   virtual=virtual_masts(drawn, home, band_runs, layer.cm, naming))
    names = [m["name"] for m in (*got["home"], *got["intermediates"], *got["virtual"])]
    if twice := sorted({n for n in names if names.count(n) > 1}, key=number_order):
        raise SchematicError(f"mast names given twice: {', '.join(twice)}")
    for m in no_approach_signal(drawn, home, got["intermediates"]):
        print(f"mast_plan: no signal governs the approach to home signal {m['name']} on {m['track']} (49 CFR 236.310)",
              file=sys.stderr)
    return got


def no_approach_signal(drawn: Drawn, home: Sequence[HomeMast], inter: Sequence[Intermediate]) -> list[HomeMast]:
    """The home masts on the main that a train can come to with no signal before them, other than one that leaves a yard
    or station (mast_routes.approach_unsignalled; 49 CFR 236.310). A way from a level not in `drawn.levels` is not
    judged: its signals are not in this plan."""
    at = mast_legs(home)
    posts = {bi: at.get(bi, set()) for bi, (title, _b, _o) in enumerate(drawn.bands) if title in drawn.levels}
    ahead: defaultdict[int, set[Leg]] = defaultdict(set)
    for x in inter:
        ahead[x["band"]].add(x["to"])
    track = by_leg(drawn.found)
    return [m for m in home if track[(m["band"], m["node"], m["leg"])]["main"]
            and approach_unsignalled(drawn.bands, (m["band"], m["node"], m["leg"]), posts, ahead, drawn.joined)]


def run_blocks(band: Band, blocks: BandBlocks) -> list[BlockRun]:
    """Each run of `band` (plan_tracks.runs, without the insides of crossovers) with its `blocks` in order from its
    start; one that runs on through a turnback is counted once."""
    inside = {sid for _leg, _half, sid in crossover_halves(band["nodes"], band["strands"]).values()}
    out = []
    for start, chain, end in runs(band, inside):
        seq: list[str] = []
        for sid, rev in chain:
            held = blocks["blocks"].get(sid, [])
            for b in held[::-1] if rev else held:
                if not seq or seq[-1] != b:
                    seq.append(b)
        out.append(BlockRun(start, seq, end))
    return out


def node_mileposts(band: Band) -> dict[str, float]:
    """{node: milepost} of every node the band's milepost count reaches (band["mp"]: plan edge -> (the node it is
    counted from, the count there, its length in miles, its `u` node)); none on a sheet without mileposts."""
    out: dict[str, float] = {}
    if not (count := band.get("mp")):
        return out
    for start, mp, length, u in count.values():
        out.setdefault(start, mp)
        out.setdefault(u, mp + length)
    for sid, st in band["strands"].items():             # a far end that is not `u`, where nothing is counted on from it
        if (row := count.get(edge_of(band, sid))) is not None:
            for n, _leg in (st["src"], st["dst"]):
                if band["nodes"].get(n, {}).get("kind") in JUNCTION:
                    out.setdefault(n, row[1] + row[2])
    return out


def signal_number(mp: float, west: bool, line: Line) -> int:
    """An intermediate's number: its milepost in tenths, or the next number, odd westbound and even eastbound. It stops
    on one over the line's last."""
    n = int(mp * 10 + 1e-9)
    number = n + ((n % 2 == 1) != west)
    if line.last is not None and number > line.last:
        raise SchematicError(f"MP {mp:.2f} gives intermediate number {number}; names on this line stop at {line.last}")
    return number


def assign_numbers(pending: Sequence[Pending]) -> list[Intermediate]:
    """The intermediates of `pending`, in its order, each named by its line code and number. Two pairs under two tenths
    of a mile apart can share a number: the lowest milepost keeps it, and each other takes the next one of its parity
    that no intermediate holds or would hold, so a mast without a clash keeps its own. Each shift is printed, with both
    mileposts. It stops on a shift past the line's last number."""
    own = {f"{p.line.code}{p.number}" for p in pending}
    holder: dict[str, Pending] = {}
    names: dict[int, str] = {}
    order = sorted(range(len(pending)), key=lambda i: (pending[i].line.code, pending[i].number, pending[i].mp,
                                                       pending[i].mast["dir"]))
    for i in order:
        p = pending[i]
        (code, last), number = p.line, p.number
        if held := holder.get(f"{code}{number}"):
            while f"{code}{number}" in own or f"{code}{number}" in holder:
                number += 2
            if last is not None and number > last:
                raise SchematicError(f"MP {p.mp:.3f}: intermediate {p.number} is held by MP {held.mp:.3f} and the next "
                                     f"free number {number} is over {last}, where names on this line stop")
            print(f"mast_plan: MP {p.mp:.3f} would be intermediate {code}{p.number}, which MP {held.mp:.3f} holds; "
                  f"named {code}{number}", file=sys.stderr)
        names[i] = f"{code}{number}"
        holder[names[i]] = p
    return [Intermediate(name=names[i], **p.mast) for i, p in enumerate(pending)]


def intermediates(drawn: Drawn, rules: Rules, layer: Layer, naming: Naming, band_runs: BandRuns) -> list[Intermediate]:
    """Step 2 (module text), over each band's runs."""
    bands, cm = drawn.bands, layer.cm
    running = running_names(drawn, rules)
    track_at = by_leg(drawn.found)
    pending: list[Pending] = []
    for bi, band_run in sorted(band_runs.items()):
        title, band, _o = bands[bi]
        level, os_ = drawn.levels[title], layer.bands[bi]["os"]
        if level not in naming.lines:
            raise SchematicError(f"{title}: no line given for the intermediates of level {level}")
        at = _Numbering(level, bi, naming.lines[level], node_mileposts(band), cm,
                        MILE_IN * CM_PER_IN / naming.scale_ratio, rules.cp_of)
        for raw in band_run:
            got = _signalled_run(band, raw, track_at.get((bi, *raw.start)), rules.cp_of, running)
            if got is None:
                continue
            run, switches = got
            _needs_lengths(run.blocks, cm)
            body = [b for b in run.blocks if b not in (os_.get(run.start[0]), os_.get(run.end[0]))]
            for a, b in zip(body, body[1:]):
                if min(cm[a], cm[b]) > rules.long_cm:
                    pending += _boundary_pair(run, switches, a, b, at)
    return assign_numbers(pending)


def _switch_at(band: Band, node: str) -> str:
    """The switch number of `node`, "" when it is not a switch."""
    d = band["nodes"][node]
    return switch_number(d.get("label")) if d["kind"] in JUNCTION else ""


def _needs_lengths(blocks: Iterable[str], cm: Mapping[str, float]) -> None:
    if missing := sorted(set(blocks) - set(cm)):
        raise SchematicError(f"no length for block(s) {missing}: a mast's place and milepost need every block's length")


def _signalled_run(band: Band, run: BlockRun, t: Track | None, cp_of: Mapping[str, str],
                   running: set[str]) -> tuple[BlockRun, list[str]] | None:
    """(the run, read from a balloon loop's half 1, and its two end switches' numbers) where the run, on track `t`,
    takes intermediates; None elsewhere."""
    start, blocks, end = run
    if t is None or any(band["nodes"][n]["kind"] not in JUNCTION for n, _p in (start, end)):
        return None
    switches = [_switch_at(band, start[0]), _switch_at(band, end[0])]
    a, b = (cp_of.get(s) for s in switches)
    if (a is None and b is None) or not (t["main"] or t["name"] in running or a == b):
        return None
    if start[0] == end[0] and start[1] != LOOP_FIRST:
        return BlockRun(end, blocks[::-1], start), switches[::-1]
    return run, switches


class _Numbering(NamedTuple):
    """What _boundary_pair reads of a band: its level, index, line, mileposts ({node: milepost}), block lengths, the cm
    in a scale mile and {switch: interlocking}."""
    level: int
    bi: int
    line: Line
    mp_at: Mapping[str, float]
    cm: Mapping[str, float]
    mile_cm: float
    cp_of: Mapping[str, str]


def _boundary_pair(run: BlockRun, switches: list[str], a: str, b: str, at: _Numbering) -> list[Pending]:
    """The westbound and eastbound intermediates at the boundary of blocks `a` and `b` on `run`, whose end switches are
    `switches`."""
    (start, blocks, end), mp_at = run, at.mp_at
    for (n, _p), switch in zip((start, end), switches):
        if n not in mp_at:
            raise SchematicError(f"the boundary {a}|{b} cannot be numbered: switch {switch} is not on the "
                                 "milepost count (milepost_origin starts it, milepost_branches adds track to it)")
    total = sum(at.cm[x] for x in blocks)
    from_start = sum(at.cm[x] for x in blocks[:blocks.index(b)])
    start_is_west = mp_at[start[0]] <= mp_at[end[0]]
    if start_is_west:
        mp = mp_at[start[0]] + from_start / at.mile_cm
    else:
        mp = mp_at[end[0]] + (total - from_start) / at.mile_cm
    out = []
    for west in (True, False):
        to_start = west == start_is_west
        toward, other = switches if to_start else switches[::-1]
        out.append(Pending(at.line, signal_number(mp, west, at.line), mp, dict(
            level=at.level, band=at.bi, dir="west" if west else "east", protects=a if to_start else b,
            facing=b if to_start else a, milepost=round(mp, 3), start=start, end=end, to=start if to_start else end,
            toward=toward, other=other, dist=round(from_start if to_start else total - from_start, 1),
            total=round(total, 1), cp=at.cp_of.get(toward) or at.cp_of[other])))
    return out


def virtual_masts(drawn: Drawn, home: Sequence[HomeMast], band_runs: BandRuns, cm: Mapping[str, float],
                  naming: Naming) -> list[VirtualMast]:
    """Step 3 (module text), in the order of the switches the tracks leave, west before east, then the plan order of the
    tracks. It stops on a buffer stop no track from a switch reaches, and on two masts of one name."""
    bands = drawn.bands
    reach = _buffer_stop_tracks(bands, band_runs)
    placed: list[tuple[tuple[Any, ...], VirtualMast]] = []
    for (bi, stop), who in sorted(_buffer_stops_reached(bands, drawn.joined, home).items()):
        title, band, _o = bands[bi]
        needed_by = sorted(who, key=number_order)
        if (bi, stop) not in reach:
            raise SchematicError(f"the routes of {', '.join(needed_by)} end at buffer stop {stop} on {title!r}, which "
                                 "no track from a switch reaches: no virtual mast can stand there")
        (n, p), seq = reach[(bi, stop)]
        _needs_lengths(seq, cm)
        try:
            name = naming.virtual(seq[-1])
        except ValueError as exc:
            raise SchematicError(f"buffer stop {stop} on {title!r}: {exc}") from exc
        east = TAU[p] * rail_of(drawn, bi)[n] == 1                      # the way a train heads for the buffer stop
        switch = _switch_at(band, n)
        order = (number_order(switch), east, end_order(end_leg(bands, drawn.joined, bi, (n, p))))
        placed.append((order, VirtualMast(
            name=name, level=drawn.levels[title], band=bi, node=n, leg=p, switch=switch, bumper=stop,
            dir="east" if east else "west", facing=seq[-1], seq=seq, total=round(sum(cm[b] for b in seq), 1),
            needed_by=needed_by)))
    names = [m["name"] for _order, m in placed]
    if twice := sorted({n for n in names if names.count(n) > 1}, key=number_order):
        raise SchematicError(f"two buffer stops would give one virtual mast name: {', '.join(twice)}")
    return [m for _order, m in sorted(placed, key=lambda x: x[0])]


def _buffer_stops_reached(bands: Bands, joined: Joined, home: Sequence[HomeMast]) -> dict[tuple[int, str], set[str]]:
    """{(band, buffer stop): the home masts with a route that ends there}."""
    posts = mast_legs(home)
    out: defaultdict[tuple[int, str], set[str]] = defaultdict(set)
    for m in home:
        for stop in route_ends(bands, (m["band"], m["node"], m["leg"]), posts, joined):
            out[stop].add(m["name"])
    return out


def _buffer_stop_tracks(bands: Bands, band_runs: BandRuns) -> dict[tuple[int, str], tuple[Leg, list[str]]]:
    """{(band, buffer stop): (the switch leg the track to it leaves, its blocks from that switch)}."""
    out = {}
    for bi, band_run in band_runs.items():
        nodes = bands[bi][1]["nodes"]
        for start, blocks, end in band_run:
            for here, there, seq in ((start, end, blocks), (end, start, blocks[::-1])):
                if nodes[there[0]].get("sub") == "bumper" and nodes[here[0]]["kind"] in JUNCTION:
                    out[(bi, there[0])] = (here, seq)
    return out
