"""Which OS block a short track or a given piece of track belongs to, for block_layer.layer: a link (is_link) is part of
the OS block at one of its ends (link_block), and a track the owner's overrides give to OS blocks is cut into pieces
(given_pieces).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NamedTuple

from .core import number_order
from .plan_tracks import Track

Ends = dict[str, "str | None"]                  # end_blocks: {end switch: the OS block at that end on the band}


class Gift(NamedTuple):
    """An OS block the overrides line `line` gives to a track, to its piece at one end (`cm` its length) or to a
    crossover half."""
    block: str
    line: int
    cm: float | None = None


class Piece(NamedTuple):
    """A piece of a track given to OS blocks: its own name, its block, the overrides line that gives it (0 for the
    rest of the track, its own block) and its length."""
    name: str
    block: str
    line: int
    cm: float


class Problems(NamedTuple):
    """Where a fault is added: `bad`, with the level and the name of the overrides its message gives."""
    level: int
    where: str
    bad: list[str]


def is_link(t: Track, link_cm: float) -> bool:
    """Whether track `t` is a link: between two different switches and shorter than `link_cm`."""
    sws = [v for k, v in t["ends"] if k == "sw"]
    return len(sws) == 2 and sws[0] != sws[1] and t["cm"] < link_cm


def link_block(t: Track, ends: Ends, masts: Mapping[str, str], problems: Problems) -> tuple[str | None, str | None]:
    """(the OS block link `t` is part of, why) from `ends` (end_blocks) and `masts` ({end switch: the home mast that
    stands at its points facing the link}). The block boundary is at a mast: with one at one end, the OS block at the
    other; with none, the lower-numbered switch's. A mast at both ends is a problem (and None): the link would be
    inside the OS block of one of them."""
    level, where, bad = problems
    if len(masts) > 1:
        bad.append(f"level {level}: the link {t['name']} has a home mast facing it at both ends ("
                   + ", ".join(f"Mast {m} at Switch {s}"
                               for s, m in sorted(masts.items(), key=lambda x: number_order(x[0])))
                   + f"): one of them would stand inside its own OS block; give the link to one OS block in {where}")
        return None, None
    if masts:
        (s, mast), = masts.items()
        return next((ends[v] for v in ends if v != s), None), (
            f"OS block at its other end: Mast {mast} stands at Switch {s}'s points facing it, so the block boundary "
            "is at the mast")
    return ends[min(ends, key=number_order)], "lower-numbered switch's OS block"


def end_blocks(t: Track, nodes: Mapping[str, Any], os_: Mapping[str, str],
               corners: Mapping[str, Mapping[str, str]], problems: Problems) -> Ends:
    """{end switch: the OS block at that end of track `t` on this band (`os_`), None for a switch drawn on another
    band}: at a double crossover, the corner block of the leg the track leaves (`corners`, {switch number: {leg:
    block}}). A double crossover with no corner given is a problem (and None)."""
    out: Ends = {}
    for (node, port), (kind, end) in zip(t["legs"], t["ends"]):
        if kind != "sw":
            continue
        number = str(end)
        if node not in os_:
            out[number] = None
        elif nodes[node]["kind"] == "dx":
            out[number] = corners.get(number, {}).get(port)
            if out[number] is None:
                problems.bad.append(f"level {problems.level}: {t['name']} leaves double crossover {number} at leg "
                                    f"{port}, which has no corner block given")
        else:
            out[number] = os_[node]
    return out


def given_pieces(t: Track, gifts: Mapping[str, Gift], own: str, ends: Ends, problems: Problems) -> list[Piece] | None:
    """The pieces of a track the overrides give to OS blocks (`gifts`, {end switch: Gift}, "" the whole track), from
    its lower-numbered switch's end: the whole track as one piece of its own name, or a piece per end given ("<track>
    at <switch>"). Pieces at both ends share the track evenly; a piece at one end takes the length its line gives, and
    the rest stays the track's own block `own`. None, with the problem added, when a block is not the OS block at its
    end, a parted track is drawn in several pieces, or a length is missing, out of range or given where none is
    taken."""
    if "" in gifts:
        return _whole_piece(t, gifts[""], ends, problems)
    if len(t["strands"]) != 1:
        problems.bad.append(f"{problems.where} lines {', '.join(str(g.line) for g in gifts.values())}: {t['name']} is "
                            f"drawn as {len(t['strands'])} pieces; a track parted at an end is one")
        return None
    sws = sorted(ends, key=number_order)
    out: list[Piece] = []
    for s in sws:
        if s in gifts:
            piece = _end_piece(t, s, ends[s], gifts, problems)
            if piece is None:
                return None
            out.append(piece)
    if len(gifts) == 1:                         # the rest of the track stays its own block
        rest = Piece(own, own, 0, round(t["cm"] - out[0].cm, 1))
        out = [out[0], rest] if sws[0] in gifts else [rest, out[0]]
    return out


def _whole_piece(t: Track, gift: Gift, ends: Ends, problems: Problems) -> list[Piece] | None:
    at = f"{problems.where} line {gift.line}"
    if gift.cm is not None:
        problems.bad.append(f"{at}: cm {gift.cm:g} for the whole of {t['name']}: only a piece at one end takes its "
                            "length")
        return None
    if gift.block not in ends.values():
        problems.bad.append(f"{at}: {t['name']} is given {gift.block}, the OS block of neither of its end switches")
        return None
    return [Piece(t["name"], gift.block, gift.line, t["cm"])]


def _end_piece(t: Track, s: str, os_block: str | None, gifts: Mapping[str, Gift], problems: Problems) -> Piece | None:
    block, line, cm = gifts[s]
    name = f"{t['name']} at {s}"

    def fault(why: str) -> None:
        problems.bad.append(f"{problems.where} line {line}: {why}")

    if block != os_block:
        return fault(f"the piece of {t['name']} at Switch {s} is given {block}, not that switch's OS block {os_block}")
    if len(gifts) == 2:
        if cm is not None:
            return fault(f"cm {cm:g} for {name}: only a piece at one end takes its length (pieces at both ends share "
                         "the track evenly)")
        return Piece(name, block, line, round(t["cm"] / 2, 1))
    if cm is None:
        return fault(f"{name}: give its cm, the length of the piece inside {block}")
    if not 0 < cm < t["cm"]:
        return fault(f"{name}: cm {cm:g} is not above 0 and under the track's {t['cm']:g}")
    return Piece(name, block, line, cm)
