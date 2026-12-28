"""`plan PLAN.any --like OLD.json`: write a new graph the way an earlier graph of the same plan is written, so that
what depends on the writing (the solved layout, Layout Editor idents, desk cells) stays.

Junctions are matched by place and height, tracks by the junctions and legs they run between, track ends by the
leg they hang off. What is matched keeps the old graph's node key, edge id and direction, and its turn in the
order of nodes and edges; what is new comes after it. Everything else, lengths and positions too, is the plan's."""
import math

from .edits import HEIGHT_CM, PLACE_CM
from .plan_reader import PX_PER_CM, PlanError

STUB = "CUT:"           # anyplan --cut --stubs names the track ends it adds so
TURNED = {"A": "C", "C": "A", "B": "D", "D": "B"}       # a double crossover seen the other way round


def _check(old, name):
    ok = (isinstance(old, dict) and isinstance(old.get("nodes"), dict) and isinstance(old.get("edges"), list)
          and all(isinstance(d, dict) and "kind" in d for d in old["nodes"].values()))
    if ok:
        ok = all(isinstance(e, dict) and all(k in e for k in ("u", "up", "v", "vp", "id"))
                 and e["u"] in old["nodes"] and e["v"] in old["nodes"] for e in old["edges"])
    ok = ok and all(isinstance(d.get("xy"), list) and len(d["xy"]) == 2
                    for d in old["nodes"].values() if d["kind"] != "end")
    if not ok:
        raise PlanError(f"{name} is not a plan graph (`schematic plan` output)")


def _junctions(g):
    return {n: d for n, d in g["nodes"].items() if d["kind"] != "end"}


def _match(new, old, name):
    """{new junction key: old junction key}, one for one; a junction that could be either of two stops."""
    reach = PLACE_CM * PX_PER_CM
    found = {}
    for o, was in _junctions(old).items():
        hits = [n for n, d in _junctions(new).items()
                if d["kind"] == was["kind"] and math.dist(d["xy"], was["xy"]) <= reach
                and (was.get("z") is None or d.get("z") is None or abs(d["z"] - was["z"]) <= HEIGHT_CM + 1e-9)]
        if len(hits) > 1:
            raise PlanError(f"{name}: junction {o} lies within {PLACE_CM:g} cm of {len(hits)} junctions of the plan "
                            f"({', '.join(sorted(hits))}), so it cannot be matched")
        if hits:
            if hits[0] in found:
                raise PlanError(f"{name}: junctions {found[hits[0]]} and {o} both lie within {PLACE_CM:g} cm of "
                                f"{hits[0]} of the plan, so it cannot be matched")
            found[hits[0]] = o
    if _junctions(old) and not found:
        raise PlanError(f"{name}: no junction lies where one of the plan does; is it the same plan, drawn at "
                        f"{PX_PER_CM:.4f} px per cm?")
    return found


def _turn_dx(g, old, found):
    """A double crossover's legs may be lettered from either end: letter them as the old graph does."""
    for n, o in found.items():
        d, was = g["nodes"][n], old["nodes"][o]
        if d["kind"] != "dx" or not was.get("dirs"):
            continue
        fit = lambda turn: sum(a * b for k in "ABCD" for a, b in zip(d["dirs"][turn.get(k, k)], was["dirs"][k]))  # noqa: E731
        if fit(TURNED) > fit({}):
            d["dirs"] = {k: d["dirs"][TURNED[k]] for k in "ABCD"}
            for e in g["edges"]:
                for node, port in (("u", "up"), ("v", "vp")):
                    if e[node] == n:
                        e[port] = TURNED[e[port]]


