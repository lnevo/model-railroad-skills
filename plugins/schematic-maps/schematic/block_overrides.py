"""The owner's exceptions to the block and mast rules, as plain input, and the tracks and crossover halves of the
drawing they name.

An Overrides holds the rows of one hand list and the list's name, for messages. A row names a track by its end
switches, lower number first, or a track up a helix by its switch and the helix's tag (plan_tracks.track_key), so it
follows its track into a new export of the plan:
- TrackGift: a track between two switches, or its piece at one of them (`end`), is part of the OS block `block`, which
  must be the one at that end (at either end for a whole track). A piece at one end gives its length `cm` and the rest
  stays a block of its own; pieces at both ends share the track evenly. `inside` keeps a piece inside its OS block
  with no block of its own.
- HalfGift: one half of a single crossover has an OS block `block` of its own; both halves have a row, or neither.
  `label` is the half's switch label; where both halves carry one label, `toward` is the switch the half's leg A track
  runs to.
- Split: a track folded at one turnback is two blocks parted there.
- MastRow, in one of three lists: `running`, the track counts as running track (mast_rule); `no_home`, no home mast
  stands where the track meets its switch `end`; `exit_dwarfs`, a dwarf lets a train out of the spur at its switch.

split_edges(), mast_exceptions() and resolve() find what the rows name among the tracks of the levels drawn; a row of
another level is passed by. SchematicError gives the list, the line and the level of every row that does not fit.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from .block_pieces import Gift
from .core import SchematicError, crossover_halves
from .plan_tracks import Bands, Levels, Track, TrackKey, entry_key, find_track, leg_ends

Half = tuple[int, str]                          # a crossover half on the sheet: (band, switch node)


class TrackGift(NamedTuple):
    line: int
    level: int
    switches: tuple[str, str]
    block: str
    parallel: int | None = None
    end: str = ""
    cm: float | None = None
    inside: bool = False


class HalfGift(NamedTuple):
    line: int
    level: int
    label: str
    block: str
    toward: str = ""


class Split(NamedTuple):
    line: int
    level: int
    switches: tuple[str, str]
    parallel: int | None = None


class MastRow(NamedTuple):
    line: int
    level: int
    switches: tuple[str, str]
    parallel: int | None = None
    end: str = ""


class Overrides(NamedTuple):
    where: str = "the block overrides"
    tracks: Sequence[TrackGift] = ()
    halves: Sequence[HalfGift] = ()
    splits: Sequence[Split] = ()
    running: Sequence[MastRow] = ()
    no_home: Sequence[MastRow] = ()
    exit_dwarfs: Sequence[MastRow] = ()


class MastExceptions(NamedTuple):
    """The mast rows by track name; `no_home` has each with the switch its mast would stand at."""
    running: frozenset[str] = frozenset()
    no_home: frozenset[tuple[str, str]] = frozenset()
    exit_dwarfs: frozenset[str] = frozenset()


@dataclass
class Resolved:
    """The rows by what they name: `tracks` {track (entry_key): {end switch, "" the whole track: Gift}}, `halves`
    {crossover half: Gift}, and the lines of the pieces kept `inside` their OS block."""
    tracks: dict[TrackKey, dict[str, Gift]] = field(default_factory=dict)
    halves: dict[Half, Gift] = field(default_factory=dict)
    inside: set[int] = field(default_factory=set)


def split_edges(found: Sequence[Track], levels: Levels, overrides: Overrides) -> dict[str, str]:
    """{plan edge: track name} of the tracks of `found` (named) that `overrides` splits in two at their turnback. It
    stops on a track split twice or drawn on more than one plan edge."""
    out: dict[str, str] = {}
    lines: dict[str, int] = {}

    def take(r: Split) -> None:
        t = _track_of(r, found)
        if t["name"] in lines:
            raise SchematicError(f"{t['name']} is already split on line {lines[t['name']]}")
        if len(t["trial"]) != 1:
            raise SchematicError(f"{t['name']}: drawn on {', '.join(t['trial'])}")
        lines[t["name"]] = r.line
        out[t["trial"][0].removeprefix("Track ")] = t["name"]

    _each(overrides.splits, take, levels, overrides.where)
    return out


def mast_exceptions(found: Sequence[Track], levels: Levels, overrides: Overrides) -> MastExceptions:
    """The mast rows of `overrides` by the tracks of `found` (named) they mean."""
    running: set[str] = set()
    no_home: set[tuple[str, str]] = set()
    exit_dwarfs: set[str] = set()

    def left_out(r: MastRow) -> None:
        t = _track_of(r, found)
        if ("sw", r.end) not in t["ends"]:
            raise SchematicError(f"end {r.end or 'blank'} is neither end switch of {t['name']}")
        no_home.add((t["name"], r.end))

    def dwarf(r: MastRow) -> None:
        t = _track_of(r, found)
        if r.switches[1]:
            raise SchematicError(f"{t['name']} is no spur: an exit dwarf lets a train out of one")
        exit_dwarfs.add(t["name"])

    _each(overrides.running, lambda r: running.add(_track_of(r, found)["name"]), levels, overrides.where)
    _each(overrides.no_home, left_out, levels, overrides.where)
    _each(overrides.exit_dwarfs, dwarf, levels, overrides.where)
    return MastExceptions(frozenset(running), frozenset(no_home), frozenset(exit_dwarfs))


def resolve(bands: Bands, found: Sequence[Track], levels: Levels, overrides: Overrides) -> Resolved:
    """The track and crossover half rows of `overrides` by what they name on `bands` and in `found` (named tracks)."""
    out = Resolved()

    def half(r: HalfGift) -> None:
        hits = _halves(r, bands, found, levels)
        if len(hits) != 1:
            raise SchematicError(f"{len(hits) or 'no'} crossover half labelled {r.label}"
                                 + (f" has its leg A track running to Switch {r.toward}" if r.toward else " is drawn"))
        if hits[0] in out.halves:
            raise SchematicError(f"that half is given its block on line {out.halves[hits[0]].line} too")
        out.halves[hits[0]] = Gift(r.block, r.line)

    def track(r: TrackGift) -> None:
        t = _track_of(r, found)
        if r.end and ("sw", r.end) not in t["ends"]:
            raise SchematicError(f"end {r.end} is neither end switch of {t['name']}")
        got = out.tracks.setdefault(entry_key(t), {})
        if r.end in got or "" in got or (got and not r.end):
            raise SchematicError(f"{t['name']} is given a block on line {next(iter(got.values())).line} already")
        got[r.end] = Gift(r.block, r.line, r.cm)
        if r.inside:
            out.inside.add(r.line)

    _each(overrides.halves, half, levels, overrides.where)
    _each(overrides.tracks, track, levels, overrides.where)
    return out


def _each(rows, take, levels: Levels, where: str) -> None:
    """Call `take` with each row of a level drawn, then stop with every row's fault in one message."""
    bad = []
    for r in rows:
        if r.level in levels.values():
            try:
                take(r)
            except SchematicError as exc:
                bad.append(f"line {r.line} (level {r.level}): {exc}")
    if bad:
        raise SchematicError(f"{where}: " + "; ".join(bad))


def _track_of(r: TrackGift | Split | MastRow, found: Sequence[Track]) -> Track:
    return find_track([t for t in found if t["level"] == r.level], r.switches, r.parallel)


def _halves(r: HalfGift, bands: Bands, found: Sequence[Track], levels: Levels) -> list[Half]:
    """The crossover halves row `r` may mean."""
    hits = [(bi, n) for bi, (title, band, _o) in enumerate(bands) if levels.get(title) == r.level
            for n in crossover_halves(band["nodes"], band["strands"])
            if band["nodes"][n]["label"].rstrip("*") == r.label]
    if not r.toward:
        return hits
    far = leg_ends(found)
    return [(bi, n) for bi, n in hits if (bi, n, "A") in far and far[(bi, n, "A")][1] == ("sw", r.toward)]
