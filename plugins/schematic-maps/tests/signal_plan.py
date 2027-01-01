"""The example railroad as the mast rules read it, and a small band of hand-made tracks: fixtures of the mast tests."""
import functools

import helpers
from schematic import direction_breaks, le, plan_tracks, sheet
from schematic.mast_rule import Drawn, Rules

LEVELS = {"Upper level": 1, "Lower level": 2}
LOOP = ("5B", "5C")                             # the one track of the example that turns a train back
CP_OF = {"1": "West", "2": "West", "11": "West", "6": "Middle", "3": "East", "8": "East", "4": "East", "5": "Loop",
         "21": "Summit", "22": "Summit"}
CORNERS = {"6": {leg: f"OS 6{leg.lower()}" for leg in "ABCD"}}
RULES = Rules(CP_OF, 150.0, CORNERS)


@functools.cache
def prepared():
    """(the example's plan graph before any layout, its options)."""
    opts = sheet.page_options([(helpers.graph(), "example")], helpers.data_with_signals(), False)[0]
    return sheet.prepare(helpers.graph(), opts, sheet.helix_order(list(opts.get("helix", {}).values()), opts)), opts


@functools.cache
def drawn():
    bands = helpers.build().bands
    joined = le.partners(bands)
    found = plan_tracks.tracks(bands, joined, {1: "H1", 2: "H2"}, LEVELS)
    plan_tracks.track_names(found)
    rail = direction_breaks.solve(*prepared(), [LOOP], "list.csv")
    rails = {bi: direction_breaks.band_rail(title, band, rail) for bi, (title, band, _o) in enumerate(bands)}
    return Drawn(bands, joined, found, LEVELS, rails)


def made(tracks, main=(), ends=None, rails=None):
    """A Drawn of one band from `tracks` [(name, "1A", "3B", cm)], an end that is no switch leg being a bumper, or what
    `ends` {its name: sub} says. Every switch faces east unless `rails` says otherwise."""
    nodes, strands, found = {}, {}, []
    for name, a, b, cm in tracks:
        legs, refs = [], []
        for side, end in (("outs", a), ("ins", b)):
            switch = end[0].isdigit()
            n, port = (end[:-1], end[-1]) if switch else (end, "E")
            new = (dict(kind="switch", label=n, ins={}, outs={}) if switch else
                   dict(kind="end", sub=(ends or {}).get(n, "bumper"), ins={}, outs={}))
            nodes.setdefault(n, new)[side][port] = name
            legs.append((n, port))
            sub = nodes[n].get("sub")
            refs.append(("sw", n.rstrip("AB")) if switch else ("helix", "H") if sub == "helix" else
                        ("open" if sub == "open" else "bumper", None))
        strands[name] = dict(src=legs[0], dst=legs[1], cm=cm, main=name in main, edge=name)
        found.append(plan_tracks.Track(level=1, ends=tuple(refs), legs=legs, band=0, plan_ends=(a, b), cm=cm,
                                       loop=legs[0][0] == legs[1][0], main=name in main, row=0, strands=[name],
                                       trial=[name], name=name))
    rails = {n: 1 for n, d in nodes.items() if d["kind"] == "switch"} | (rails or {})
    band = dict(nodes=nodes, strands=strands, R=dict(srow={}))
    return Drawn([("Main level", band, {})], {}, found, {"Main level": 1}, {0: rails})
