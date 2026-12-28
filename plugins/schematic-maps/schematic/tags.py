"""Helix tags: which helix track gets which tag, and on which side of its coil the tag stands.

    "helix_tags": ["Outer", "Inner"]                            # Outer is H1, Inner is H2
    "helix_tags": {"Outer": "H2"}                               # Outer is H2, the others take the tags left over
    "helix_tag_side": "above"                                   # every tag; or "below", or "beside" (as without the key)
    "helix_tag_side": {"Upper": "above", "H2": "below"}         # by band (the first word of its title) or by tag
    "helix_tag_side": {"Upper": {"H1": "above"}}                # by tag on one band

Both are layer 3 preferences for the whole sheet: any input may give them, and two inputs may not disagree. Without
either, a sheet's tags are H1, H2, ... in the order of the names drawn (core.helix_order), each beside its coil.

A tag is written on its track end in the graph (TAG) before any layout and its side (SIDE) once the band's title is
known, so the levels' bands, a folded row and a detail sheet all show what the sheet shows, and the drawing, the label
placer and the label check see the tag where it is. The side is as the reader sees it, also on a band turned end for end.
What cannot be had stops, naming the track, tag or band; a tag that lands on something is drawn and is a label fault.
"""
from .core import SchematicError, helix_order, tidy

TAG, SIDE = "helix_tag", "helix_tag_side"       # a helix end's keys in the graph and the band
TAGS_KEY, SIDE_KEY = "helix_tags", "helix_tag_side"
LOST = "_lost_helix_tags"                       # an input's options: {band key: tags} on pieces that were not drawn
SIDES = ("beside", "above", "below")


def text(v):
    return isinstance(v, str) and bool(v.strip())


def check_shape(key, value, name):
    """Stop on a value of the wrong shape, given by input `name`."""
    if key == TAGS_KEY:
        entries = list(value.items()) if isinstance(value, dict) else [(v, "H1") for v in value] \
            if isinstance(value, list) else None
        if entries is None:
            raise SchematicError(f"{name}: helix_tags is a list of helix track names in tag order, or an object of track "
                                 f"name to tag, not {value!r}")
        for track, tag in entries:
            if not text(track):
                raise SchematicError(f"{name}: helix_tags names helix tracks, not {track!r}")
            if not text(tag):
                raise SchematicError(f"{name}: helix_tags gives {track} the tag {tag!r}; a tag is a non-empty text such as "
                                     '"H1"')
        if isinstance(value, list):
            twice = sorted({t for t in value if value.count(t) > 1})
            if twice:
                raise SchematicError(f"{name}: helix_tags lists {', '.join(twice)} twice")
        return
    words = f"one of {', '.join(SIDES)}"
    if isinstance(value, dict):
        for k, side in value.items():
            for tag, s in side.items() if isinstance(side, dict) else [(None, side)]:
                if not isinstance(s, str) or s not in SIDES:
                    raise SchematicError(f"{name}: helix_tag_side for {k if tag is None else f'{tag} on {k}'} must be {words}"
                                         + (", or an object of tag to side" if tag is None else "") + f", not {s!r}")
    elif not isinstance(value, str) or value not in SIDES:
        raise SchematicError(f"{name}: helix_tag_side must be {words}, or an object by band or tag, not {value!r}")


def without_notes(sides):
    """A `helix_tag_side` value without its notes (keys starting with _), at the top and on a band, and without a band
    that is left with nothing."""
    if not isinstance(sides, dict):
        return sides
    out = {k: without_notes(v) for k, v in sides.items() if not k.startswith("_")}
    return {k: v for k, v in out.items() if v != {}}


def merged(key, optlist, names):
    """The sheet's value of preference `key`, every input's put together and given to every input; None when none has it.
    A band's {tag: side} objects are put together too, so two inputs may each name a tag of one band."""
    whole, where = None, None
    for o, name in zip(optlist, names):
        got = o.get(key)
        if key == SIDE_KEY and isinstance(got, dict):
            got = o[key] = without_notes(got)
        if got is None or got == {} or got == []:
            continue
        check_shape(key, got, name)
        if whole is None:
            whole, where = got, name
            continue
        if isinstance(whole, dict) and isinstance(got, dict):
            whole = dict(whole)
            for k, new in got.items():
                old = whole.get(k, new)
                if isinstance(old, dict) and isinstance(new, dict):
                    for tag in new:
                        if old.get(tag, new[tag]) != new[tag]:
                            raise SchematicError(f"{key} gives {tag} on {k} {old[tag]!r} in {where} and {new[tag]!r} in {name}")
                    new = dict(old, **new)
                elif old != new:
                    raise SchematicError(f"{key} gives {k} {old!r} in {where} and {new!r} in {name}")
                whole[k] = new
            where = f"{where} or {name}"
        elif whole != got:
            raise SchematicError(f"{key} is {whole!r} in {where} and {got!r} in {name}; one sheet has one")
    if whole:
        for o in optlist:
            o[key] = whole
    return whole or None


