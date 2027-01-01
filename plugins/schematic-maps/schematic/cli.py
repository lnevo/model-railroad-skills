"""The `schematic` command: read a plan, a panel and the layer files; draw, check and fingerprint a sheet.

    python3 -m schematic plan EXPORT.xml OUT.json [--section +Name] [--parts parts.json] [--z-range LO HI]
    python3 -m schematic plan PLAN.any OUT.json [--section +Name] [--z-range LO HI] [--district-map MAP.json]
                             [--leave-out LAYER ...] [--largest]                          the .any alone, no export
    python3 -m schematic pieces EXPORT.xml [--px-per-cm X] [--json OUT.json]   every track piece by its geometry
    python3 -m schematic anyplan PLAN.any [--report] [--parts parts.json] [--cut Z --stubs GRAPH.json ...]   the .any read directly
    python3 -m schematic panel TABLES.xml OUT.json [--numbers numbers.csv] [--lengths lengths.csv]
    python3 -m schematic signals TABLES.xml GRAPH.json NAME OUT.json --data DIR [--numbers ..] [--lengths ..]
    python3 -m schematic propose GRAPH.json NAME OUT.json --data DIR --train-cm N [--ends WEST EAST]
                              the main line and the interlockings, to save in the plan overrides and correct
    python3 -m schematic tables GRAPH.json NAME OUT.xml --data DIR [--logic STORE.xml] [--cats-bindings OUT.json]
                              the JMRI tables and panel: blocks, turnouts, sensors, signal heads and masts
    python3 -m schematic draw OUT.svg --data DIR GRAPH.json:NAME [GRAPH.json:NAME ...] [--no-preferences]
    python3 -m schematic detail OUT --data DIR GRAPH.json:NAME ... [--station NAME ...] [--switches N ... --name TITLE]
    python3 -m schematic cats OUT.xml --data DIR GRAPH.json:NAME ... [--band TITLE ...] [--bindings FILE.json]
                              [--templates-from PANEL.xml]               a CATS Designer panel
    python3 -m schematic le OUT.xml --data DIR GRAPH.json:NAME ... [--names NAMES.json] [--panel NAME]  a Layout Editor panel
                              [--fit WIDTHxHEIGHT]
    python3 -m schematic report --data DIR GRAPH.json:NAME ...          rule checks and drawing faults
    python3 -m schematic fingerprint OUT.json --data DIR GRAPH.json:NAME ...
    python3 -m schematic check DRAWING.svg [--list]                     label faults in a finished SVG
"""
import argparse
import json
import re
import sys
from pathlib import Path

from . import (any_graph, anyplan, cats, detail, le, fingerprint, label_check, layers, like, panel_reader, pieces, plan_reader, propose,
               report, sheet, signal_reader, tables)
from .cats_templates import signal_templates
from .core import SchematicError
from .plan_reader import PlanError


def inputs(items):
    out = []
    for item in items:
        graph, _, name = item.rpartition(":")
        if not graph:
            raise SchematicError(f"{item}: write each input as GRAPH.json:NAME, NAME being the stem of its layer files")
        out.append((graph, name))
    return out


def csv_args(a):
    numbers = panel_reader.load_numbers(a.numbers) if a.numbers else None
    lengths = panel_reader.load_lengths(a.lengths) if a.lengths else None
    return numbers, lengths


def build(a):
    return sheet.build(inputs(a.inputs), a.data, preferences=not a.no_preferences, hints=a.with_hints)


def _say(log):
    """Print `log`, and a warning for each piece of the plan that could not be drawn."""
    print("\n".join(log))
    for line in log:
        if ": not drawn, " in line:
            print(f"warning: {line}", file=sys.stderr)


