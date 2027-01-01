"""The owner's exceptions to the block and mast rules, as the plan overrides hold them for `schematic tables`.

`exceptions` is a list, one row for each, with its reason. Tracks, blocks and masts have the names the tables give them:

    {"split": "Track 9-11", "reason": ".."}                 two blocks, parted at the turnback the track is folded at
    {"give": "Track 4-8", "to": "OS 4", "reason": ".."}     the track is part of that switch's block; two rows for one
                                                            track give each end its half
    {"give": "Track 1-2", "to": "OS 1", "cm": 40, ..}       only the piece that long at that switch
    {"no_mast": "Mast 7LB", "reason": ".."}                 this home mast is left out
    {"exit_dwarf": "Track 11 Spur", "reason": ".."}         a dwarf lets a train out of the spur
    {"running": "Track 1-11", "reason": ".."}               the track counts as running track

read() checks the rows, overrides() turns those on tracks into the rules' own input (block_overrides), home_masts()
places the home masts without those left out, and check_buffer_stops() stops on two buffer stops given to one block.
SchematicError names the row, by its line in the list.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any, NamedTuple

from . import mast_rule
from .block_overrides import MastRow, Overrides, Split, TrackGift
from .core import SchematicError, number_order
from .mast_plan import buffer_stops_reached
from .plan_tracks import Track, by_leg, plan_order, track_key

WHERE = "the exceptions"
KINDS = {"split": (), "give": ("to", "cm"), "no_mast": (), "exit_dwarf": (), "running": ()}     # {kind: its other keys}


class Row(NamedTuple):
    line: int
    kind: str
    name: str
    to: str = ""
    cm: float | None = None

    def fault(self, why: str) -> SchematicError:
        return SchematicError(f'{WHERE} line {self.line} ("{self.kind}": "{self.name}"): {why}')


def read(opts: Mapping[str, Any]) -> list[Row]:
    """The rows of `exceptions` in the plan overrides `opts`."""
    given = opts.get("exceptions", [])
    if not isinstance(given, list):
        raise SchematicError(f"exceptions must be a list of rows, not {given!r}")
    return [_row(i, r) for i, r in enumerate(given, 1)]


def _row(line: int, r: Any) -> Row:
    at = f"{WHERE} line {line}"
    kinds = [k for k in KINDS if k in r] if isinstance(r, dict) else []
    if len(kinds) != 1:
        raise SchematicError(f"{at}: {r!r} is not an object with one of {', '.join(KINDS)}")
    kind, = kinds
    if unknown := sorted(set(r) - {kind, "reason", *KINDS[kind]}):
        raise SchematicError(f"{at}: {', '.join(unknown)} is no key of a {kind} row")
    for key in (kind, "reason", *(["to"] if kind == "give" else [])):
        if not isinstance(r.get(key), str) or not r[key].strip():
            raise SchematicError(f"{at}: a {kind} row needs {key!r}, a text, not {r.get(key)!r}")
    cm = r.get("cm")
    if "cm" in r and (isinstance(cm, bool) or not isinstance(cm, (int, float))):
        raise SchematicError(f"{at}: cm is a number, not {cm!r}")
    return Row(line, kind, r[kind], r.get("to", ""), cm)


def overrides(rows: Sequence[Row], found: Sequence[Track], corners: Mapping[str, Mapping[str, str]]) -> Overrides:
    """The rows on tracks, as the block and mast rules take them, for the named tracks `found`; `corners` as
    mast_rule.Rules has them."""
    given = [r.name for r in rows if r.kind == "give"]
    out = Overrides(WHERE, [], [], [], [], [], [])
    for r in rows:
        if r.kind == "no_mast":
            continue
        t = _track(r, found)
        key = track_key(t)
        if key is None:
            raise r.fault("the track has no switch at either end")
        same = sorted((u for u in found if u["level"] == t["level"] and track_key(u) == key), key=plan_order)
        parallel = same.index(t) + 1 if len(same) > 1 else None
        if r.kind == "give":
            end = _end(r, t, corners) if r.cm is not None or given.count(r.name) > 1 else ""
            out.tracks.append(TrackGift(r.line, t["level"], key, r.to, parallel, end, r.cm))
        elif r.kind == "split":
            if t["loop"]:
                raise r.fault("a balloon loop is two blocks without a row")
            if len(t["strands"]) != 2:
                raise r.fault("only a track drawn with one turnback can be split, and it parts there")
            out.splits.append(Split(r.line, t["level"], key, parallel))
        else:
            to = out.running if r.kind == "running" else out.exit_dwarfs
            to.append(MastRow(r.line, t["level"], key, parallel))
    return out


def _track(r: Row, found: Sequence[Track]) -> Track:
    hits = [t for t in found if t["name"] == r.name]
    if not hits:
        raise r.fault(f"the plan has no such track (it has {_listed({t['name'] for t in found})})")
    if r.kind in ("split", "give") and (len(hits) > 1 or "beyond" in hits[0]):
        raise r.fault("the track is drawn in two pieces, joined by a helix or a connector, and stays one block")
    return hits[0]


def _end(r: Row, t: Track, corners: Mapping[str, Mapping[str, str]]) -> str:
    """The end switch of track `t` whose block the row names."""
    ends = [str(v) for k, v in t["ends"] if k == "sw"]
    for s in ends:
        if r.to in corners.get(s, {}).values() or r.to == f"OS {s}":
            return s
    raise r.fault(f"{r.to} is the block of no switch at its ends ({', '.join(ends)})")


def home_masts(rows: Sequence[Row], drawn: mast_rule.Drawn, rules: mast_rule.Rules) -> list[mast_rule.HomeMast]:
    """mast_rule.home_masts without the masts the rows leave out, each named as it is with none left out."""
    masts = mast_rule.home_masts(drawn, rules)
    out = {r.name: r for r in rows if r.kind == "no_mast"}
    if not out:
        return masts
    names = {f"Mast {m['name']}" for m in masts}
    for r in out.values():
        if r.name not in names:
            raise r.fault(f"the plan has no such home mast (with none left out it has {_listed(names)})")
    tracks = by_leg(drawn.found)
    places: dict[tuple[str, str], list[str]] = {}
    for m in masts:
        track = tracks[(m["band"], m["node"], m["leg"])]["name"]
        places.setdefault((track, m["switch"]), []).append(f"Mast {m['name']}")
    gone = {at: here for at, here in places.items() if out.keys() & set(here)}
    for (track, switch), here in gone.items():
        if kept := [n for n in here if n not in out]:
            r = next(out[n] for n in here if n in out)
            raise r.fault(f"{', '.join(kept)} is at Switch {switch} on {track} too, and both are left out or neither: "
                          "give it a row as well")
    return mast_rule.home_masts(drawn, rules._replace(given=rules.given._replace(no_home=frozenset(gone))))


def check_buffer_stops(rows: Sequence[Row], drawn: mast_rule.Drawn, home: Sequence[mast_rule.HomeMast]) -> None:
    """Stop where the rows give one block two tracks with a buffer stop that a route of the masts `home` ends at: each
    needs a hidden mast, named from its block."""
    reached = buffer_stops_reached(drawn.bands, drawn.joined, home)
    into: dict[str, list[Row]] = {}
    for r in rows:
        if r.kind == "give" and r.cm is None:
            t = _track(r, drawn.found)
            if any((t["band"], n) in reached for n, _leg in t["legs"]):
                into.setdefault(r.to, []).append(r)
    for block, both in into.items():
        if len(both) > 1:
            named = " and ".join(f'line {r.line} ("give": "{r.name}")' for r in both)
            raise SchematicError(f"{WHERE} {named}: these tracks end at buffer stops, and {block} can take only one "
                                 "such track: give only one of them")


def _listed(names: Collection[str]) -> str:
    return ", ".join(sorted(names, key=number_order))
