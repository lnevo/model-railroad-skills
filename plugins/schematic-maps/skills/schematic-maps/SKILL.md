---
name: schematic-maps
description: Draws a model railroad's track as a clean schematic diagram with the schematic command, from the track plan's AnyRail JMRI export and, for signals, a JMRI Layout Editor panel. It makes one band per level, joins levels with lettered connectors, keeps the main line level through every switch, steps yard ladders diagonally, draws loops and helix tracks, places switch numbers, track names and signal masts so nothing overlaps, and checks the result. Use when someone wants a schematic, track diagram or system map of their layout, asks to turn a plan into a diagram, to add signals from a panel, to fix a crossing or overlapping label, or to compare a drawing against a saved one. Not for editing the Layout Editor panel itself.
---

# Schematic maps from a track plan

The reader gets one sheet: a band for each level of the railroad, the main line straight through every switch, yard ladders stepping down in a diagonal with their tracks level, loops, helix tracks, lettered connectors where a track climbs between levels, and signal masts drawn the way a physical characteristics book shows them. Nothing crosses and no label sits on track. They keep the plan and one small file of facts about the railroad; the command does the layout.

## What goes in

| Input | What it holds | Who writes it |
|-------|---------------|---------------|
| Plan graph | Switches, track ends and runs with lengths, read from the plan's JMRI export (`plan` command) | The command |
| Plan overrides, `NAME.plan_overrides.json` | Facts the plan does not hold: switch numbers, switches that were not built or were added, track names, which tracks are main, helix tracks, level heights | The reader and the agent together |
| Signals, `NAME.signals.json` | Masts, found on a Layout Editor panel (`signals` command): each mast's run, the switch it heads for, how far from it, its direction and heads, and on a loop (a run with both ends at one switch) its `leg`, the switch leg its half leaves from (required there; the fields are in `schematic/signal_reader.py`) | The command, never by hand |
| Preferences, `NAME.preferences.json` | The reader's look for one sheet: titles, band order, lengths chosen for looks | The reader (optional) |

Each kind may instead be one file for every input, `DIR/<kind>.json` with `"_sections": true` and one section per input name (`{"_sections": true, "staging": {...}, "main": {...}}`). Keep an input in one place: its own `NAME.<kind>.json` and a section for it in the combined file at once stops the run. With combined signals, put the `signals` command's output into the input's section.

With no preferences file the sheet is still correct. Preferences only move, stretch or mirror what the rules placed.

## Run it

Put the layer files in one folder (`--data`). `<plugin>` is the folder two above this file; `<plugin>/bin/schematic` runs `python3 -m schematic`.