def run(argv=None):
    ap = argparse.ArgumentParser(prog="schematic", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="AnyRail's JMRI export, or the .any plan itself, to a track graph")
    p.add_argument("export", help="the JMRI export (XML), or the plan file (.any)")
    p.add_argument("out")
    p.add_argument("--section", help='"+Name" keeps only sections named Name; "Name" leaves them out')
    p.add_argument("--parts", help="plan parts JSON, for switch numbers T<n> and heights")
    p.add_argument("--z-range", nargs=2, type=float, metavar=("LO", "HI"), help="use only parts in this height range")
    p.add_argument("--main-section", default="Mainline", help="section name that marks main track")
    p.add_argument("--district-map", metavar="JSON", help=".any only: layer pattern to district name")
    p.add_argument("--leave-out", action="append", default=[], metavar="LAYER",
                   help=".any only: leave out the track on layers matching this (wildcards; repeat)")
    p.add_argument("--largest", action="store_true", help=".any only: keep only the largest connected piece")
    p.add_argument("--like", metavar="OLD.json",
                   help=".any only: keep the node keys, edge ids, directions and order of this earlier graph")

    p = sub.add_parser("pieces", help="every track piece in AnyRail's JMRI export, told by its geometry")
    p.add_argument("export")
    p.add_argument("--px-per-cm", type=float, default=plan_reader.PX_PER_CM,
                   help=f"the export's scale (default {plan_reader.PX_PER_CM:.4f}, AnyRail's 12 px per inch)")
    p.add_argument("--json", metavar="OUT", help="also write every piece, with its measures, to this JSON file")

    p = sub.add_parser("anyplan", help="an AnyRail .any plan read directly: report, parts list, level cut stubs")
    p.add_argument("plan", help="the AnyRail .any file")
    p.add_argument("--parts", help="write the parts list `plan --parts` reads (JSON) here")
    p.add_argument("--leave-out", action="append", default=[], metavar="LAYER",
                   help="leave out the track on layers matching this, in the report and the stubs (repeat)")
    p.add_argument("--report", action="store_true", help="print levels, track ends, grades and likely faults")
    p.add_argument("--cut", type=float, metavar="Z",
                   help="the height (cm) that parts two levels' graphs; with --stubs, give each the track up to it")
    p.add_argument("--stubs", nargs="+", metavar="GRAPH",
                   help="plan graphs (`plan` output) to give a stub up to the --cut height, in place")

    p = sub.add_parser("panel", help="a Layout Editor panel to a track graph")
    p.add_argument("tables")
    p.add_argument("out")
    p.add_argument("--numbers")
    p.add_argument("--lengths")
    p.add_argument("--panel")

    p = sub.add_parser("signals", help="masts on the panel, as layer 1 signals")
    p.add_argument("tables")
    p.add_argument("graph")
    p.add_argument("name", help="stem of the plan overrides file in --data")
    p.add_argument("out")
    p.add_argument("--data", required=True)
    p.add_argument("--numbers")
    p.add_argument("--lengths")
    p.add_argument("--panel")

    p = sub.add_parser("propose", help="the main line and the interlockings, proposed from the plan")
    p.add_argument("graph")
    p.add_argument("name", help="stem of the plan overrides file in --data")
    p.add_argument("out")
    p.add_argument("--data", required=True)
    p.add_argument("--train-cm", type=float, required=True, metavar="N", help="the longest train, in cm of the plan")
    p.add_argument("--ends", nargs=2, metavar=("WEST", "EAST"),
                   help="the main line's two ends, a switch or a track end each, where the plan marks no main track")

    p = sub.add_parser("tables", help="the JMRI tables and panel of a plan: blocks, turnouts, sensors, signal heads and masts")
    p.add_argument("graph")
    p.add_argument("name", help="stem of the plan overrides file in --data, which holds the owner's facts")
    p.add_argument("out")
    p.add_argument("--data", required=True)
    p.add_argument("--logic", metavar="STORE.xml",
                   help="a file JMRI stored after discovering Signal Mast Logic: its logic is put in the tables "
                        "(not when the plan overrides have signal_logic cats)")
    p.add_argument("--cats-bindings", metavar="OUT.json",
                   help="also write the bindings of a CATS panel to the same devices, for `cats --bindings`")

    for name, helptext in (("draw", "draw the sheet"), ("report", "rule checks and drawing faults"),
                           ("fingerprint", "the grid as JSON, for golden tests")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("out" if name != "report" else "--out", nargs=None if name != "report" else "?")
        p.add_argument("--data", required=True)
        p.add_argument("inputs", nargs="+", metavar="GRAPH.json:NAME")
        p.add_argument("--no-preferences", action="store_true", help="draw from layers 1 and 2 only")
        p.add_argument("--with-hints", action="store_true", help="comparison runs only: also read NAME.hints.json")

    p = sub.add_parser("detail", help="station detail sheets, cut from the solved overall sheet")
    p.add_argument("out", help="an SVG file for one sheet, or a folder for several")
    p.add_argument("--data", required=True)
    p.add_argument("inputs", nargs="+", metavar="GRAPH.json:NAME")
    p.add_argument("--station", action="append", help="a station of the `stations` preference (repeat for several; default all)")
    p.add_argument("--switches", nargs="+", help="a group of switch numbers to draw as one sheet, with --name")
    p.add_argument("--name", help="the title of a --switches group")
    p.add_argument("--no-preferences", action="store_true", help="draw from layers 1 and 2 only")
    p.add_argument("--with-hints", action="store_true", help="comparison runs only: also read NAME.hints.json")

    p = sub.add_parser("cats", help="a CATS Designer panel (XML) from the solved bands")
    p.add_argument("out")
    p.add_argument("--data", required=True)
    p.add_argument("inputs", nargs="+", metavar="GRAPH.json:NAME")
    p.add_argument("--band", action="append", help="draw only bands whose title starts with this (repeat; default all)")
    p.add_argument("--discipline", default="CTC", choices=cats.DISCIPLINES, help="the blocks' CATS discipline (default CTC)")
    p.add_argument("--bindings", help="JSON: switch routes, block sensors and names, masts (see docs/reference.md)")
    p.add_argument("--templates-from", help="a CATS panel whose SIGNALTEMPLATE and JMRINAME elements are copied in "
                        "(default: the plugin's own templates)")
    p.add_argument("--cells-per-unit", type=int,
                   help="CATS cells per schematic grid unit, 1 or an even number: 2 (default) leaves a free row under "
                        "each track for its name; 1 is half the size each way, with names placed on the track, to fit "
                        "a smaller screen "
                        "(preference cats_cells_per_unit)")
    p.add_argument("--window", metavar="WIDTHxHEIGHT",
                   help="the window CATS opens the panel in, in pixels (default: CATS's own); CATS has no zoom "
                        "(preference cats_window, which also trims level columns to the window and checks the fit, as --fit does)")
    p.add_argument("--helix-blocks", choices=cats.HELIX_BLOCKS,
                   help="a helix track drawn on two bands: one block (default), or a block on each band "
                        "(preference cats_helix_blocks)")
    p.add_argument("--fit", metavar="COLSxROWS",
                   help="take out level columns past this many, then fail if the panel still shows more cells than this "
                        "(CATS draws 30 pixel cells: 1900x1200 is 63x36; preference cats_window)")
    p.add_argument("--no-preferences", action="store_true", help="draw from layers 1 and 2 only")
    p.add_argument("--with-hints", action="store_true", help="comparison runs only: also read NAME.hints.json")

    p = sub.add_parser("le", help="a JMRI Layout Editor panel (a <LayoutEditor> element) from the solved bands")
    p.add_argument("out")
    p.add_argument("--data", required=True)
    p.add_argument("inputs", nargs="+", metavar="GRAPH.json:NAME")
    p.add_argument("--band", action="append", help="draw only bands whose title starts with this (repeat; default all)")
    p.add_argument("--names", help="JSON: turnout, OS block, normal leg and block names by band key (see le.py)")
    p.add_argument("--panel", default="Layout (generated)", help="the panel's name")
    p.add_argument("--cell", type=float, default=le.CELL, help=f"pixels per grid column (default {le.CELL})")
    p.add_argument("--row", type=float, default=le.ROW, help=f"pixels per grid row (default {le.ROW})")
    p.add_argument("--fit", metavar="WIDTHxHEIGHT",
                   help="the window, in pixels, the panel must open in at 100%% zoom: the grid shrinks until the panel "
                        "and Layout Editor's frame fit (label fonts keep their size)")
    p.add_argument("--no-preferences", action="store_true", help="draw from layers 1 and 2 only")
    p.add_argument("--with-hints", action="store_true", help="comparison runs only: also read NAME.hints.json")

    p = sub.add_parser("check", help="label faults in a finished SVG")
    p.add_argument("svg")
    p.add_argument("--list", action="store_true")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "plan":
            z_range = tuple(a.z_range) if a.z_range else None
            if Path(a.export).suffix.lower() == ".any":
                if a.parts:
                    raise SchematicError("--parts goes with an XML export; a .any file holds its own parts")
                dm = any_graph.read_district_map(a.district_map) if a.district_map else None
                old = None
                if a.like:          # read before anything is written: it may be the output file itself
                    try:
                        old = json.loads(Path(a.like).read_text())
                    except (OSError, ValueError) as e:
                        raise SchematicError(f"{a.like}: cannot read the graph ({e})") from None
                g = any_graph.read(a.export, a.section, z_range, a.main_section, dm, a.leave_out, a.largest)
                if old is not None:
                    g["notes"] += like.apply(g, old, a.like)
            else:
                if a.district_map or a.leave_out or a.largest or a.like:
                    raise SchematicError("--district-map, --leave-out, --largest and --like go with a .any plan, not an export")
                parts = json.load(open(a.parts)) if a.parts else None
                g = plan_reader.read(a.export, a.section, parts, z_range, a.main_section)
            json.dump(g, open(a.out, "w"), indent=1)
            print("\n".join(g["notes"]))
            for c in g.get("cuts", []):
                print(f"warning: track cut at {c['part']}: {c['reason']}", file=sys.stderr)
            for j in g.get("joins", []):
                print(f"warning: joined track ends {j['gap_cm']} cm apart that face each other, near x {j['xy'][0]}, "
                      f"y {j['xy'][1]} in the export", file=sys.stderr)
            for p in g.get("dropped", []):
                why = "cut off by the section filter" if a.section else "outside the heights"
                print(f"warning: left out: piece of {p['switches']} switches, {why}", file=sys.stderr)
            for p in g.get("left_out", []):
                print(f"warning: left out: a piece with no switches, {p['cm']} cm of track", file=sys.stderr)
        elif a.cmd == "pieces":
            res = pieces.read(a.export, a.px_per_cm)
            if a.json:
                try:
                    Path(a.json).write_text(json.dumps(res, indent=1))
                except OSError as e:
                    raise SchematicError(f"{a.json}: cannot write the pieces ({e.strerror})") from None
            print("\n".join(pieces.report(res)))
        elif a.cmd == "anyplan":
            if (a.cut is None) != (not a.stubs):
                raise SchematicError("--cut and --stubs go together")
            plan = anyplan.read(a.plan)
            if a.leave_out:
                if a.parts:
                    raise SchematicError("--parts writes every part; it does not take --leave-out")
                plan = anyplan.leave_out(plan, a.leave_out)
            graphs = {}
            for g in a.stubs or ():                 # every graph read and given its stubs before any file is written
                try:
                    graphs[g] = json.loads(Path(g).read_text())
                except (OSError, ValueError) as e:  # ValueError: a graph that is not JSON
                    raise SchematicError(f"{g}: cannot read the graph ({e})") from None
            if graphs:
                for g, graph in graphs.items():
                    anyplan.check_graph(graph, g)
                anyplan.stub_graphs(plan, a.cut, list(graphs.values()))
            outputs = [(a.parts, json.dumps(anyplan.parts_list(plan), separators=(",", ":")), f"{len(plan)} parts")] \
                if a.parts else []
            outputs += [(g, json.dumps(graph, indent=1), f"stubs up to {a.cut} cm") for g, graph in graphs.items()]
            for path in {Path(f).parent for f, _, _ in outputs}:       # every folder checked before any file is written
                if not path.is_dir():
                    raise SchematicError(f"{path}: no such folder; nothing written")
            for f, text, what in outputs:
                try:
                    Path(f).write_text(text)
                except OSError as e:
                    raise SchematicError(f"{f}: cannot write it ({e.strerror}); files before it in the list were "
                                         "written") from None
                print(f"wrote {f}: {what}")
            if a.report or not (a.parts or a.stubs):
                print("\n".join(anyplan.report(plan)))
        elif a.cmd == "panel":
            numbers, lengths = csv_args(a)
            g = panel_reader.read(a.tables, numbers, lengths, a.panel)
            json.dump(g, open(a.out, "w"), indent=1)
            print(len(g["nodes"]), "nodes", len(g["edges"]), "edges")
        elif a.cmd == "signals":
            numbers, lengths = csv_args(a)
            ov = layers.load(a.name, a.data, preferences=False)
            res = signal_reader.read(a.tables, json.load(open(a.graph)), ov, numbers, lengths, a.panel)
            signal_reader.write(a.out, res)
            kinds = {}
            for r in res["signals"]:
                kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
            print(len(res["signals"]), "masts placed", kinds, "|", len(res["unplaced"]), "problems")
            for x in res["unplaced"]:
                print("  ", x)
        elif a.cmd == "propose":
            got = propose.propose(a.graph, sheet.options(a.name, a.data, preferences=False), a.train_cm, a.ends or ())
            Path(a.out).write_text(json.dumps({"_layer": 1, "main_route": got.main_route,
                                               "interlockings": got.interlockings}, indent=1) + "\n")
            print("\n".join(got.log))
        elif a.cmd == "tables":
            _say(tables.write(a.graph, a.name, a.data, a.out, a.logic, a.cats_bindings))
        elif a.cmd == "draw":
            s = build(a)
            s.write(a.out)
            _say(s.log)
            faults, text = label_check.report(a.out)
            print(text)
        elif a.cmd == "detail":
            s = build(a)
            picks = detail.selections([o for _, _, o in s.bands], a.station, a.switches, a.name)
            out = Path(a.out)
            folder = a.out.endswith("/") or out.is_dir() or out.suffix.lower() != ".svg"
            if not folder and len(picks) > 1:
                raise SchematicError(f"{len(picks)} sheets cannot go in one file; give a folder (a path without .svg, or ending in /)")
            slugs = [re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") for name, _ in picks]
            if folder and (not all(slugs) or len(set(slugs)) < len(slugs)):
                raise SchematicError("station names " + ", ".join(n for n, _ in picks) + " do not make distinct file names")
            for (name, members, svg), slug in zip(detail.sheets(s.bands, picks), slugs):
                target = out / f"{slug}.svg" if folder else out
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(svg)
                faults, text = label_check.report(str(target))
                print(f"{name}: switches {', '.join(members)} -> {target}\n{text}")
        elif a.cmd == "cats":
            s = build(a)
            bands = [b for b in s.bands if not a.band or any(b[0].startswith(w) for w in a.band)]
            if not bands:
                raise SchematicError("no band title starts with " + ", ".join(a.band))
            bindings = None
            if a.bindings:
                try:
                    with open(a.bindings, encoding="utf-8") as f:
                        bindings = json.load(f)
                except (OSError, ValueError) as e:
                    raise SchematicError(f"{a.bindings}: cannot read the bindings ({e})") from None
            header = cats.header_from(a.templates_from) if a.templates_from else ()
            o = cats.options(s.opts, bands)
            given = (("--cells-per-unit", a.cells_per_unit, "cats_cells_per_unit"),
                     ("--helix-blocks", a.helix_blocks, "cats_helix_blocks"),
                     ("--window", a.window, "cats_window"), ("--fit", a.fit, "cats_window"))
            both = [f"{opt} and {pref}" for opt, v, pref in given
                    if v is not None and (s.opts or {}).get(pref) is not None]
            if both:
                raise SchematicError(f"{', '.join(both)} are both set (option and page preference); use one")
            scale = a.cells_per_unit if a.cells_per_unit is not None else o["scale"]
            helix = a.helix_blocks if a.helix_blocks is not None else o["helix_blocks"]
            window = cats.parse_window(a.window) if a.window else o["window"]
            fit = cats.parse_fit(a.fit) if a.fit else o["fit"]
            if fit and min(fit) < 1:        # a window too small for one cell: say so, not a bad fit for faults
                raise SchematicError(f"cats_window {o['window'][0]} x {o['window'][1]} px leaves {fit[0]} x {fit[1]} "
                                     f"cells inside CATS's frame; it must hold at least one {cats.GRID_PX} px cell "
                                     "each way")
            cats.check_gaps(scale, o["band_gap"], o["title_gap"],
                            ("cats_band_gap", "cats_title_gap",
                             "--cells-per-unit" if a.cells_per_unit is not None else "cats_cells_per_unit"))
            pnl = cats.panel(bands, scale=scale, bindings=bindings, helix_blocks=helix, band_gap=o["band_gap"],
                             title_gap=o["title_gap"],
                             max_cols=fit and fit[0])
            found = cats.faults(pnl, fit)
            print(f"desk faults: {len(found)}" + "".join(f"\n  {x}" for x in found))
            if found:
                raise SchematicError(f"the desk has {len(found)} fault(s), listed above; nothing written")
            if fit:
                cats.check_fit(pnl, *fit)
            if not a.templates_from:
                header = signal_templates({s["template"] for s in pnl.signals.values()}, pnl.signal_logic)
            cats.write(pnl, a.out, a.discipline, header, window)
            cols, rows = cats.shown(pnl)
            print(", ".join(t for t, _, _ in bands) + ": " + cats.summary(pnl) +
                  f"; shows {cols} x {rows} cells" + (f" (fit {fit[0]} x {fit[1]})" if fit else ""))
            print("\n".join(pnl.log))
        elif a.cmd == "le":
            s = build(a)
            bands = [b for b in s.bands if not a.band or any(b[0].startswith(w) for w in a.band)]
            if not bands:
                raise SchematicError("no band title starts with " + ", ".join(a.band))
            names = None
            if a.names:
                try:
                    with open(a.names, encoding="utf-8") as f:
                        names = json.load(f)
                except (OSError, ValueError) as e:
                    raise SchematicError(f"{a.names}: cannot read the names ({e})") from None
                if not isinstance(names, dict):
                    raise SchematicError(f"{a.names}: the names must be an object by band key")
                le.check_names(s.bands, names)          # against every band, so --band can draw part of a full file
                drawn = {le.band_key(t) for t, _, _ in bands}
                names = {k: v for k, v in names.items() if k in drawn}
            fit = cats.parse_size(a.fit, "--fit", "WIDTHxHEIGHT in pixels", "1900x1140") if a.fit else None
            pnl = le.panel(bands, names, a.cell, a.row, page=s.opts, fit=fit)
            le.write(pnl, a.out, a.panel)
            print(", ".join(t for t, _, _ in bands) + ": " + le.summary(pnl))
            print("\n".join(pnl.log))
        elif a.cmd == "report":
            print(report.text(report.run(build(a))))
        elif a.cmd == "fingerprint":
            json.dump(fingerprint.of(build(a)), open(a.out, "w"), indent=1, sort_keys=True)
        elif a.cmd == "check":
            faults, text = label_check.report(a.svg, a.list)
            print(text)
            return 1 if faults else 0
    except (SchematicError, PlanError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0