def apply(g, old, name="the old graph"):
    """Rewrite graph `g` like `old`; returns the notes. Where `old` holds cut stubs, g["like"] keeps what
    anyplan.add_cut_stubs needs to add them as `old` had them."""
    _check(old, name)
    found = _match(g, old, name)
    _turn_dx(g, old, found)
    inv = {o: n for n, o in found.items()}
    at = {}
    for e in g["edges"]:
        at[(e["u"], e["up"])] = (e, (e["v"], e["vp"]), False)
        at[(e["v"], e["vp"])] = (e, (e["u"], e["up"]), True)

    ends, ids, stubs, lost = {}, {}, [], []         # new end key -> old; new edge (by identity) -> old id
    for was in old["edges"]:
        sides = [(was["u"], was["up"]), (was["v"], was["vp"])]
        cut = [k for k, (n, _) in enumerate(sides) if old["nodes"][n]["kind"] == "end" and n.startswith(STUB)]
        if cut:
            end, (node, port) = sides[cut[0]][0], sides[1 - cut[0]]
            if node in inv:
                stubs.append(dict(node=node, port=port, end=end, id=was["id"], end_is_u=cut[0] == 0))
            else:
                lost.append(f"the cut stub of {node} leg {port}")
            continue
        first = next((k for k, (n, _) in enumerate(sides) if n in inv), None)
        hit = at.get((inv[sides[first][0]], sides[first][1])) if first is not None else None
        if hit:
            e, (far, fport), back = hit
            n, port = sides[1 - first]
            is_end = old["nodes"][n]["kind"] == "end"
            if is_end if g["nodes"][far]["kind"] == "end" else (inv.get(n), port) == (far, fport):
                if back != (first == 1):        # written from the other end: turn it round
                    e.update(u=e["v"], up=e["vp"], v=e["u"], vp=e["up"], names=e["names"][::-1])
                    for key in ((e["u"], e["up"]), (e["v"], e["vp"])):
                        at.pop(key, None)
                if is_end:
                    ends[far] = n
                ids[id(e)] = was["id"]
                continue
        lost.append(f"track {was['id']} from {sides[0][0]} leg {sides[0][1]} to {sides[1][0]} leg {sides[1][1]}")

    rename = {**found, **ends}
    reserved = set(rename.values()) | {s["end"] for s in stubs}
    for n in g["nodes"]:
        if n not in rename and n in reserved:
            key = n + "n"
            while key in reserved or key in g["nodes"]:
                key += "n"
            rename[n] = key
    nodes = {rename.get(n, n): d for n, d in g["nodes"].items()}
    for e in g["edges"]:
        e["u"], e["v"] = rename.get(e["u"], e["u"]), rename.get(e["v"], e["v"])

    spare = 1 + max((int(i[1:]) for i in [x["id"] for x in old["edges"]] if str(i)[1:].isdigit()), default=-1)
    new_edges = []
    for e in g["edges"]:
        if id(e) in ids:
            e["id"] = ids[id(e)]
        else:
            e["id"], spare = f"e{spare}", spare + 1
            new_edges.append(e)
    added = [n for n in nodes if n not in old["nodes"]]
    g["nodes"] = nodes
    order(g, list(old["nodes"]), [x["id"] for x in old["edges"]])
    if stubs:
        g["like"] = dict(nodes=list(old["nodes"]), edges=[x["id"] for x in old["edges"]], stubs=stubs)

    notes = [f"like {name}: {len(found)} junctions, {len(ids)} tracks keep their key, id, direction and order"]
    notes += [f"like {name}: no longer in the plan as it was: {what}" for what in
              [f"junction {o}" for o in _junctions(old) if o not in inv] + lost]
    notes += [f"like {name}: new: node {n}" for n in added]
    notes += [f"like {name}: new: track {e['id']} from {e['u']} leg {e['up']} to {e['v']} leg {e['vp']}" for e in new_edges]
    return notes


def order(g, nodes, edges):
    """Put g's nodes and edges in the order of the keys `nodes` and the ids `edges`; what neither names comes after,
    as it was."""
    at = {n: i for i, n in enumerate(nodes)}
    g["nodes"] = dict(sorted(g["nodes"].items(), key=lambda kv: at.get(kv[0], len(at))))
    turn = {e: i for i, e in enumerate(edges)}
    g["edges"].sort(key=lambda e: turn.get(e["id"], len(turn)))