1. **Read the plan.** `schematic plan export.xml graph.json` (add `--parts parts.json` for plan part numbers and heights, `--section +Name` to keep one group of sections). Read the notes it prints: how many junctions matched, how many pairs of track ends were joined.
2. **Write the overrides.** Start with `relabel` (plan part numbers to the railroad's switch numbers, or `places`, below), then `remove`, `switch`, `crossover`, `move`, `name`, `end`, in that order of need. Every switch you add or move needs `hand` ("R" or "L") and `source` (`le_panel`, `owner` or `plan`). The command stops with the switch's number if either is missing; it never tries both hands. A route or an edit names a junction by its label, its plan part number, its part id in the graph (for a junction the reader could not number, such as `TO_3W33789-1`, the first half of a three-way), `label@track` (`35@East Lead`: the junction labelled 35 that the track named East Lead leaves), or `label@label` (`23@1`: the junction labelled 23 that a track joins to the junction labelled 1, for a half no named track leaves yet; the part after @ is a track name or a label, never a part number, and a reference that reads both ways with two answers stops), so the halves of a crossover that share one number need no part number. Add `main_route`, `levels` and `helix` once the track is right. Where two tracks join the same two switches (a passing siding, a double crossover), an edit that names the pair (`on` of `switch` and of a crossover side, `onto` of `move`, a `name` entry) stops and asks for the leg: give `"port": "C"` beside `on`, a third item in `onto` (`["3", "4", "C"]`), or a fourth in a `name` entry (`["2", "6", "Passing", "C"]`); it never takes the longer.
   - **Number switches by place when the plan will be saved again.** AnyRail renumbers its parts on every save, so a `map` of `T` numbers breaks. Use `{"op": "relabel", "places": [{"cm": [260, 300], "label": "2"}]}`: the position in plan cm (a turnout's midway between its points end and straight end; a graph's `xy` divided by 4.7244 at the usual export size), `within` for the tolerance (2 cm by default), `z` where switches lie over each other, `alias` for a lasting second name. If it stops, read the positions it prints; do not widen `within` until it picks something.
   - **Bands by height.** Each band of `levels` has `below` (every height under it that no earlier band took), or `heights`, a list of heights in cm and `[lowest, highest]` ranges, when several heights belong to one band: `{"name": "Main", "heights": [0, 8.5, [30, 42]]}`. `anyplan --report` lists the plan's heights. Ask the reader which heights belong together; it stops on a height no band lists.
3. **Draw.** `schematic draw out.svg --data folder graph.json:NAME`. List several `graph.json:NAME` pairs for several plans on one sheet. It prints the drawing faults and the label faults.
4. **Check.** `schematic report --data folder graph.json:NAME` lists crossings, every switch where the main-level or ladder rule gave way for a tighter drawing, and anything not drawn. `schematic check out.svg --list` judges the finished SVG's labels. Fix faults by correcting the overrides, not by nudging the drawing.
5. **Add signals.** `schematic signals tables.xml graph.json NAME NAME.signals.json --data folder --numbers numbers.csv --lengths lengths.csv`, then draw again. `numbers.csv` has the columns `le_ident,switch`, `lengths.csv` has `user_name,inches` (block lengths: the panel is not to scale). Read what it could not place.
6. **Keep a golden.** `schematic fingerprint golden.json --data folder graph.json:NAME` writes each switch's column, row, facing and level leg, each track's row and span, and each connector's letter. A later run compared with it prints every difference switch by switch, so a change of look never breaks it.

## What the rules do

- **Levels.** One band per level; a run joining two levels is cut and drawn as a pair of lettered connectors.
- **Main level.** Where the main enters a switch at its points and leaves by one leg, that leg is level. A loop's return is drawn as a fold and is not counted.
- **Ladders.** A chain of three or more switches joined by short links from the same leg keeps its yard tracks level; the links slope.
- **Rows.** Two tracks are kept on separate rows only where they run side by side.
- **Hands.** Come from the overrides. A missing hand is an error naming the switch.
- **Labels.** Each label has a measured box and a list of allowed positions. A short track grows to fit its name or its masts.
- **Masts.** Drawn on the right-hand side of the track for the way they govern; virtual masts are not drawn; planned masts are dashed.

## What the reader can change

The plan overrides hold facts about the railroad. The preferences hold the look. Never move anything in the finished SVG, and never change a fact (`hand`, a length, a position in the graph) for looks. Every key, its values and the errors it stops with are in the [reference](../../docs/reference.md); read the entry before you use one.

| The reader wants | Keys | Reference |
|---|---|---|
| Switch numbers that survive a save of the plan | `relabel` by `places`; if it stops, read the positions it prints and do not widen `within` until it picks something | [Plan overrides](../../docs/reference.md#plan-overrides) |
| Which heights make a level | `levels`; ask the reader which heights belong together | [Levels](../../docs/reference.md#levels) |
| Interlocking limits, one-way tracks, measured lengths | `control_points`, `track_directions` (ask for each track's direction; never infer it), `track_lengths_in` | [Plan overrides](../../docs/reference.md#plan-overrides) |
| Car capacity, mileposts, direction arrows | `capacity`, `mileposts`, `facing_letters`, `direction_arrows`, `band_legend` | [Preferences](../../docs/reference.md#preferences) |
| Stations and station sheets | `stations`, or `station_layers` where the plan has a layer per town; do not write a script that builds `stations` | [Stations](../../docs/reference.md#stations) |
| A switch drawn elsewhere or turned | `level_leg`, `mirror`, `switch_side`, `row_offset`, `column_offset`, `align_column` | [Placing switches](../../docs/reference.md#placing-switches) |
| A longer or shorter run | `min_cells`, `shorten` | [Run lengths](../../docs/reference.md#run-lengths) |
| Words, titles and helix tags elsewhere | `title_align`, `connector_side`, `switch_number_side`, `station_side`, `helix_tags`, `helix_tag_side` | [Where words and bars stand](../../docs/reference.md#where-words-and-bars-stand) |
| A long sheet folded, a title block | `fold`, `date`, `revision`, `sheet` | [Preferences](../../docs/reference.md#preferences) |
| A change to the Layout Editor or CATS panel only | `le_*`, `cats_*` | [Layout Editor](../../docs/reference.md#layout-editor-preferences), [CATS](../../docs/reference.md#cats-preferences) |

A preference may only move, stretch or mirror what the rules placed. A value that causes a fault is reported, not refused, so read the report after each change. A `column_offset` or `row_offset` that stops names the switch and why.

## Main line and interlockings

`schematic propose graph.json NAME proposed.json --data folder --train-cm 150` proposes `main_route` and `interlockings` from the plan. Ask the reader for the longest train, and, where the plan marks no main track, for the main line's two ends: `--ends WEST EAST`, each a switch or a track end. Show the reader the printed list, save both keys in the plan overrides, and correct them there. A key the overrides already hold is never changed. The names `Interlocking 1`, by the lowest switch, are placeholders for the reader's own. The [reference](../../docs/reference.md#main-line-and-interlockings) has the rules.

`schematic tables graph.json NAME tables.xml --data folder` writes one file for stock JMRI: the blocks, turnouts, sensors, signal heads and masts, and the Layout Editor panel bound to them. Ask the reader for the longest train, how the turnouts and detectors are connected (each JMRI connection's prefix and kind, and the system names), and the signal system, telling them each one's limits from the [README](../../README.md#signal-systems). They go in the plan overrides as `train_cm`, `connections`, `devices` and `signal_system`. Without hardware leave `devices` out: everything is internal. The [reference](../../docs/reference.md#jmri-tables) has the form.

Then show the reader the blocks and masts it made and ask where the railroad differs: a track wired as part of a switch's block, a folded track wired as two blocks, a signal that is not there, a dwarf at the end of a spur, a track to signal as running track. Each answer is one row of `exceptions` in the plan overrides, with the reader's reason. Tell the reader that a track drawn without a turnback cannot be split.

For a CATS panel on the same devices, add `--cats-bindings b.json` and give that file to `schematic cats --bindings`. Ask the reader who works the signals and save it as `signal_logic`: `jmri` (the default), where JMRI's Signal Mast Logic sets them and CATS only holds them, or `cats`, where CATS sets them. With `cats` discover no Signal Mast Logic and leave out `--logic`, and tell the reader what the signal system cannot show then, from the [README's table](../../README.md#who-works-the-signals).

## Signal Mast Logic

Never write Signal Mast Logic by hand or predict it: JMRI discovers it. `jython/discover_sml.py`, in the plugin folder, does that inside PanelPro once the tables hold the panel, its blocks and its masts. Show the reader its first lines, which list the settings, before running it.

## Pitfalls

- A hop in `main_route` written `[from, to, "direct"]` marks every track between the two; one written `[from, to]` takes the shortest. Through a double crossover use the shortest form unless both tracks are main.
- Two track ends on the same spot in the plan are one track; the reader joins them. A loop that returns to its own switch arrives this way.
- Heights are read from the parts file, matched by position. Check the "matched n of m" line.
- Every leg of every switch needs a track, if only a short one to a track end. The drawing stops and names a switch with a bare leg: join or extend it in the plan.
- To list what track a plan holds (radii, turnout sizes, frog numbers) before drawing, use the `anyrail-track-plans` skill and `schematic pieces`.
- Text is measured with a bundled table for a Helvetica-style face, so results do not change with the fonts installed.
