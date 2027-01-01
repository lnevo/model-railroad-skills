"""The tracks of a solved sheet's bands: each track between its ends, its name and the keys a hand list finds it by.

runs() joins the strands of one band through their turnbacks. tracks() lists each track between its ends (switch,
helix or bumper), following a connector to the band beyond it, so a track cut by one is counted once. track_names()
names them ("Track <a>-<b>", "Track <n> Spur", "Track <n> Loop", " 1"/" 2" for parallel tracks, in plan_order).
track_key() gives a track's end switches, the key a hand list names it by, and find_track() the track of a key.
plan_order() and letter_order() order parallel tracks, and two masts of one number that face them, from the plan, never
from the drawn rows.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from typing import Any, NotRequired, TypedDict

from .core import JUNCTION, SchematicError, number_order, switch_number

Band = dict[str, Any]                           # a solved band: nodes, strands, R, x ...
Bands = Sequence[tuple[str, Band, dict]]        # (title, band, options) of every band, as sheet.build gives them
Levels = Mapping[str, int]                      # {band title: level}
Joined = Mapping[tuple[int, str], tuple[int, str]]      # le.partners: connector (band, node) -> (band, node)
End = tuple[str, str | None]                    # end_ref: ("sw", number), ("helix", tag), ("open", None) ...
Leg = tuple[str, str]                           # a switch leg on a band: (node, port)
LegKey = tuple[int, str, str]                   # a switch leg on the sheet: (band, node, port)
TrackKey = tuple[int, str]                      # a track's band and first strand (entry_key)
Run = tuple[Leg, list[tuple[str, bool]], Leg]   # runs: (start, [(strand, reversed)], end)

TRACK_ENDS = ("end", "helix")                   # end_leg's keys for an end that is no switch leg


class Track(TypedDict):
    """One track of the bands (tracks). `name` is filled by track_names or by the caller, `names` ({(band, strand):
    name}) by a caller that keeps names of its own. `beyond`, in a track cut by a connector, is {its end at the
    connector: the end of the track on the other band}."""
    level: int
    ends: tuple[End, End]
    legs: list[Leg]
    band: int
    plan_ends: tuple[str, ...]
    cm: float
    loop: bool
    main: bool
    row: int
    strands: list[str]
    trial: list[str]
    beyond: NotRequired[dict[Leg, LegKey]]
    name: NotRequired[str]
    names: NotRequired[dict[tuple[int, str], str]]


TrackEnd = tuple[Track, End]                    # a track at a switch leg and what its far end is


def strands_at(d: Mapping[str, Any]) -> dict[str, str]:
    """{port: strand} of node data `d`."""
    return {**d["ins"], **d["outs"]}


def far_leg(strand: Mapping[str, Any], n: str) -> Leg:
    """The (node, port) a strand reaches from its end at node `n`."""
    node, port = strand["dst"] if strand["src"][0] == n else strand["src"]
    return node, port


def runs(band: Band, skip: Collection[str] = ()) -> list[Run]:
    """The strands of `band` but those in `skip`, joined through turnbacks: [(start (node, port), [(strand id,
    reversed)], end (node, port))]."""
    nodes, strands = band["nodes"], band["strands"]
    done: set[str] = set()
    out: list[Run] = []

    def turn(n: str) -> bool:
        return nodes[n]["kind"].startswith("turn")

    def beyond(cur: str, node: str) -> str:
        nxt = next((k for k in strands if k != cur and node in (strands[k]["src"][0], strands[k]["dst"][0])), None)
        if nxt is None:
            raise SchematicError(f"turnback {node}: only track {cur} reaches it")
        return nxt

    for sid in sorted(strands):
        if sid in done or sid in skip:
            continue
        cur, rev = sid, False                   # back to a track end or switch, then forward
        for _ in range(len(strands) + 1):
            head = strands[cur]["dst"] if rev else strands[cur]["src"]
            if not turn(head[0]):
                break
            nxt = beyond(cur, head[0])
            rev = strands[nxt]["src"][0] == head[0]
            cur = nxt
        else:
            raise SchematicError(f"track {sid}: a closed loop of turnbacks with no switch or end")
        start = strands[cur]["dst"] if rev else strands[cur]["src"]
        chain = []
        for _ in range(len(strands)):
            chain.append((cur, rev))
            done.add(cur)
            tail = strands[cur]["src"] if rev else strands[cur]["dst"]
            if not turn(tail[0]):
                break
            cur = beyond(cur, tail[0])
            rev = strands[cur]["dst"][0] == tail[0]
        out.append((tuple(start), chain, tuple(tail)))
    return out


def edge_key(edge: str) -> str:
    """A plan edge with its connector cut letter dropped: a track cut by a connector is one track."""
    return re.sub(r"(?<=\d)[xy]$", "", edge)


def beyond_connector(bands: Bands, joined: Joined, bi: int, node: str) -> tuple[int, Leg] | None:
    """The far end of the track beyond connector `node` of band `bi`: (its band, (node, port)) at the other end of
    the one strand at the partner connector `joined` gives; None when `node` is no connector that `joined` pairs."""
    if bands[bi][1]["nodes"][node].get("sub") != "link" or (bi, node) not in joined:
        return None
    bj, m = joined[(bi, node)]
    other = bands[bj][1]
    return bj, far_leg(other["strands"][next(iter(strands_at(other["nodes"][m]).values()))], m)


def _pieces_beyond(bands: Bands, joined: Joined, bi: int, leg: Leg) -> tuple[LegKey, float]:
    """(where a track that ends at `leg` of band `bi` ends past every connector, the cm it runs there): `leg` itself
    and 0 where that is no connector `joined` pairs."""
    key, cm = (bi, *leg), 0.0
    while (far := beyond_connector(bands, joined, key[0], key[1])) is not None:
        key = (far[0], *far[1])
        band = bands[key[0]][1]
        cm += band["strands"][strands_at(band["nodes"][key[1]])[key[2]]]["cm"]
    return key, cm


def end_ref(bands: Bands, joined: Joined, bi: int, node: str, helix_tag: Mapping[int, str], levels: Levels) -> End:
    """What a track ends at: ("sw", number), ("helix", its level's tag in `helix_tag`), ("open", None) where
    it goes on past the drawing or past what was read, or ("bumper", None). A connector to another band is followed to
    the switch beyond it."""
    d = bands[bi][1]["nodes"][node]
    if d["kind"] in JUNCTION:
        return ("sw", switch_number(d.get("label") or node))
    if d.get("sub") == "helix":
        title = bands[bi][0]
        level = levels.get(title)
        if level not in helix_tag:
            raise SchematicError(f"a track reaches the helix end on band {title!r}, whose level has no helix tag")
        return ("helix", helix_tag[level])
    if (far := beyond_connector(bands, joined, bi, node)) is not None:
        return end_ref(bands, joined, far[0], far[1][0], helix_tag, levels)
    return ("open" if d.get("sub") in ("open", "cut") else "bumper", None)


def end_label(bands: Bands, joined: Joined, bi: int, node: str) -> str:
    """The switch label a track ends at (its node id when it has none), followed through a connector to another band;
    "" at any other end."""
    d = bands[bi][1]["nodes"][node]
    if d["kind"] in JUNCTION:
        return d.get("label") or node
    if (far := beyond_connector(bands, joined, bi, node)) is not None:
        return end_label(bands, joined, far[0], far[1][0])
    return ""


def end_leg(bands: Bands, joined: Joined, bi: int, end: Leg) -> str:
    """A track end (node, port) by its plan switch label and leg ("7AB", "9C"; a moved switch's star dropped),
    followed through a connector as end_ref does; "helix" at a helix end, "end" at any other (a bumper)."""
    node, port = end
    d = bands[bi][1]["nodes"][node]
    if d["kind"] in JUNCTION:
        return f"{(d.get('label') or node).rstrip('*')}{port}"
    if d.get("sub") == "helix":
        return "helix"
    if (far := beyond_connector(bands, joined, bi, node)) is not None:
        return end_leg(bands, joined, far[0], far[1])
    return "end"


def end_order(key: str) -> tuple[Any, ...]:
    """The sort key of an end_leg key: a switch leg by its number, half letter and leg ("7AB" before "7BA" before
    "9B"), any other end after every switch leg."""
    return (key in TRACK_ENDS, *number_order(key))


def entry_key(t: Track) -> TrackKey:
    """The key of track entry `t` that stays the same however the entry is copied: its band and its first strand."""
    return t["band"], t["strands"][0]


def plan_order(t: Track) -> tuple[Any, ...]:
    """The order of tracks that share their end switches (parallel tracks): by their ends' plan labels and legs,
    lower end first, so the numbers in "Track 7-9 1" and "2" come from the plan and not from the drawn rows."""
    return (*sorted(end_order(k) for k in t["plan_ends"]), t["trial"])


def letter_order(t: Track, half: int, leg: str) -> tuple[Any, ...]:
    """The order of two home masts of one number and direction (their A and B): by the plan order of the tracks they
    face, so the A mast faces a Spur 1 and the B mast its Spur 2, then a balloon loop's half, then the leg."""
    return (*plan_order(t), half, leg)


def tracks(bands: Bands, joined: Joined, helix_tag: Mapping[int, str], levels: Levels) -> list[Track]:
    """One entry per track of the bands `levels` holds (a track cut by a connector counted once); `helix_tag`
    ({level: tag}) says what a helix end on each level is called. `cm` is the whole track's, `strands`
    those drawn on the entry's own band, the first that holds the track."""
    found: list[Track] = []
    seen: set[tuple[str, ...]] = set()
    for bi, (title, band, _) in enumerate(bands):
        if title not in levels:
            continue
        strands, srow = band["strands"], band["R"]["srow"]
        for start, chain, end in runs(band):
            a, b = (end_ref(bands, joined, bi, n, helix_tag, levels) for n, _ in (start, end))
            # Two nodes of one switch number are a crossover's halves: the track between them lies inside the
            # crossover. A balloon loop starts and ends on the same node.
            if a[0] == b[0] == "sw" and a[1] == b[1] and start[0] != end[0]:
                continue
            edges = {edge_key(strands[sid]["edge"]): strands[sid]["cm"] for sid, _ in chain}
            key = tuple(sorted(edges))
            if key in seen:
                continue
            seen.add(key)
            far = {e: _pieces_beyond(bands, joined, bi, e) for e in (start, end)}
            track = Track(
                level=levels[title], ends=(a, b), legs=[start, end], band=bi,
                plan_ends=tuple(end_leg(bands, joined, bi, e) for e in (start, end)),
                cm=round(sum(edges.values()) + sum(cm for _leg, cm in far.values()), 1),
                loop=start[0] == end[0] and a[0] == "sw",
                main=any(strands[sid]["main"] for sid, _ in chain),
                row=min(srow.get(sid, 0) for sid, _ in chain),
                strands=[sid for sid, _ in chain],
                trial=sorted({"Track " + e for e in edges}))
            if beyond := {e: leg for e, (leg, _cm) in far.items() if leg != (bi, *e)}:
                track["beyond"] = beyond
            found.append(track)
    return found


def track_names(found: Sequence[Track]) -> None:
    """Fill `name` in each track entry (see the module text); a track up a helix is "Track <switch>-<tag>"."""
    groups: defaultdict[str, list[Track]] = defaultdict(list)
    for t in found:
        sw = sorted([str(v) for k, v in t["ends"] if k == "sw"], key=number_order)
        helix = [str(v) for k, v in t["ends"] if k == "helix"]
        if not sw:
            raise SchematicError(f"a track ({', '.join(t['trial'])}) has no switch at either end, so it has no name")
        if len(sw) == 2 and sw[0] == sw[1]:
            stem = f"Track {sw[0]} Loop"
        elif not helix and len(sw) == 1:
            stem = f"Track {sw[0]} Spur"
        else:
            stem = "Track " + "-".join(sw + helix)
        groups[stem].append(t)
    for stem, ts in groups.items():
        if len(ts) == 1:
            ts[0]["name"] = stem
            continue
        for i, t in enumerate(sorted(ts, key=plan_order), 1):
            t["name"] = f"{stem} {i}"


def track_key(t: Track) -> tuple[str, str] | None:
    """The end switches of a track entry, lower number first: (a, b) between two switches, (n, n) for a balloon loop,
    (n, "") for a spur, and (n, the helix's tag) for a track up a helix. None with no switch at either end. A hand list
    that names a track by this key follows a renumbered switch, where a generated name would have to be typed again."""
    sw = sorted((str(v) for k, v in t["ends"] if k == "sw"), key=number_order)
    helix = [str(v) for k, v in t["ends"] if k == "helix"]
    return (sw[0], [*sw[1:], *helix, ""][0]) if sw else None


def leg_keys(t: Track) -> list[LegKey]:
    """The two ends of a track on the sheet, in the order of its `ends`, each past any connector."""
    return [t.get("beyond", {}).get((n, p), (t["band"], n, p)) for n, p in t["legs"]]


def by_leg(found: Sequence[Track]) -> dict[LegKey, Track]:
    """{(band, switch node, leg): track entry} of every track end."""
    return {leg: t for t in found for leg in leg_keys(t)}


def leg_ends(found: Sequence[Track]) -> dict[LegKey, TrackEnd]:
    """{(band, node, leg): (track, its far end)} of every track end."""
    return {leg: (t, far) for t in found for leg, far in zip(leg_keys(t), reversed(t["ends"]))}


def find_track(found: Sequence[Track], key: tuple[str, str], parallel: int | None = None) -> Track:
    """The one named track of `found` between the switches of `key` (as track_key gives them); `parallel` (1, 2 in
    plan_order) picks one where several run there. SchematicError, saying what does run there, when none or several
    match."""
    same = [t for t in found if track_key(t) == key]
    if len(same) > 1:
        same.sort(key=plan_order)
    far = f" to {'Switch' if key[1][0].isdigit() else 'helix'} {key[1]}" if key[1] else " spur"
    ends = f"Switch {key[0]}{far}"
    names = ", ".join(t["name"] for t in same)
    if not same:
        near = sorted({t["name"] for t in found if (set(key) - {""}) & set(track_key(t) or ())})
        raise SchematicError(f"no track runs {ends} (tracks at those switches: {', '.join(near) or 'none'})")
    if parallel is None:
        if len(same) > 1:
            raise SchematicError(f"{len(same)} tracks run {ends} ({names}): give parallel, 1 for the first in "
                                 "plan_order")
        return same[0]
    if len(same) < 2 or not 1 <= parallel <= len(same):
        raise SchematicError(f"parallel {parallel} of {ends}, but {len(same)} track{'s' * (len(same) != 1)} run there "
                             f"({names})")
    return same[parallel - 1]