def ends(g):
    """{helix end node: names of its track} of a graph."""
    return {n: e["names"] for e in g["edges"] for n in (e["u"], e["v"]) if g["nodes"][n].get("sub") == "helix"}


def assign(prepared, optlist, names, tracks):
    """Before any layout: write each helix end's tag on it, when a sheet asks for tags or their side. `prepared` is each
    input's graph, `names` the inputs' names and `tracks` the sheet's helix tracks in their usual order."""
    given, sides = merged(TAGS_KEY, optlist, names), merged(SIDE_KEY, optlist, names)
    if not given and not sides:
        return
    style = optlist[-1].get("helix_style", "box")
    if given and style == "box":
        raise SchematicError(f"helix_tags gives {', '.join(given)} a tag, but helix_style box draws no tags; set helix_style to "
                             "coil, letters or arrow")
    if sides and style != "coil":
        raise SchematicError(f"helix_tag_side ({', '.join(sides) if isinstance(sides, dict) else sides}) is the side of a coil, "
                             f"but helix_style is {style}; set it to coil")
    drawn = lambda ns: " / ".join(tidy(ns))
    known = {}                              # a helix track as drawn -> every name that means it
    for g in prepared:
        for ns in ends(g).values():
            known.setdefault(drawn(ns), {drawn(ns)}).update([*ns, *tidy(ns)])
    if isinstance(given, list):
        given = {t: f"H{i + 1}" for i, t in enumerate(given)}
    out, by = {}, {}                        # track as drawn -> its tag, and the name the preference gives it
    for track, tag in (given or {}).items():
        tag, hits = tag.strip(), [k for k, all_ in known.items() if track in all_]
        if not hits:
            raise SchematicError(f"helix_tags names {track}, which is not a helix track (helix tracks: "
                                 f"{', '.join(sorted(k for k in known if k)) or 'none'})")
        for k in hits:
            if k in by:
                raise SchematicError(f"helix_tags names one helix track, {k}, twice: {by[k]} and {track}")
            out[k], by[k] = tag, track
        other = next((t for t, v in given.items() if t != track and v.strip() == tag), None)
        if other is not None:
            raise SchematicError(f"helix_tags gives {other} and {track} the same tag, {tag}")
    taken, i = set(out.values()), 0
    left = [next((k for k in known if t in known[k]), t) for t in tracks]
    for k in dict.fromkeys(left + helix_order(known, optlist[-1])):      # the others, in the usual order
        if k in out:
            continue
        i += 1
        while f"H{i}" in taken:
            i += 1
        out[k] = f"H{i}"
    for g in prepared:
        for n, ns in ends(g).items():
            g["nodes"][n][TAG] = out[drawn(ns)]


def on_band(g):
    """The tags of a graph or band, in order."""
    return sorted({d[TAG] for d in g["nodes"].values() if d.get(TAG)})


def place(band, key, opts):
    """Write on each helix end of a laid out band the side its tag stands on. `key` is the band's word in the
    preferences. The tag on this band counts before the tag, and the tag before the band."""
    sides = opts.get(SIDE_KEY)
    if not sides:
        return
    for d in band["nodes"].values():
        if not d.get(TAG):
            continue
        if isinstance(sides, str):
            d[SIDE] = sides
            continue
        whole = sides.get(key)
        mine = whole.get(d[TAG]) if isinstance(whole, dict) else None
        d[SIDE] = mine or sides.get(d[TAG]) or (whole if isinstance(whole, str) else None) or "beside"


def check_sides(per, optlist, key_of):
    """Once every band is laid out: stop when `helix_tag_side` names what the sheet does not have. `per` is each input's
    [(title, band, options)] and `key_of` the function that names a band in the preferences. A tag on a piece of track
    that was not drawn is known (its loss is in the log)."""
    sides = optlist[-1].get(SIDE_KEY)
    if not isinstance(sides, dict):
        return
    have = {}
    for title, band, _ in (b for bands in per for b in bands):
        have.setdefault(key_of(title), set()).update(on_band(band))
    for o in optlist:
        for key, lost in o.get(LOST, {}).items():
            have.setdefault(key, set()).update(lost)
    tags = set().union(*have.values())
    lists = f"(bands: {', '.join(sorted(have))}; tags: {', '.join(sorted(tags)) or 'none'})"
    for k, side in sides.items():
        if k in have and k in tags:
            raise SchematicError(f"helix_tag_side names {k}, which is a band and a helix tag; give the tag another name with "
                                 "helix_tags")
        if k not in have and (k not in tags or isinstance(side, dict)):
            raise SchematicError(f"helix_tag_side names {k}, which is not a band"
                                 + ("" if isinstance(side, dict) else " or a helix tag") + f" of the sheet {lists}")
        if k in have and not have[k]:
            raise SchematicError(f"helix_tag_side names {k}, a band with no helix tag on it {lists}")
        odd = sorted(set(side) - have[k]) if isinstance(side, dict) else ()
        if odd:
            raise SchematicError(f"helix_tag_side names {', '.join(odd)} on {k}, which has only {', '.join(sorted(have[k]))}")
