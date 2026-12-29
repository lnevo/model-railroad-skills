"""Helix sides: the end of its band, west or east, that each helix track runs to (layer 1).

    "helix_side": "east"                                    # every helix track of the input
    "helix_side": {"3": "west", "17": "east"}               # by the switch the helix track leaves
    "helix_side": {"Outer": "west", "Inner": "east"}        # or by the helix track's name

The object names every helix end of the input, so none is left to chance; its keys that start with "_" are notes. The
side is written on the track end in the graph, before the cut into levels, and the layout chooses the orientation that
keeps it. What cannot be read stops, naming the switch or track; a side the drawing could not keep is said in the log.
"""
from . import edits
from .core import SchematicError, tidy

SIDES = ("west", "east")


def helix_ends(g):
    """[(helix end, the node its track comes from, the track's names)] of a graph."""
    return [(n, m, e["names"]) for e in g["edges"] for n, m in ((e["u"], e["v"]), (e["v"], e["u"]))
            if g["nodes"][n].get("sub") == "helix"]


def called(g, m, names):
    """A helix end as a message names it: its track and the switch it leaves."""
    label = g["nodes"][m].get("label") if g["nodes"][m]["kind"] != "end" else None
    track = " / ".join(tidy(names))
    return " from ".join(w for w in (track, f"switch {label}" if label else "") if w) or "a helix track with no name"


def switches(g, sides):
    """{key: junction} for the keys of the object `sides` that name a junction of the graph as it stands. Taken before
    `helix` names its tracks, so a key such as 1@East Lead means here what it means in `helix`."""
    out = {}
    for key in sides:
        if not key.startswith("_"):
            try:
                out[key] = edits.by_label(g, key)
            except SchematicError:              # a track's name, or a switch by its helix track's name: `mark` reads it
                pass
    return out


def mark(g, sides, known):
    """Write on each helix end of the graph the side the object `sides` gives it. `known` is what `switches` read."""
    ends = helix_ends(g)
    given = {}                                  # helix end -> (side, the key that gives it)
    for key, side in sides.items():
        if key.startswith("_"):
            continue
        if side not in SIDES:
            raise SchematicError(f"helix_side for {key} must be west or east, not {side!r}")
        why = ""
        try:
            node = known[key] if key in known else edits.by_label(g, key)
        except SchematicError as e:
            node, why = None, f"; {e}"
        by_switch = {n for n, m, _ in ends if m == node}
        by_track = {n for n, _, names in ends if key in (*names, *tidy(names))}
        if by_switch and by_track and by_switch != by_track:
            raise SchematicError(f"helix_side names {key}, which is a helix track and a switch that another helix track leaves; "
                                 "name each by its other name")
        hits = by_switch or by_track
        if not hits:
            have = ", ".join(sorted({called(g, m, names) for _, m, names in ends})) or "none"
            raise SchematicError(f"helix_side names {key}, which is neither a helix track nor a switch that one leaves "
                                 f"(helix tracks: {have}{why})")
        for n in sorted(hits):
            old, by = given.setdefault(n, (side, key))
            if old != side:
                raise SchematicError(f"helix_side gives one helix track two sides: {old} as {by} and {side} as {key}")
    left = sorted({called(g, m, names) for n, m, names in ends if n not in given})
    if left:
        raise SchematicError(f"helix_side gives no side for {', '.join(left)}; an object names every helix track")
    for n, (side, _) in given.items():
        g["nodes"][n]["side"] = side


def not_kept(band):
    """The log's text for each helix end of a laid out band that is not in the half of the band its side says."""
    x = band["x"]
    mid = (min(x.values()) + max(x.values())) / 2
    ends = {n: s["name"] for s in band["strands"].values() for n in (s["src"][0], s["dst"][0])}
    return [f"helix_side: helix track {ends.get(n) or '(no name)'} could not be drawn at the {d['side']} end"
            for n, d in band["nodes"].items()
            if d.get("sub") == "helix" and d.get("side") and x[n] != mid and (d["side"] == "east") != (x[n] > mid)]
