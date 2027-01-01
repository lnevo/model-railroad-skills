# Schematic maps reference

Every command, file and key of `schematic`. To get from a plan to JMRI and CATS files, start with the [README](../README.md). What changed in each version is in the [changelog](../CHANGELOG.md).

- [Commands](#commands)
- [Layer files](#layer-files)
- [Reading the plan](#reading-the-plan)
- [Plan overrides](#plan-overrides)
- [JMRI tables](#jmri-tables)
- [Signal systems](#signal-systems)
- [Signals file](#signals-file)
- [Preferences](#preferences)
- [Detail sheets](#detail-sheets)
- [Layout Editor panel](#layout-editor-panel)
- [CATS panel](#cats-panel)
- [For scripts](#for-scripts)

## Commands

`<plugin>/bin/schematic` runs `python3 -m schematic` with the plugin folder on the module path. `schematic <command> --help` prints a command's options. The command needs Python 3.11 or later and its standard library only. No fonts are read: text is measured with a bundled table, so the same input draws the same sheet on every machine.

An input written `GRAPH.json:NAME` is a plan graph and the name of its [layer files](#layer-files). `--data DIR` is the folder they are in.

| Command | What it does |
|---|---|
| `plan PLAN OUT.json` | A track graph from a `.any` plan or from AnyRail's JMRI export |
| `pieces EXPORT.xml` | Every track piece of an export, told by its geometry |
| `anyplan PLAN.any` | A report on a `.any` plan, its parts list, and the stubs of runs cut between levels |
| `panel TABLES.xml OUT.json` | A track graph from a Layout Editor panel |
| `signals TABLES.xml GRAPH.json NAME OUT.json --data DIR` | The masts of a Layout Editor panel, as a signals file |
| `propose GRAPH.json NAME OUT.json --data DIR --train-cm N` | The main line and the interlockings, proposed |
| `tables GRAPH.json NAME OUT.xml --data DIR` | JMRI tables and Layout Editor panel |
| `draw OUT.svg --data DIR GRAPH.json:NAME ...` | The schematic sheet |
| `report --data DIR GRAPH.json:NAME ...` | Rule checks and drawing faults |
| `fingerprint OUT.json --data DIR GRAPH.json:NAME ...` | The drawn grid as JSON, to compare with a later run |
| `detail OUT --data DIR GRAPH.json:NAME ...` | Station detail sheets |
| `cats OUT.xml --data DIR GRAPH.json:NAME ...` | A CATS Designer panel |
| `le OUT.xml --data DIR GRAPH.json:NAME ...` | A Layout Editor panel alone |
| `check DRAWING.svg` | Label faults in a finished SVG; exit status 1 when there are some |

Options:

| Command | Option | Meaning |
|---|---|---|
| `plan` | `--section "+Name"` | Keep only the sections (layers of a `.any`) named Name; `Name` without `+` leaves them out |
| `plan` | `--parts parts.json` | With an export only: plan part numbers and heights |
| `plan` | `--z-range LO HI` | Use only parts in this height range |
| `plan` | `--main-section NAME` | The section that marks main track (default `Mainline`) |
| `plan` | `--district-map MAP.json` | `.any` only: layer pattern to district name |
| `plan` | `--leave-out LAYER` | `.any` only: leave out the track on matching layers; wildcards, may repeat |
| `plan` | `--largest` | `.any` only: keep only the largest connected piece |
| `plan` | `--like OLD.json` | `.any` only: write the graph the way an earlier one is written |
| `pieces` | `--px-per-cm X` | The export's scale (default 4.7244, AnyRail's 12 px per inch) |
| `pieces` | `--json OUT.json` | Also write every piece with its measures |
| `anyplan` | `--report` | Print levels, track ends, grades and likely faults |
| `anyplan` | `--parts parts.json` | Write the parts list `plan --parts` reads |
| `anyplan` | `--leave-out LAYER` | Leave out matching layers in the report and the stubs |
| `anyplan` | `--cut Z`, `--stubs GRAPH.json ...` | Give each level's graph its share of a run up to height Z (cm); the two go together |
| `panel`, `signals` | `--numbers numbers.csv` | Switch numbers, columns `le_ident,switch` |
| `panel`, `signals` | `--lengths lengths.csv` | Block lengths, columns `user_name,inches` |
| `panel`, `signals` | `--panel NAME` | Which panel of the file to read |
| `propose` | `--ends WEST EAST` | The main line's two ends, each a switch or a track end, where the plan marks no main track |
| `tables` | `--logic STORE.xml` | Put in the Signal Mast Logic JMRI stored after discovering it |
| `tables` | `--cats-bindings OUT.json` | Also write the bindings for `cats --bindings` |
| `draw`, `report`, `fingerprint`, `detail`, `cats`, `le` | `--no-preferences` | Leave the preferences files out |
| the same | `--with-hints` | Also read `NAME.hints.json`; for comparison runs only |
| `report` | `--out [FILE]` | Accepted; the report is printed |
| `detail` | `--station NAME` | A station of the `stations` preference; may repeat (default all) |
| `detail` | `--switches N ...`, `--name TITLE` | One sheet of any group of switches |
| `cats`, `le` | `--band TEXT` | Only the bands whose title starts with TEXT; may repeat |
| `cats` | `--bindings FILE.json` | [Devices, block names and masts](#bindings-file) |
| `cats` | `--templates-from DESK.xml` | Copy signal templates, device prefixes and colors from a CATS panel |
| `cats` | `--discipline` | `CTC` (default), `ABS`, `APB-2`, `APB-3`, `DTC` or `Unknown` |
| `cats` | `--cells-per-unit N` | CATS cells per grid unit, 1 or an even number (default 2) |
| `cats` | `--window WIDTHxHEIGHT` | The window CATS opens the panel in, in pixels |
| `cats` | `--helix-blocks one\|apart` | A helix track drawn on two bands is one block (default) or two |
| `cats` | `--fit COLSxROWS` | Take out level columns past this many, then stop if the panel still shows more |
| `le` | `--names NAMES.json` | [Bind the panel to existing JMRI objects](#names-file) |
| `le` | `--panel NAME` | The panel's name (default `Layout (generated)`) |
| `le` | `--cell PX`, `--row PX` | Pixels per grid column and row (default 36) |
| `le` | `--fit WIDTHxHEIGHT` | Shrink the grid so the panel opens in that window at 100% zoom |
| `check` | `--list` | List each fault |

Solving a sheet is the slow part of every command. `SCHEMATIC_CACHE=<folder>` keeps each solved sheet in that folder and reads it back when the same inputs are built again. The key covers the source of the code the solve runs (not the Layout Editor or CATS modules), the graphs, the layer files and the preference and hint switches. The title block's `date`, `revision` and `sheet` are left out of the key: a hit takes them from the files and draws the page again. `le` keeps its panels there too. It is off by default. Point it only at a folder you alone write to, since the entries are Python pickles.

A big band (100 switches or more, or 20 or more independent loops) gets a lighter search, logged as a warning: only its 3 cheapest orientations that settle are laid out, the row search tries its other starts in the first round only, and a switch tried with its other leg level re-solves only the rows next to it.

## Layer files

| File in `--data` | Layer | Holds |
|---|---|---|
| `NAME.plan_overrides.json` | 1, facts | What the plan does not hold |
| `NAME.signals.json` | 1, facts | Masts, written by `signals` |
| `NAME.preferences.json` | 3, look | Optional |
| `NAME.hints.json` | comparison | Read only with `--with-hints` |

The generation rules in the code are layer 2. The files are merged in order. Objects merge key by key. The lists `edits`, `min_cells`, `keep_close`, `shorten`, `main_route`, `signals_planned` and `track_directions` are added to; any other list is replaced. A key starting with `_` is a note, except in `track_labels` and `helix_tags`, whose keys are track names.

Each kind of layer file may also be one file for every input, `DIR/<kind>.json` (`plan_overrides.json`, `preferences.json`, `signals.json`, `hints.json`) holding `"_sections": true`, whose other top-level keys are the input names, each holding what `NAME.<kind>.json` would. A `<kind>.json` without that key is not a layer file and is not read. An input's own file and its section at once stops the run (`LayerError` names both), so a railroad that keeps signals in `signals.json` puts each fresh `signals` command output into its section rather than writing `NAME.signals.json`; a combined file with no section for an input gives it nothing of that kind, as a missing file does; keys starting with `_` are notes, and an input name may not start with `_`. A layer that is not a JSON object, and a signals layer with no `signals` list, stop with the file named. The cache key covers only the sections of the inputs being built, and leaves the title block fields out of each preferences section.

`sheet.preferences.json`, or the last input's preferences, sets the page.

## Reading the plan

`plan` reads a `.any` plan file itself or AnyRail's "export to JMRI" XML. AnyRail's `.any` format is not published; the reader was worked out on real plans and checked against AnyRail's export. The `anyrail-track-plans` skill says which AnyRail feature gives which fact.

`pieces` lists every track piece of an export by its geometry, never by a part name: curves by radius and angle, flex by length, turn and tightest radius, turnouts by hand, shape (straight, curved or wye), straight route, diverging chord, diverging angle and frog number, and double crossovers by length and track spacing, with straights and flex totalled (`--json` lists each piece). What it cannot read (level crossings, slips, turntables, elliptical arcs, other turnout types) is listed with the reason.

Track ends and loose pieces:

Two free track ends up to 5 cm apart that face each other (each end's direction of travel points at the other within 30 degrees, so tracks side by side are never joined) are joined as one track; each join and its gap is in the notes, the graph's `joins` list and a warning on stderr. Every piece of track with a switch is kept, and `draw` draws each piece as its own band, largest first (`<title>, piece 2` and on). A piece with no switch at all (a loop or a bare track) is listed in the notes, the graph's `left_out` list and on stderr, with its length.

- `schematic plan --parts` finds the export's scale by the switches that line up with the parts: it tries the usual size, then the size the spread of the switches gives, then the sizes that pairs of switches give, and keeps the best unless one lines up every switch. When fewer than half line up it stops and says so. A turnout's place is taken midway between its points and its straight end, where the export draws it (the switch's hand on the export tells the straight end), not at the mean of its three ends: neighbours a few centimetres apart keep their own numbers. Where two parts lie right over each other, a switch takes the one whose legs lie as its own. A part more than 5 cm away gives no number.

- `schematic anyplan` also joins two free ends that face each other up to 0.25 cm apart, as AnyRail does; the report lists the joins wider than 0.15 cm.

- `--stubs` takes a switch with more than one run through the cut (a double-track helix from one switch): each leg gets a track end `CUT:T<n><leg>` with its own run's length. It stops when a switch's height in the graph is not its part's height in the file, a sign of a parts list from another save.

- A switch, double crossover or track end with a leg that has no track, or more than one, stops the drawing with an error that names it and the leg.

Scale of an export:

`schematic plan` measures track in the export's own scale when given parts: it fits one scale (and offset) between the export's switches and the parts list and turns every length into centimetres with it, so an export at any size gives the same lengths. Without parts it uses AnyRail's usual 12 px per inch and says so in the notes. It stops when the x and y scales differ by more than 3%, or when fewer than three switches line up.

Reading a `.any` file gives a graph of the same shape as an export, with these differences.

- A junction is keyed by its place and height (`S110.0_100.0z0.0`: a turnout midway between its points and straight end (a wye, whose legs leave alike, between its points and the middle of its two legs), a double crossover at its centre, in cm), which its node also holds as `place`. A key lasts from save to save while the switch is not moved. Edge ids `e0`, `e1`, ... follow the order of those keys, so adding or removing a track renumbers the ones after it. The label `T<n>` is the part's place in the file, as with `--parts`, and AnyRail changes it on every save.
- A district is the part's **layer** name: AnyRail's section names, which the export gives, are not read from the file. `--district-map map.json` names districts from layers with shell wildcards, `{"Lower*": "Staging", "Main*": "Mainline"}`, the first match winning; `--section` and `--main-section` then read those names. Layers it does not name keep their own, and the notes list them.
- `--leave-out "Loose*"` (repeatable) takes the track on matching layers out; every `T<n>` stays. A pattern that matches no layer stops. `--largest` keeps only the largest connected piece. `anyplan` takes `--leave-out` too, for the report and the stubs.
- Two free track ends are joined only when they face each other at one height and are not legs of one switch; a buffer stop is never joined. Track no switch leads to, also beyond a diamond or slip, is listed as left out.
- To give each level its helix stub with `anyplan --cut --stubs`, split the plan with `--z-range` (or `--section`), not with `--leave-out`: a graph that lacks a layer the run climbs on may not take its stubs.
- Lengths are the pieces' own, plus at each switch half the way from its centre to that end of it, which is what the export's half-size switch symbols leave to its track. A curved piece the export draws as an arc is measured along the arc here and along its chord from an export, so a run of curves can be a few percent longer.
- `--like OLD.json` writes the graph the way an earlier one (from either path) is written: a junction within 2 cm and 0.5 cm in height of one there takes its key; a track between the same junctions and legs takes its id and direction; both keep their turn in the order of nodes and edges. New ones come after, and the notes list them and what of the old graph is gone; a junction that could be either of two stops. Lengths, positions, districts and labels are the plan's. The solved layout, Layout Editor idents and desk cells depend on that writing, so use it when a graph already drawn is made again. OLD may be the output file itself. Where it holds cut stubs, or tracks that are gone, the graph keeps a `like` key for `anyplan --cut --stubs`, which adds the stubs again as they were and gives no gone track's id out again. It goes when every old stub is back; with two cut heights that is after the second. Do not drop it in between. Without it the stubs step still runs, warns of nothing and names each stub `CUT:T<n>` by the part numbers of today's file, gives it the next free id, writes it from the switch to the end and puts it after everything else. That is the same result only when the old stubs were written that way. It differs when the plan was saved again and the parts renumbered (other stub keys), when an old stub has another id, direction or place in the order (the layout can come out differently), or when a removed track's id is free again and a new stub takes it. It also differs when the graph is used as OLD for another `--like` before its stubs are added: it holds no stubs itself then, so the key is all there is of the old ones.
- Both paths write a `cuts` key, the tracks cut at parts that are not read; it is empty when there are none.
- A district here is a layer, and layers need not match sections one to one (one layer may hold two sections), so a `--district-map` cannot always give an export's districts back.
- Hidden track is not read (state it with a `hidden` override, below), and a three-way is read as the two halves the export makes of it. A diamond or slip cuts the track, as with an export. A part with four ends in two parallel pairs is read as a double crossover, and the notes name it: a single crossover looks the same from its ends.
- The report's fault lines (steep pieces, switches that are not level, near misses) name each part's layer.

A junction is keyed by its place, so the two halves of a three-way do not depend on the order AnyRail writes the part's ends in: the first half (`-1`, `T<n>`) has the right-hand leg, seen from the points, and the second (`-2`, `T<n>b`) the left-hand one.

## Plan overrides

`NAME.plan_overrides.json` holds the facts about the railroad.

| Key | Holds |
|---|---|
| `edits` | As-built changes and names, [below](#edits) |
| `main_route` | The main line, west to east, as `[from, to]` pairs of switches; `[from, to, "direct"]` marks every track between the two, and `[from, to]` takes the shortest |
| `levels` | The bands: `{"bands": [{"name": "Lower level", "below": 5}]}`, or `heights` |
| `level_title` | The title of the band of an input with no `levels` |
| `helix` | `{switch: name}`: the longest track from that switch to a track end is the helix track of that name |
| `helix_side` | `"east"` or `"west"` (default), or a side for each helix track |
| `helix_to` | The words a helix end names as its destination |
| `left_end` | The track whose end must be leftmost on its band |
| `track_directions` | `[from, to]` for a track run one way, `[a, b, "both"]` both ways; add the leg where two tracks join the pair |
| `track_lengths_in` | `{track name: inches}`: measured lengths, for car capacity |
| `milepost_origin` | `{"switch": "1", "milepost": 0.0}` |
| `milepost_route` | The route the count runs along, when not `main_route` |
| `milepost_branches` | Tracks off that route the count carries on over |
| `scale_ratio` | 87.1 for HO |
| `helix_length_in` | Inches of helix, one number or `{helix track name: inches}` |
| `control_points` | `{"Cedar": {"code": "CD", "switches": ["1", "3"]}}`: interlocking limits drawn on detail sheets; `code` is optional |
| `stations`, `station_tracks` | [Stations](#stations) and the tracks each counts cars on |
| `signals_planned` | Names of masts with no hardware yet, drawn dashed |
| `mast_dir_pattern`, `mast_prefix` | For `signals`: a name rule for a mast's direction (first group L or R), and text dropped from the front of each name |
| `ladder_link_max_cm`, `long_track_cm`, `rule_weight` | Tuning: the longest ladder link (40), the shortest yard track or loop (100), and how much tighter a drawing must get to break a level-leg rule (2.0) |
| `train_cm`, `interlockings`, `direction_breaks`, `signal_system`, `signal_logic`, `connections`, `devices`, `exceptions` | For [`tables`](#jmri-tables) and `propose` |

### Edits

`edits` is a list applied in order. Each entry has an `op`.

| `op` | Keys | Does |
|---|---|---|
| `relabel` | `map` or `places` | Gives switches the railroad's numbers |
| `remove` | `switches` | A switch that was not built; its straight route stays as track |
| `switch` | `label`, `hand`, `on`, `cm_from_first`, `points_toward`, `c`, `source`, `port`, `branch_leg`, `names`, `alias` | A switch the plan does not hold, with what hangs off it. `branch_leg` is `C` (default) or `B` |
| `crossover` | `label`, `hand`, `source`, `sides` | Two new switches joined by their diverging legs |
| `move` | `switch`, `hand`, `source`, `through`, `onto`, `cm_from_first`, `z` | Lifts a switch out of one run and sets it into another; its number gets a star |
| `name` | `tracks`: `[a, b, name]`, optionally a leg and `"main"` | Track names, and which tracks are main |
| `end` | `ends`: `[switch, leg, name, kind, to]` | What a track end is |
| `flip` | `switches` | Draws the diverging side the other way |
| `hidden` | `tracks` | Track under scenery, drawn dashed |

A switch you add or move needs `hand` (`"R"` or `"L"`) and `source` (`le_panel`, `owner` or `plan`). An edit that names a pair of switches joined by two tracks stops and asks for the leg: `"port": "C"` beside `on`, a third item in `onto` (`["3", "4", "C"]`), a fourth in a `name` entry, and the leg in `track_directions`.

A junction is named by its label, its plan part number, its part id in the graph, `label@track` (`35@East Lead`: the junction labelled 35 that the track East Lead leaves), or `label@label`:

An override names a junction as `label@label` too: `23@1` is the junction labelled 23 that a track joins to the junction labelled 1. It reaches a crossover or three-way half that no named track leaves yet, such as the first track a `name` edit names there, so that edit no longer needs the plan's part numbers. The part after @ is a track name, as before, or a neighbour's label (a label only, not a part number). When it is both and the two readings answer different junctions, the reference stops instead of picking one, so naming a track later cannot quietly change what an existing reference means. A reference both halves answer, or none, stops.

- **`relabel` by place.** AnyRail numbers its parts anew on every save, so a `map` keyed by `T12` breaks. `{"op": "relabel", "places": [{"cm": [260, 300], "label": "2"}]}` gives the number 2 to the one junction that lies at that position. The position is in centimetres as the `.any` file and the JMRI export hold it (origin at the top left, y down, AnyRail's own default): a turnout's is midway between its points end and its straight end, a double crossover's its centre. Do not take the mean of all of a turnout's ends: that is about 4 cm off, more than the tolerance. `within` sets the tolerance in cm (2 by default), on one place or on the edit for all of them. `z`, a height, rules out junctions known to be more than 0.5 cm from it, whatever `within` is, where levels lie over each other. No junction in reach stops, naming the place and the nearest junction with its position; several in reach stop, naming each; so does one junction given two places, or a place and a `map` entry of the same edit. The plan's part number is not kept as an alias, since it does not last: name the switch by its new number in later edits, or give the place an `alias` of your own (`"alias": "7A"` for one half of a crossover). An export of another size than 12 px per inch needs `"px_per_cm"` on the edit, the figure `schematic plan` prints. `map` is also accepted, and one edit may hold both.

A `relabel` by `places` keeps no plan part number as an alias. Where two switches share a number (the halves of a crossover or three-way), give each place an `alias`; the CATS bindings then name a switch `label/alias`.

A plan override can also say what track is hidden (layer 1): `{"op": "hidden", "tracks": [{"cm": [260, 300], "leg": "B"}]}` draws the track that leaves the junction at that position by that leg dashed. The position is given as for `relabel` `places` (`z`, `within` and `px_per_cm` too); legs are A (points), B (straight), C (diverging), and A to D on a double crossover.

### Levels

- **`levels` by height.** A band may list the heights it holds instead of the `below` limit: `"levels": {"bands": [{"name": "Lower level", "heights": [0, 8.5]}, {"name": "Upper level", "heights": [[30, 42], 55]}]}`. A number takes the switches within 0.5 cm of it (`"within"` beside `bands` changes that), a pair every height from the first to the second. The heights of a band need not follow each other, and a run between two heights of one band is not cut. Every band lists `heights` or every band has `below`, not some of each (where every band has `below`, `heights` is not read). It stops, naming all of them at once, on a height (with its switches) that no band or two bands hold, on a listed height where no switch is, and on a switch whose height neither the plan nor a neighbour gives. As before, `"assign": {"12": 30}` beside `bands` gives a switch a height, and `"treat": [[3, 9, 0]]` reads the heights from 3 up to 9 as 0. A switch higher than every band, a height in quotes and more than 24 runs between bands stop with an error.

### Helix ends

`helix_side` (layer 1) can be given for each helix track, where a level has one helix track at its west end and one at its east end: `"helix_side": {"3": "west", "17": "east"}`, by the switch the helix track leaves (named as in `helix`) or by the track's name. An object names every helix track of its input, also those an `end` edit makes; a key starting with `_` is a note. It stops, naming the key or track, on a side that is not `west` or `east`, a name that is no helix track or switch of one, a track left out, and a track given both sides. The log says so when the drawing could not keep a side. One word for the whole input, `"helix_side": "east"`, also works.

### Main line and interlockings

`propose` proposes the main line and the interlockings from the plan, for you to correct. `--train-cm` is the longest train, in centimeters of the plan.

- `main_route` is the track the plan marks as main (its `--main-section`, or `main` in a `name` edit), in running order. Where the plan marks none, or marks too much, `--ends WEST EAST` names the main line's two ends, each a switch or a track end, and the route is the shortest way a train can run between them. Each switch it takes by the diverging leg counts as a train's length more, so the route stays on the main past a siding that is a little shorter. A plan that marks a siding as main gets it listed after the line it leaves; a line that touches no other is listed from the left of the plan, so check that it runs west to east.
- `interlockings` is `{"1": "Interlocking 1", "3": "Interlocking 1"}`, a switch number and its interlocking, named by its lowest switch until the owner names it. Switches on the main within a train's length of each other, along a way a train can run, are one interlocking, with any switch between them. The line between two groups is the one the mast rules draw: a track longer than a train parts them (49 CFR 236.753). A switch off the main is in none unless it lies between two on it; add it where its signals should be part of the interlocking.
- Save both keys in `NAME.plan_overrides.json` and correct them there. What the overrides hold is kept as it is: a second run proposes only the key that is missing, and prints the switches it would have put in an interlocking that the owner's list leaves out. A script passes the list to the mast rules as `mast_rule.Rules(cp_of=..., long_cm=...)`. Drawings read `main_route` and do not read `interlockings`.

A diverging leg counts as a train longer than it is, because a main line runs straight through its switches where it can.

### Mileposts

Mileposts are a preference (`mileposts: true`, or `{"step": 0.25}` in miles) and need `milepost_origin`, `scale_ratio`, `helix_length_in` to carry the count through a helix, and optionally `milepost_route`. The count runs in scale miles along the main route from the origin using the same lengths as capacity. Ticks sit where it crosses a multiple of the step.

- `milepost_branches` carries the milepost count on over tracks off the milepost route, also over a connector to another band: `[["6", "20"], ["20", "24"]]` counts on from switch 6 to 20 and from there to 24, over any track, the shortest way. `[a, b, {"leg": "B"}]` takes the track that leaves switch a by that leg and `[a, b, "direct"]` the straight one, where two join the pair. A pair that starts where no count has come stops. The number at the origin is drawn once, on the route's track; it goes on a branch only on a sheet or detail sheet where no track of the route leaves the origin.
- `mileposts` `band_step`: `{"band_step": {"Upper": 0.1}}` gives a band ticks of its own step, for a branch too short to hold one of the sheet's; it may stand beside `step`. The step chosen for the sheet leaves such a band out.

Mileposts also work on a detail sheet where a track end that `anyplan --cut --stubs` made (`CUT:T<n>`) stands at the west end of its band. This stopped with a `KeyError` (`cut_from`), since the end's name was taken for a cut the detail sheet had made itself.

## JMRI tables

`schematic tables` writes one file for stock JMRI 5.16: an occupancy block for every piece of track, a turnout for every switch, sensors, virtual signal heads, signal masts, and the Layout Editor panel bound to them. It holds no Signal Mast Logic until `--logic` adds what JMRI discovered.

These plan overrides keys are read. Only `train_cm` is always needed.

| Key | Holds |
|---|---|
| `train_cm` | The longest train, in centimeters of the plan |
| `interlockings` | `{switch number: name}`; left out, `propose`'s are used and printed |
| `main_route` | Must be there, or the plan must mark its main track |
| `direction_breaks` | The tracks that turn a train back, each by the switch legs at its ends: `[["4B", "9A"]]`. Left out, they are the balloon loops |
| `signal_system` | [An entry below](#signal-systems); `basic` by default |
| `signal_logic` | `jmri` (default) or `cats` |
| `connections` | `{prefix: "mqtt", "lcc" or "internal"}` for each JMRI connection. `I`, for internal, is always there |
| `devices` | `turnouts`, `feedback` and `sensors`: system names as JMRI has them, by switch number or block name |
| `exceptions` | Where the railroad differs from the block and mast rules, one row each |

```json
"train_cm": 150,
"interlockings": {"1": "West", "2": "West"},
"direction_breaks": [["4B", "9A"]],
"signal_system": "basic",
"signal_logic": "jmri",
"connections": {"M2": "mqtt", "L": "lcc"},
"devices": {
  "turnouts": {"6": "M2T60"},
  "feedback": {"6": ["M2S61", "M2S62"]},
  "sensors": {"Track 1-2": "M2S100"}
},
"exceptions": [
  {"give": "Track 4-8", "to": "OS 4", "reason": "no gap at switch 4"},
  {"give": "Track 1-2", "to": "OS 1", "cm": 40, "reason": "the gap is 40 cm east of switch 1"},
  {"no_mast": "Mast 7LB", "reason": "no room beside the passing track"}
]
```

- Every switch needs a number, which its masts are named from: a `relabel` edit gives one to a switch labelled `T0`.
- `milepost_origin` is needed when a boundary between two blocks gets intermediates, as halfway round a balloon loop longer than two trains. Track off the milepost route also needs `milepost_branches`.
- `left_end`, a named end track, is needed when a group of switches is not joined to the main. Only one such group can be given.
- A piece of the plan that cannot be drawn is not in the tables, and a warning says so.
- `feedback` is the sensor that is active when the switch is thrown, then the one active when it is closed; one alone is enough. One detector may be given to several blocks, as with the four corners of a double crossover (`OS 6a` to `OS 6d`). A feedback sensor may not also be a block's occupancy sensor. A switch or block the plan does not have stops with the names it has.
- An LCC name holds two events with `;` between them.
- A turnout or occupancy sensor left out is internal, so the panel can be tried without hardware. Nothing reports an internal one, so the file holds a LogixNG, `IQ$Start`, that sets these occupancy sensors inactive and these turnouts closed when it is loaded. It sets nothing on a connection.

### Exceptions

Each row has one of these kinds and a `reason`. Track, block and mast names are those of the tables. A row that matches nothing stops, and its message gives its line in the list and the names there are.

| Row | Does |
|---|---|
| `{"give": "Track 4-8", "to": "OS 4"}` | The track is part of the block of the switch at one end. With `cm`, only that length of it at that switch. Two rows for one track, one to each end, share it evenly |
| `{"split": "Track 9-11"}` | The track is two blocks. Only a track drawn with one turnback can be split, and it parts there. A balloon loop is two blocks already |
| `{"no_mast": "Mast 7LB"}` | A home mast is left out |
| `{"exit_dwarf": "Track 21 Spur"}` | A dwarf signal lets a train out of a spur |
| `{"running": "Track 5 Loop"}` | The track counts as running track, so its masts are high |

- `give` stops where a mast then stands inside the block: add a `no_mast` row for that mast, or leave the track as it is. A block takes only one track that ends at a buffer stop a signaled route runs to: of two spurs at one switch, give only one.
- `no_mast` takes the name as it was before any mast was left out: without `Mast 7LB`, `Mast 7LA` becomes `Mast 7L`. The two masts where a balloon loop leaves its switch go together. A mast whose routes then run on over the switches of the one left out gets its second head.

### Names in the file

`Switch 6`, `Track 1-2 occupied`, `Mast 2R`, `Head 2R 1`, and `Bumper 8 Spur` for the hidden mast at the buffer stop of Track 8 Spur. A helix track drawn on two levels is one block, its length with `helix_length_in`. Intermediates are numbered from the mileposts, which need not be drawn. The panel is named by the first line of the sheet's `title`, or `NAME` when there is none.

### The panel in the file

- A label or block contents icon with no clean spot is left off, and mast icons short of room are named: move them in Layout Editor.
- It prints what `schematic le` does of the drawing, such as a crossover half to wire reversed.
- Two levels may share the first word of their names, or a level be in two pieces. A preference given by that word cannot tell them apart, so give levels that need their own different first words.
- A direction break may be on any track of a loop that holds other switches. Without `main_route`, such a plan also needs `left_end`, a named track end on the west.

Its rows are 48 px apart, and the `le_` preferences hold, `le_row` too. It stops, with the reason, when a mast fits no slot.

### What the mast rules place

`tables` places home masts where a track enters an interlocking, pairs of intermediates at block boundaries between interlockings, numbered from the mileposts, and hidden virtual masts at the buffer stops a route ends at. Each home mast is named from its switch (`2L` stands at switch 1), its facing and its JMRI `basic` kind, high or dwarf, one head or two.

- A track between two switches of one interlocking that is longer than a train splits it into two interlockings (49 CFR 236.753), so a siding between them counts as running track. Where a shorter track joins the two switches as well, the long one leaves the interlocking and comes back to it: it has a home mast at each end, low ones off the main.
- A home mast is placed also where its routes reach no other signal, and no exit dwarf is placed on a spur outside an interlocking.
- Each home mast on the main that a train can come to with no signal before it (49 CFR 236.310) is printed: from a track that runs in from off the drawing, or round a loop from the same mast. It is a report, and stops nothing.
- A track that runs off the drawing has its home mast too. A `no_mast` row leaves it out.

The detection blocks are an OS block per switch, a block per track, two for a balloon loop, and a track under 50 cm between two switches inside a switch's OS block, on the far side of any home mast that faces it.

## Signal systems

`signal_system` is your choice. The masts stand in the same places with each; only what they can show differs. `schematic/signal_systems.py` holds them as data, and another of JMRI's systems is one more entry.

| `signal_system` | Where a route can diverge | Default thrown speed | Known limit with JMRI's Signal Mast Logic |
|---|---|---|---|
| `basic` | two heads | Restricted | No warning that the next signal shows Approach or a diverging route |
| `CSX-1998` | two heads | Medium | A diverging route can show an aspect for a straight one, depending on the next signal. On a two-head dwarf a straight route up to a Stop shows a diverging aspect |
| `CSX-1998-three-heads` | three heads on a high mast, two on a dwarf | Medium | The same two limits, on two-head dwarfs only |
| `BNSF-1996` | two heads | Medium | JMRI has no dwarf of it, so a dwarf is drawn as a high signal. Two aspects flash, so the heads must be able to. Restricting is turned off on one-head masts |

Opposing trains: the signals give automatic block protection (ABS). Signal Mast Logic knows no direction of traffic, so opposing trains need CTC or a dispatcher.

### Who works the signals

`signal_logic` says who works the signals of a railroad with a CATS panel. A mast has one owner.

- `jmri` (default): JMRI's Signal Mast Logic sets every signal, and CATS only holds a signal at Stop and releases it. Every template has `HOLD_ONLY="true"`. Any signal system works. CATS colours a signal by the aspect its mast shows: a flashing yellow (`Approach Medium`, `Diverging Approach Medium`) is green, as CATS has it. CATS sends its own indication to the masts when a panel loads and on *Refresh Layout*, so until JMRI sets it again a mast may show Stop or Restricting (a one-head CSX mast at Restricting is drawn green) or, with CSX or BNSF, a faster aspect than JMRI gives. Do not use *Refresh Layout* while trains run: it also sends every switch the last route picked in CATS, or the normal one where none was, so it moves a switch thrown from elsewhere, even under a cleared signal. Do not set a track to `Slow` in Designer: with the two-head CSX masts both would then fail.
- `cats`: CATS sets every signal, and the tables hold no Signal Mast Logic: `--logic` stops with a message. Do not discover any in JMRI. Signals work only while CATS runs. *Refresh Layout* moves switches here too, as above.

Loading a panel the plugin wrote moves no switch: CATS reads the devices at load. *Refresh Layout* is different. It commands every switch to the last route picked in CATS, or to normal.

With `cats`, CATS picks the aspect from the speed of the route up to the next signal and that of the route past it. The panel gives each diverging track, the one a switch takes when thrown, `SPEED="Medium"`, which is also what CATS takes for one with no speed. All other track is at normal speed. You can set `Limited` or `Slow` in Designer. Not every aspect can be shown:

| `signal_system` | Known limit when CATS sets the signals |
|---|---|
| `basic` | No warning that the next signal shows Approach or a diverging route |
| `CSX-1998` | A diverging route on two heads shows Medium Approach when the next signal is at Stop and when its route diverges too, and on a high mast also when it is at Approach. A two-head dwarf has no Approach or Advance Approach: a straight route shows Slow Approach or Medium Advance Approach instead. A two-head high mast stays at Stop for a route at `Slow`. Before a one-head dwarf, which shows only Slow aspects, a mast can show Clear or a Medium aspect where JMRI's logic gives a slower one: CATS tells a signal only the speed of the route past the next one |
| `CSX-1998-three-heads` | The same on two-head dwarfs and before one-head dwarfs; the three-head masts show all the speeds |
| `BNSF-1996` | Dwarfs and flashing aspects as above. The aspects that need more than CATS's four speeds are not used: Advance Approach, Approach Restricting, and Diverging Clear for 50 MPH. A mast shows Clear before a two-head one at Approach Medium (Diverging), where JMRI's logic gives Approach Medium |

- With `cats` and a CSX system, a signal that is not at a control point may be drawn green on the CATS panel when it shows yellow.
- A signal shows Restricting for a route with no signal beyond it, such as one to a buffer stop, and for a call-on. `basic`, and the two-head and three-head masts of CSX-1998, have no Restricting, so they stay at Stop.
- A one-head mast has no diverging aspect in any of the systems.

## Signals file

`draw` and `cats` read masts from `NAME.signals.json`. `schematic signals` writes it from a Layout Editor panel; do not write it by hand. Each mast has its run, the switch it heads for, how far from it, its direction and heads. A mast's kind is `field` (it has signal heads), `virtual` (not drawn) or `planned` (named in `signals_planned`, drawn dashed). Masts that cannot be placed are listed under `unplaced` and left out.

A signals file entry may have `"leg"`: the leg (port, as the plan graph names it) of the switch where the mast's part of its run starts. It is needed on a loop, a run whose two ends are both legs of one switch, since a balloon loop is drawn as two halves that both end at that switch: every mast on a loop must name the leg its half leaves from, a mast measured from the loop's turnback included. The sheet and the CATS desk draw the mast on that half. A loop mast with no leg or a wrong one stops the drawing with an error, as does a leg on any other run that is not where the run meets its toward switch. `schematic signals` writes the leg for every loop mast from the panel's leg, and lists the mast as unplaced when that leg is not one of the loop's.

## Preferences

`NAME.preferences.json` holds the look of one sheet. With no preferences the sheet is still correct: preferences only move, stretch or mirror what the rules placed. A band is named by the first word of its title. A band setting that names no band stops the run, listing the bands.

| Key | Holds |
|---|---|
| `title` | The title lines |
| `system_title` | The title lines of a sheet with several inputs |
| `left`, `right` | The direction words (default `West`, `East`) |
| `date`, `revision`, `sheet` | Title block fields; `date` is YYYY-MM-DD, `sheet` such as `1 of 1`. Read from `sheet.preferences.json` or the last input |
| `cell`, `rowh` | Drawing units per grid column and row (28) |
| `name_px`, `num_px`, `main_w`, `side_w` | Name and number text sizes, main and side line widths |
| `max_scale` | The largest scale the page is drawn at (1.0) |
| `band_order` | The bands' order, top to bottom |
| `equal_width`, `band_width` | Stretch narrower bands to the widest; a band's share of that width |
| `band_cell`, `band_align`, `band_shift`, `band_gap` | A band's cell width; `left`, `centre` or `right`; units moved along; the gap between bands |
| `rotate_bands` | Bands drawn turned end for end |
| `title_align`, `connector_side`, `switch_number_side` | [Where words stand](#where-words-and-bars-stand) |
| `band_legend`, `track_arrows`, `facing_letters`, `direction_arrows` | [Direction](#direction) |
| `capacity` | `{"car_in": 7.4}`: cars each yard or stub track holds, with station totals |
| `mileposts` | `true`, `{"step": 0.25}` or `band_step`; see [Mileposts](#mileposts) |
| `fold`, `fold_min_scale` | [Page folding](#page-folding) |
| `stations`, `station_side`, `station_layers` | [Stations](#stations) |
| `detail_sheets`, `detail_max_scale` | [Detail sheets](#detail-sheets) |
| `helix_style`, `helix_tags`, `helix_tag_side` | [Helix tracks](#helix-tracks) |
| `turnbacks`, `track_labels` | [Track names and turnbacks](#track-names-and-turnbacks) |
| `min_cells`, `shorten`, `keep_close` | [Run lengths](#run-lengths) |
| `level_leg`, `mirror`, `switch_side`, `row_offset`, `column_offset`, `align_column` | [Placing switches](#placing-switches) |
| `le_*` | [Layout Editor panel](#layout-editor-preferences) |
| `cats_*` | [CATS panel](#cats-preferences) |

### Direction

Facing letters: `facing_letters: true` prints R or L after each switch number, from the main route's direction (`main_route` is listed west to east); a switch the route does not reach takes the direction it is drawn with. `direction_arrows: true` puts an EAST arrow on each main run of a band whose main runs east to the left anywhere (not on a band turned with `rotate_bands`). Where the main route itself turns back the run log names the switches to check.

`band_legend` gives a band its own legend, drawn above its title: `"normal"` (west to the left), `"reversed"` (west to the right), `"none"`, or `{"west": "left" or "right", "show": "both", "west" or "east"}`. Once any band declares one, or a band is turned with `rotate_bands`, the page legend is not drawn and a band that declares nothing gets `"normal"`, or `"reversed"` when it is turned. `track_arrows` `{"Upper": "main"}` puts an arrow on every main track of that band, two-headed where the facts give no direction. Tracks listed in `track_directions` carry an arrow on every band they are drawn on.

### Where words and bars stand

- `title_align`: `{"Upper": "margin"}` puts a band's title at the page's left margin, where the titles of the widest bands stand, also when the band itself is drawn further right (`band_shift`, `band_align`, `band_width`). `"band"` is the title at the band's own first column. A detail sheet keeps its title on its band.
- `connector_side`: `{"Upper": "beside"}` puts the words TO X of a band's connectors past the circle, on the side the track ends toward and level with its letter; `"above"` or `"below"` keeps them on that side of it; `"auto"` is the first free place. Only what is asked for is tried: words with no room there are a label fault. Above and below are as the reader sees them, also on a band turned by `rotate_bands`.
- A band of `levels` may have a `to`, the words its connectors read after TO: `{"name": "Upper level", "to": "Upper", "below": 99}`. Without it they read the band's name.
- `switch_number_side`: `{"20": "above"}` (or `"below"`) keeps the number of switch 20 on that side of its track, at the first free place there. The switch is named as in `switch_side`: a moved switch, drawn with a star, answers to `20` and `20*`, one without a star only to `20`, and a key for no switch, or two for one switch, stop. It is for the sheet and its detail sheets; the Layout Editor panel and the CATS desk place their numbers by their own rules.
- `station_side` also takes an object, for a station bar that stands inside the band, close to the tracks: `{"West Yard": {"side": "top", "at": "tracks"}}` puts it over the station's own tracks (those it lists, else those that run from its switches to a track end), and `"at": "span"` over every track that is drawn within the bar's length. `gap` says how far from the track it stands, in drawing units (rows are 28 apart; 34 without it). The band makes room where the bar reaches past its outer rows. Bars are never drawn on each other: of two such bars that would meet, with their names and car counts, the outer one moves further out than its `gap`, past the other, and a plain bar takes the first lane that clears them. A bar that would lie on a track stops with the station's name, and one that moving out put on a track stops with the names of both stations; what its name lands on is a label fault. The Layout Editor panel reads the side only.

### Page folding

`fold: true`, or `fold_min_scale` (smallest scale allowed, default 0.65 with `fold`), cuts a band too long for the page into rows stacked down it, at a place between switches, joined by CONTINUES and CONTINUED arrows on the main line. A sheet already above that scale, or one folding would not enlarge, is not folded.

### Stations

`stations` is `{name: [switches]}` or `{name: {"switches": [...], "tracks": [...], "side": "top"}}`. `tracks` limits the car total to those tracks (`[]` counts none). `station_side` (preferences) puts a bar above or below the band and wins over `side`; `station_tracks` (plan overrides) gives the tracks by station name. Stations may overlap.

The preference `station_layers` (layer 3) makes the stations from the plan's layers, so nothing has to build the `stations` map. Give a layer name pattern with shell wildcards (capitals count), `"station_layers": "Town *"`, or a list of them: each matching layer is a station of that name. Where the layer name holds more than the station's, `name_after` says what text the name follows (the first place it stands): `{"match": "* Town * - *", "name_after": " - "}` makes the layer `B Town 2 - Mill` the station Mill.

- A station holds the switches and double crossovers on its layer. A layer with track but no switch gives the switches at the ends of its runs. Numbers are those after the plan overrides; a switch an override adds or moves is on the layer of the track it is set in.
- Layers that give one name make one station, also over several inputs; each input holds its own switches of it, so two inputs may use the same numbers. Such a station, or one whose switches lie on two bands, has a bar on each band, but a detail sheet is cut from one band: `detail` then stops, also when it draws every station by default. Name the others with `--station`, or list the sheets in `detail_sheets`. Set the key for one input, or in `sheet.preferences.json` for all; an input without it makes none.
- A station of that name in `stations` stands, and the layer's is not made. `station_side` and `station_tracks` take the made names as any other.
- Patterns are matched with the graph's districts: layer names from a `.any` plan (or what `--district-map` made of them), section names from a JMRI export. A run of track has one district, the one most of its pieces are on, so a layer that is nowhere the most of a run is not seen; put a switch or a whole run on it, or write that station by hand.
- The log names each station made, its layers and its switches. A pattern that matches no layer in any input that has it stops and lists the layers; a layer without the `name_after` text keeps its whole name, and the log says so.

### Helix tracks

`helix_style` is `box` (default) or `coil`, and `letters` inside a coil names the tag.

Two layer 3 preferences state a sheet's helix tags. `helix_tags` says which helix track gets which tag: a list of track names in tag order, `"helix_tags": ["Outer", "Inner"]` (Outer is H1, Inner is H2), or an object of track name to tag, `{"Outer": "H2"}`. A track it does not name takes the lowest free H number, in the usual order (that of the names drawn). The track has its tag on every band and detail sheet; a tag may be any text, though a long one does not fit the circle of `helix_style` `letters` and is then a label fault. `helix_tag_side` says where the tag stands with `helix_style` `coil`: `"beside"` the coil (where it stands without the key), `"above"` or `"below"` it. Give one word for the sheet, or an object by band (the first word of its title), by tag, or by tag on one band: `{"Upper": "above", "H2": "below", "Lower": {"H1": "above"}}`. The tag on a band counts before the tag, and the tag before the band. With the tag above or below, the words HELIX TO X stay with it, both centred on the coil: under the tag below the coil, between the tag and the coil above it. Above and below are as the reader sees them, also on a band turned by `rotate_bands`.

Both hold for the whole sheet: any input's preferences may give them, and they are put together, a band's tags one by one. In `helix_tag_side` a key starting with `_` is a note; in `helix_tags` it is a track name. With either key, `helix_tag_side` alone too, every helix track is numbered by its name in the plan. Without them a track whose plan name starts with `Track ` (drawn without that word), or an unnamed half of a turnback, gets the number after the last one, so its tag can change when a key is first set, also with `"beside"`. Tags are given before the layout and drawn before the names, mileposts and switch numbers are placed, so these keep clear of them, and page folding avoids a cut through one as through any label. The tag and its words reach as far as the next row, so what is drawn there within the words' width is hit: put them on the side where that row is free. A station bar or the band's title in their way stands 8 units further out. What a tag or its words land on is reported as a label fault, not refused, and with the tag above or below so is running over the page frame. These stop with an error that names the track, tag or band: a name that is no helix track, one track named twice, two tracks with one tag, a name that is no band or tag, a band without a helix tag, a tag that is not on the band given, a word that is both a band and a tag, two inputs that disagree, `helix_tags` with `helix_style` `box` (which draws no tags) and `helix_tag_side` with any style but `coil`. A tag on a piece of track that could not be drawn is said in the log. The Layout Editor and CATS panels draw no tags, so they do not change.

### Track names and turnbacks

The preference `track_labels` (layer 3, an object of track name to label) draws each named track's label in place of its name on every output: the sheet, the station detail sheets, the Layout Editor panel and the CATS desk, wherever a track name is printed or measured (its room in the columns, its label, a detail sheet's cut, the panel's name room and labels, the desk's labels). It is sheet-wide, as `helix_style` is: one input may give it for every input, and two inputs giving one track two labels stop, as do a key no track of the sheet has, a value that is not an object of non-empty strings, and two tracks that would draw the same text (a label and another track's label or name). Its keys are track names, so one starting with `_` is a name, not a note. The names themselves stay what the rest of the tool reads (routes, turnbacks, stations, the helix pairing between levels, block names and the desk's bindings). Helix letters (H1, H2, ...) follow the names drawn: every helix track of the sheet, the `helix` preference's and any an `end` edit makes, sorts by its label, then its name, so a track renamed and labelled with its old name draws byte for byte as before.

The preference `turnbacks` (a list of track names) makes each named track a turnback in every orientation the layout tries, so a sheet keeps its folds when new plan lengths would make another drawing cheaper. A name no track of the input carries, or one no orientation can turn back, stops.

A helix track whose ends on both levels are plan cuts (track ends the input graphs mark `cut` with the height the levels were parted at, the same on both; `schematic plan` marks none, so a tool that gives each level its share of the helix run writes them) carries the milepost count straight on with no `helix_length_in`: the levels' own graphs hold the whole run. Two cut ends at different heights stop. A length given for such a track is still added, and a helix track with an uncut end still needs one.

### Run lengths

`min_cells` `[a, b, cells]` and `shorten` `[a, b]` name a run by its two end switches. List the tracks the hint is for after them (`[a, b, cells, "S-3", "S-4"]`) when more than one track joins the two. A track with a joined name (`A / B`) may be listed by either part. The run stops, naming the hint, when a hint reaches no track, when one without track names reaches two tracks, or when a listed track is not reached. `keep_close` names runs the row search keeps on neighboring rows.

- `min_cells` also takes a track that ends at a bumper, as `shorten` does: `["20", "bumper", 5]` draws it at least 5 columns long, and `["20", "bumper", 5, {"leg": "C"}]` picks one of two by its leg (A points, B straight, C diverging).

The layer 3 preference `shorten` also takes a track that ends at a bumper, so a long lead can be drawn as a short spur: `"shorten": [["20", "bumper"]]`, or `["20", "bumper", "Lead"]` with the names of the tracks it is for when more than one track runs from switch 20 to a bumper; `["20", "bumper", {"leg": "B"}]` picks one by its leg (A is the points, B the straight leg, C the diverging leg; a double crossover has A to D), for tracks without a name. The switch is named by its number as drawn; its plan part number does too when no switch of the input is drawn with that number. `"bumper"` stands in place of the second switch. The track is drawn as one that is short in the plan: it gets no columns for its length, only those its slope and its name need (two level columns at least), so a long name still makes a long spur; a shorter label from `track_labels` makes it shorter. A track gets columns for its length only from 240 cm (8 ft) up, so a shorter one cannot be drawn shorter this way. The log says when the track is no shorter for the hint, because the name needs the columns or it is short already; other tracks may still be placed a little differently. Between two switches `shorten` leaves out the name's room too; to a bumper it stays, because the names of stubs side by side would lie over each other. Its length in the plan is not changed, so capacity and mileposts still count the real one. Like the rest of `shorten` it is read by the search itself, so numbers, track names, station bars and the fault report see the result, and now and then the band's rows come out differently (in about 3 of 100 made-up bands), which may make or clear a fault: that is reported, not refused. After `mirror`, `switch_side` and `row_offset` the track is still short. When `column_offset` slides or pushes its switch away from the bumper, the bumper goes along, so the track does not grow; with `keep_width` what stands in the band's outermost columns stays there, so a track to a bumper at the edge gets longer, or shorter by one level column, and there are fewer columns to take. These stop with an error naming the switch or the track: a switch the input does not draw, one with no track to a bumper (the message says where its other track ends lead: a helix, a connector or a cut end), one with several and no names, and a listed track that does not run from that switch to a bumper. (The message for several lists each with its leg and length.) A Layout Editor panel of a band that the hint changed can stop because a label finds no clean spot, as after any change to the band. A `shorten` that is not a list of such hints stops before the layout.

### Placing switches

`level_leg` `{"31": "B"}` names the leg a switch keeps level. It is a hard pin over the rules: a switch otherwise keeps its straight leg level, except where the main line or a yard ladder says otherwise.

A switch keeps its straight leg level by default (rule R8): its normal route is drawn level and its diverging leg slopes, unless the main (R5) or a ladder (R6) says otherwise, and except a loop's entry or return, a crossover's diagonal (a short track to another switch's diverging leg C) and the next switch of a ladder. A ladder is three or more switches linked from the same leg, and a track sloping into points drawn on a level straight leg (other than a ladder's link) gets one level cell first, so the switch does not sit on the diagonal. The `switch` edit takes `branch_leg` ("C", the default, or "B") for an added switch whose branch is its straight leg. Sheets whose switches the search had drawn diverging-level redraw; pin one back with `level_leg`.

These keys are applied in this order: `mirror`, `switch_side`, `row_offset`, then `column_offset` and `align_column`.

#### `mirror`

A layer 3 preference `mirror` draws everything beyond a named switch leg mirrored, west for east: `"mirror": {"20": "C"}` takes all that lies beyond leg C of switch 20 (A is the points, B the straight leg, C the diverging leg), so a branch runs back along the band. Every switch, track end and turnback in the part faces the other way; what was above stays above, and the switch named stays as it is. The track on that leg is then drawn as a turnback, or straight on where it was a turnback before. `{"20": {"leg": "C", "to": "31"}}` ends the part at a second switch, which faces as before with everything beyond it: each track from the part into switch 31 turns round too. What only the part joins to the rest of the band moves with switch 31 as one to rows of its own; else it stays where it is. The band is first drawn as if the key were not there; then the part is tried on other rows, the nearest first, and only the columns are placed again. The first arrangement is taken that has no more faults than the drawing without the key, no new fault between two tracks that did not move, and no more ends out of place (a declared west end, a helix side). When there is none, the one with the fewest new faults between tracks that did not move is taken, then the fewest faults, then the fewest ends out of place (`meet at one point` and `no room for a connector`, as under `row_offset`, count too). At most 200 arrangements of rows are tried, 100 on a band of 25 switches, 66 on one of 50, 50 on one of 75, and so on. So on a big band a fault can be left that the same part on a smaller band would not have; when the limit was reached and the drawing has more faults than before, the log gives both numbers. The search takes under a second on a small band. A part with many places to try (usually one with a `to`) took 1 to 5 seconds on a band of 24 switches and 5 to 20 on one of 48 to 96, once for each key. The rows of the rest of the band stay as they were relative to each other: no row is opened up for the part, so a fold in a crowded band may have to cross a track, which is reported, not refused. Several keys are applied in label order, and a part inside another is turned twice, so it faces as it did at first. `mirror` is applied before `switch_side` and `row_offset`, which read their switches on the mirrored drawing, and before numbers, track names, station bars and the fault report, which all see the result. A mirrored end that a plan override places (the west end, a helix side) is drawn on the other side, and the log says so. These stop with an error naming the switch: any other value; a number, in the key or in `to`, that no switch of the band has or that two share; a leg with no switch beyond it on the band; a part that joins back to the named switch (the error suggests a `to` where one ends the part); a `to` that is the same switch, is not joined to the leg or leaves no switch between; two keys at the two ends of one track; a track to be turned that is a crossover's diagonal, lies inside a three-way switch, is named in `shorten`, or is held as a turnback by `turnbacks`; a part that would make a track run round in a ring; and a part for which no arrangement of rows and columns can be drawn (`the mirrored part cannot be placed`, with the reason).

#### `switch_side`

A layer 3 preference `switch_side` draws a named switch with its diverging side the other way: `"switch_side": {"20": "above"}` puts the sloped leg of switch 20 above its through track (the leg drawn level), `"below"` puts it below. The band is first drawn as if the key were not there; then what hangs off the sloped leg moves as one, unturned, to the first rows clear of the through track on that side, and only the columns are placed again. Where that leaves more faults than the drawing without the key has, the part is also tried 1 to 8 rows further out, and the drawing with the fewest faults is kept, the nearest on a tie (the log says how many rows) (`meet at one point` and `no room for a connector`, as under `row_offset`, count too). This clears some faults, not all. The rows of the rest of the band stay as they were relative to each other, and a switch in the moved part keeps its own side unless it is named too. It is applied before `row_offset`, which can then put a turned switch further out, and before numbers, track names, station bars and the fault report, which all see the result. A passing siding leaves one switch and comes back at another, so name both (`{"1": "above", "2": "above"}`; naming one stops, and the error suggests the other). Where a crossover is drawn as one diagonal, name the half whose track stays: the other half turns with it, and the log says so. A side the switch is drawn on already changes nothing, and the log says so. A value other than `"above"` or `"below"`, a number no switch of the input has or that two switches of a band share, a switch that is not drawn with one leg level and one sloped (it has no diverging side), and a diverging track that joins back to the through track any other way (a loop) each stop with an error naming the switch. A side that still causes a fault (the moved part now lying on another track) is reported, not refused. "Above" and "below" are as the band is laid out: on one that `rotate_bands` turns, they swap.

#### `row_offset`

A layer 3 preference `row_offset` puts a switch, and what hangs off it, further out: `"row_offset": {"20": 1}` draws switch 20 one row further from the track its entering slope leaves, on the side the rules already chose. The slope is drawn that many rows longer, at 45 degrees (so that many columns longer too), and every track, switch, bumper and turnback beyond the switch moves with it, in rows and along in columns. The band is first drawn as if the key were not there, then the part is moved on those rows and only the columns are placed again (under the column rules the search settled with, again from none, and again with everything that did not move held at its column distances, keeping the one with fewer ends out of place, then fewer new faults between two tracks that did not move, then fewer faults in all; two tracks that now meet end to end at one point without joining, and a connector's circle left without room on its row, count as faults here and are reported as `meet at one point` and `no room for a connector`): which way the switches face and the rows of the rest of the band are the same with the key and without (unlike `min_cells`, which re-folds the band), and the fault report, station bars and labels see the moved part. Whether a switch can move is judged on that drawing. A value is a whole number from 1 to 8; a negative one is refused (the search already draws a slope as short as the rules allow). A switch no sloped track runs into (it is on the row of the track it joins, such as a switch on the main row), a number that no switch of the input has, a number that two switches of a band share, a switch with two sloped tracks into it whose value does not say which (`{"20": {"rows": 1, "from": "14"}}` moves it away from the track from switch 14; the error names both switches), and one whose far side joins back to the slope (a loop) each stop with an error naming the switch. As with other pins, a value that causes a fault is reported, not refused: as a rule the moved part now crosses or lies on another track. A fault between two tracks that did not move comes from the columns being placed again; a drawing without a new one of those is kept where one of the three has none (and puts no more ends out of place), even when that leaves more faults on the moved part, and one that is left is reported like any other. A number that switches of two bands of one input share moves both, and the log says so.

#### `column_offset`

A layer 3 preference `column_offset` slides a named switch along its run: `"column_offset": {"20": 3}` draws switch 20 three columns further right, `-3` three further left, and `"right"` or `"left"` puts it at that end of its run, next to the switch there. The run is the track at the switch's points and the track on its level leg: one grows as the other shrinks. What only the sloped leg joins to the band moves with the switch as one; a sloped leg that joins the band again (a siding) grows or shrinks too. The other half of a crossover drawn as one diagonal, or of a three-way switch, slides along with it, and the log says so. With a number the switch moves exactly that far. What is in its way, on any row, is pushed along only as far as it must go, so spare columns are used up first and the band grows wider only when they run out. `"right"` and `"left"` push nothing, so everything else stays where it is; the log says how far it went and what stopped it, or that it was there already. The tracks a named switch slides along may be drawn shorter than their length calls for, down to what their names, slopes and `min_cells` hints need. No row changes, and what lies on each row keeps its order, so a drawing without faults gets none; one that has a fault may get another beside it, which is reported, not refused. It is applied after `mirror`, `switch_side` and `row_offset`, so columns are counted on the drawing those left, and before numbers, track names, station bars and the fault report, which all see the result. Several numbers act together: a switch that hangs off another named one moves by both. Two switches that each move the other, such as the halves of one crossover, cannot both be named: that stops, naming both. Switches sent to an end go after the numbers, the one furthest along first, so two on one run end up side by side. When a label needs more room and the wider drawing cannot take the numbers, the drawing before it is kept and the log says so. These stop with an error naming the switch: any other value (a number is whole, 1 to 50 or -1 to -50); a number no switch of the input has or that two switches of a band share; a switch that is not drawn with one leg level and one sloped; a switch whose points are reached by one diagonal, which cannot be drawn longer (name the switch at its other end); and two numbers that would put switches too near each other. On a band that `rotate_bands` turns, right and left swap. A Layout Editor panel of a band that the key moved can stop because a label finds no clean spot, as after any change to the band; another value or the panel's own label preferences may clear it.

A `column_offset` value can keep the band's width: `"column_offset": {"19": {"columns": 1, "keep_width": true}}` draws switch 19 one column further right, and the tracks beyond it give up the column, where the plain `1` may make the band a column wider and so rescale the sheet. What stands in the band's outermost columns stays there and nothing passes it, so the run on one side of the switch grows by what the tracks on its other side lose. Spare columns are used up first. Then the tracks up against the edge, stubs too, are drawn shorter, down to what their names, slopes and `min_cells` hints need, and one level column at a bumper; a helix end or a cut end keeps one column more than a bumper, and a connector its one short cell. When that is not enough it stops, naming the switch and how far it can go. Because the outermost columns are held, it can also stop where the plain number would not widen the band, so the plain number may still fit. The rest is as for a plain number: it is exact, rows and the order along each row stay, and it is applied at the same point. Several such values, and plain ones, act together: the width kept is the one the plain numbers leave. On such a band a switch sent to `"right"` or `"left"` also stops where the band would change width. Only the columns of the band are kept: a label that finds no room may still lengthen a run, and the log says so. A Layout Editor panel of a band whose tracks were shortened this way can stop for lack of a clean label spot. `"keep_width": false` is the plain number, and `"right"` and `"left"` do not take the object form.

#### `align_column`

A layer 3 preference `align_column` draws a switch of one band in the same column of the page as a switch of another band: `"align_column": {"20": "5"}` puts switch 20 straight above or below switch 5. The switch in the key moves, the one in the value does not. It slides along its run as `column_offset` slides one, by the number of columns that brings it nearest, and what hangs off its sloped leg goes along, as does the other half of its crossover. Every other switch stays in its column unless it is in the way: then it is pushed only as far as it must go, and switches that stood in one column stay in one where there is room. Spare columns are used up first, down to what the names, slopes and `min_cells` hints need at the width the columns are drawn at (long tracks ahead of the switch may be drawn shorter), and the band grows wider only when that is not enough. No row changes and the order along each row stays, so the two tracks of a passing siding keep apart and a drawing without faults gets no crossing. A switch that hangs off another one that `align_column` or `column_offset` moves goes along with that one first, and then slides by what is still missing. Bands do not start at the same place on the page, so part of a column is usually left; the whole band is drawn that much further left or right, half a column as a rule and never more than one. The log says how far the switch and the band went. The place on the page counts `band_align`, `band_shift`, `band_cell`, `equal_width`, `band_width` and `rotate_bands`. Where several bands have a switch of that number, say which: `{"20": {"switch": "5", "band": "Upper"}}`, the band by its title or the first word of it. The two halves of a crossover usually share one number; say which half by what a track joins it to, in the key or in the value: `"20@30"` is the switch 20 joined to switch 30, and `"20@East Lead"` the one on the track named East Lead (the form that the `edits` overrides take). The name may be any name the track has in the plan, or the one it is drawn with, and the other switch may be on another level. No alias or plan part number is needed, though a plan part number does as well. `column_offset` and the other placement keys do not take this form. The key may stand in an input's preferences (it then names switches of that input) or in `sheet.preferences.json`; a number it names on several bands is lined up on each. Several keys act together, also in a chain (20 with 5, 7 with 20). It is applied once every band is laid out, after `mirror`, `switch_side` and `row_offset` and together with `column_offset`, whose switches still end up exactly as far along as they say, and before mileposts, numbers, track names, station bars and the fault report, which all see the result.

Two things are reported, not refused, as `not in line` in the fault report and the log. A band can be shifted once only, for its first key in label order, so a second switch of the band can be up to half a column off where the columns of the two bands are not equally wide (`equal_width`, `band_cell`) or it is lined up with a third band. Where two bands each have a key that names a switch of the other, a band with only one key can end up as far off. And page folding cuts a band into rows that each start at the left, so a pair with a switch on a folded band is not in line as a rule. These stop with an error naming the switches: any other value; a number in the key that the input does not have, or in the value that no input has; a number that two switches of a band share (the message gives the forms that tell them apart, as `20@30`); such a form that reads two ways; a value on several bands with no `band`, on the same band, or on a band that does not have it; a switch that `column_offset` names too; two switches each lined up with the other; a switch that `column_offset` could not slide, or not so far, with its reason; and a switch that stays more than half a column off however far it slides, because what it is lined up with, or its band's place on the page, moves as much (a band held at the left or right by `band_align`, say): line up the other switch instead, or give the `band_shift` that the error suggests. When a label needs more room and the lengthened drawing cannot be lined up, the drawing before it is kept and the log says so. A Layout Editor panel and a CATS desk take the slid columns, but place their bands by their own rules, so there the two switches need not be in line; a detail sheet shows one band only. As with `column_offset`, a panel can stop because a label finds no clean spot.

## Detail sheets

`schematic detail` draws one station, or a named group of switches, as its own larger sheet, cut from the same solved drawing as the overall sheet so the two agree: same order of tracks, same lengths, same capacity counts and masts. Tracks that leave the cut end in an arrow reading `TO <station>` or `TO SW <number>`. Sheets come from the `detail_sheets` preference (name to switch numbers, which may overlap stations) when present, else the `stations` preference, all of them by default. Stations may overlap; `station_tracks` (plan overrides) limits a station's car total to listed tracks and `station_side` (preferences) puts its bar above or below the band; the object form (`switches`, `tracks`, `side`) also reads. A sheet shows a bar and car total for each station that lies wholly inside it; `detail_max_scale` (default 2) sets how far a sheet is enlarged. One selection writes a file, several write a folder of `<station>.svg`.

Each detail sheet's title block carries the date and revision of the sheet it is cut from (the `date` and `revision` of the last input, which sets the page), whichever input its band comes from, so a station sheet can be matched to its schematic. It has no sheet number.

Detail sheets (never the overall sheet) draw a square bracket across the tracks at the outer ends of each control point whose switches are all on the sheet, and its quoted name. All a control point's switches must be on one band, or the command stops and names it.

## Layout Editor panel

`schematic le` writes the panel alone. `schematic tables` writes the same drawing with the beans it binds to.

`schematic le` writes a JMRI Layout Editor panel (one `<LayoutEditor>` element) that looks like the sheet: every band stacked on one panel, straight rows, yards leaving at the drawn slopes and running level, every corner rounded by a circular arc, each turnback a half circle, helix ends marked by a circle and connector letters in a circle, with switch numbers, track names, station names and band titles as labels and a block contents icon per block (the train in it), each placed in a clean spot sized as JMRI draws it (the label layer; `le_labels` options, a run with no room for one stops and names it). One grid unit is 36 pixels (`--cell`, `--row`), or `--fit WIDTHxHEIGHT` shrinks the grid until the panel and its window frame fit a window that size, so it opens at 100% zoom (fonts keep their size); with the `equal_width` preference a narrower band is stretched along its length as on the sheet. It writes turnouts (right or left hand as drawn, the drawn straight leg as leg B and `continuing` set so the normal route stays on the band's leg B), a double crossover as a DOUBLE_XOVER, two switches of one number (labelled alike, or lettered A and B) joined C to C, or halves lettered A and B joined B to C, as one single crossover closed on both through tracks, track segments with `mainline` set from the main route (Layout Editor draws main track wider), anchors, end bumpers, and a hidden track segment joining each connector letter and helix track that appears on two drawn bands, so the panel is one connected railroad. `--names` binds it to existing JMRI objects: by band key, turnout names, OS blocks, the normal leg, each track's blocks in order (a track with several blocks is cut at their real lengths when `lengths` gives them, so a throat block sits at its own end, else into equal lengths), the leg each switch takes as Layout Editor leg B (`leg_b`, so an old panel's leg letters hold), an old panel's idents for its turnouts, boundary anchors, end bumpers and one-segment blocks (`idents`, so it can replace that panel), and masts by the facing and protected blocks they should resolve to, so each lands in the slot JMRI reads them from, with an icon on the right-hand side of the train. The CATS mast rules carry over: the boundary anchors of one control point's masts slide along their own track, between the same two blocks, so each direction stands in one column (a gantry), and each icon takes its clearest spot, off turnouts, other icons and labels; without it, blocks are named after the tracks and turnouts are left unnamed. It writes no sensors or block beans: add the turnouts and blocks to the tables file the panel goes into, close JMRI first, and check the panel with Layout Editor's Check menu once it loads. The mapping is in [`skills/schematic-maps/references/le-panel.md`](../skills/schematic-maps/references/le-panel.md).

The mapping is in [`le-panel.md`](../skills/schematic-maps/references/le-panel.md).

### Names file

`--names` is an object by band key:

```json
{"Main": {"turnouts": {"node": "turnout name"}, "os": {"node": "OS block"}, "normal": {"node": "B"},
          "blocks": {"strand id": ["block"]}, "lengths": {"block": 120},
          "masts": [{"mast": "name", "facing": "block", "protects": ["block"]}],
          "joins": "own", "leg_b": {"node": "C"}, "shared_turnouts": ["turnout name"],
          "xover_blocks": {"node": "one"},
          "idents": {"turnouts": {}, "boundaries": [], "ends": {}, "segments": {}}}}
```

A mast entry may also hold `kind` (`anchor`, `end bumper` or `turnout`), `hidden`, `icon`, `or_join` and `leg` (`normal` or `diverging`). `joins` is `own`, `other` or `none`. The full rules are at the top of [`schematic/le.py`](../schematic/le.py).

### Blocks, crossovers and masts

A double crossover is a block per corner by default, on both panels. The Layout Editor gives each band leg's corner a block, `OS <number>a` to `OS <number>d` (its OS block's name and the leg's letter), so JMRI records no through path between the two legs on one side and Signal Mast Logic discovery pairs no masts across it. The CATS panel gives each corner the same names and the middle of its X a block of its own, `OS <number> X`, with no detector unless the bindings give it one; its X is drawn two cells deep, as with `corners` before. `xover_blocks` (Layout Editor) and `corners` (CATS) still name them. For the old single OS block, give `"xover_blocks": {node: "one"}` (Layout Editor; an `os` name then names that block) and `"corners": "one"` or a `block` (CATS); the log says each crossover drawn as one block. An `os` name for a double crossover with no `xover_blocks` entry stops, since it could mean either. Both panels stop alike when a default corner or middle block is another block's name (a given or bound name, another switch's default OS block such as switch 6a's `OS 6a`, or a track's name) or another double crossover's default (two of one number): name the corners. One CATS switch key that gives `corners` to two double crossovers stops too (bind each by `LABEL/ALIAS`), and so does any name two CATS blocks would share, naming both. A double crossover with no number takes its node id in place of the number (`OS <node>a`, `OS <node> X`) on both panels, as Layout Editor OS blocks do. Panels with a double crossover not named either way redraw, and masts or bindings that named its `OS <number>` block need the corner names or `"one"`.

A band's names may give a double crossover a block per corner (`xover_blocks`, by band leg; the four must differ): with one or two blocks JMRI records a through path between the two legs on one side, and Signal Mast Logic discovery then pairs masts across it.

A Layout Editor mast may name the turnout leg it stands on (`leg`: normal or diverging), for two masts with one facing and protected block, as at the two ends of a balloon loop; and `le_labels` may list `optional_block_contents`, blocks whose contents icon is left out (and logged) when no clean spot is left for it; and a band's names may say `"joins": "none"` to draw its connector and helix ends unjoined.

A single crossover's halves are paired by switch number, and halves lettered A and B may join by leg B. Halves are labelled alike (`7` and `7`), or lettered A and B, as the prototype letters crossover halves (`7A` and `7B`: the number with one letter after its last digit). Two switches of one number joined directly by one track are one single crossover when that track runs leg C to leg C (labelled alike without a letter, or lettered one A and one B), or leg B to leg C for halves lettered A and B. That track is each half's link (thrown) route, and the half's other leg B or C is its normal (closed) route, on its through track. Halves joined C to C have link C and normal B. A half laid with its straight route on the crossover's diagonal joins by its leg B, so it is normal on its leg C. The Layout Editor draws such a pair as one RH_XOVER or LH_XOVER, closed with both halves on their through tracks and labelled with its number (`7`); lettered halves joined C to C, two plain turnouts until now, are drawn that way too. A half drawn as a plain turnout (no room, more than a row deep, not on two level tracks, or `split_crossovers`) is normal on its through leg, the CATS panel makes that leg the half's normal route (a CATS binding's `normal` still overrides), and the solver's R8 keeps that leg level rather than leg B. The level cell a track gets before points drawn on a level straight leg still goes by leg B, so a half joined by its leg B gets none and sheets keep their columns. Since one turnout name with Closed on both through tracks means a half joined by its leg B is Closed on its own diverging route, both panels log `<half> is laid straight on the crossover's diagonal: wire its machine reversed so Closed lines the through route` for each such half. Lettered halves keep an OS block each on both panels (`OS 7A`, `OS 7B`); halves labelled alike share `OS 7`. `tight_crossovers` and `split_crossovers` name a lettered crossover by its number.1.42): their letters are ambiguous, and the log says so. Two switches stay two switches when they are joined at a points (leg A), joined leg B to leg B (back to back on one through track), joined B to C but labelled alike, or not joined. Lettered halves joined by more than one track (a run-around or passing track), with ambiguous letters (two `7A`s joined C to C or B to C, or `7` and `7B`), more than two lettered switches of one number, or a half that would pair with two switches are not paired either; the log says which, and nothing in the pairing stops a run. Two crossovers under one number on a band (`7`/`7` and `7A`/`7B`) are logged, and stop only a `split_crossovers`, `tight_crossovers` or `le_crossover_pairs` entry that names that number.

On a band with a crossover run (`le_crossover_angle` or `crossover_run`), a single crossover squeezed for room (drawn short of its run by more than 1 px, `XOVER_ROUND`, whole pixels against whole pixels, so a rounding remainder never counts) gets that room the way `le_crossover_pairs` does: its east half and every switch and end at or east of its column (but the band's east edge) slide along the rows, in the rounds that let in mast and name room, until it is no longer squeezed; the log names it by its halves' labels and says how far it slid and its angle (`P.crossover_slides`, by band and track id). The slide never stops a panel: a crossover whose shortfall does not shrink from one round to the next, whose slide would turn a track round or cross lines, whose halves stand in one column, or that has not settled when the rounds run out is drawn squeezed, with the usual `no room for` line and a line saying why it was not slid (one whose slides cannot be undone without such a fault keeps them, logged). A roomy crossover is not changed. On a band with a crossover run, `no room for` is logged in whole pixels and only for a crossover still squeezed past 1 px: one rounded onto its run, or slid until it settled, is not logged as having no room. The run is per row deep, so a crossover two rows deep is drawn as two turnouts on its one turnout name (a JMRI single crossover would take four runs of each track), its diagonal set to the angle leg to leg. `le_crossover_pairs` stays for plain turnouts of different numbers.

A single crossover drawn as two turnouts on its one turnout name (no room, more than a row deep, not on two level tracks, or `split_crossovers`) is numbered once on the Layout Editor panel by its crossover number, as one drawn as an RH_XOVER or LH_XOVER is (`7`, not a half's `7A`); `numbers_below` names it by that number too.

A three-way part in the plan is drawn tight and split on the Layout Editor panel without a preference. The plan reader keys each junction by the export's turnout ident, and AnyRail exports one three-way part as two turnouts `TO_3W<id>-1` and `TO_3W<id>-2` joined by a short track (other keys that merely end in `-1` and `-2` are no three-way part); when each half is in a single crossover of its own, those two crossovers are drawn as `tight_crossovers` and `split_crossovers` naming them would draw them, the crossover holding half 1 first, and the log says so (`<band>: three-way part <part>: crossovers 7 and 8 drawn tight and split`). Like those arguments it applies to a panel at a given grid on a band with a crossover run (`crossover_run`, or its `le_crossover_angle`); a fitted panel, a band with no run, and a part with only one half in a crossover are drawn as usual and logged, and on a fitted panel or a band with no run the part is not checked.

A block drawn on two bands (a helix track joined as one block, as the default names give it and a names file may too) has its block contents icon placed on its own band only, the band `block_band` gives it, so that band's extent and `le_title_clear` do not reach into the other band.

### Labels

The label options are the `le_labels` preference, for the page or a band: `switch_prefix`, `switch_size`, `switch_bold`, `station_size`, `station_gap`, `block_contents`, `block_contents_size`, `block_contents_text`, `block_contents_short`, `names_last`, `names_first`, `name_columns`, `name_steps`, `lamp_columns`, `lamp_size`, `numbers_below`, `optional_block_contents`, `crowded_block_contents`, `extra_steps`, `extra_follow`, `hidden_names` and `faults_left_out`. `names_last`, `names_first`, `hidden_names`, `extra_steps` and `extra_follow` are set per band only. `faults_left_out: true`, on every band, leaves out and logs a label or icon with no clean spot where the run would stop. Each option is described at the top of [`schematic/le_labels.py`](../schematic/le_labels.py).

The Layout Editor label layer takes `station_size` and `station_gap` options (`le_labels`, a band's or the page's): the bold size of the station names. Unset it is 10. A larger size is placed and checked at that size like every other label (clear of track, turnouts and other labels, sliding along the band as before); the room the drawing keeps for station names, and so the drawing itself, does not change. With it, `station_gap` (default 2, the gap between any two labels) keeps each station name that many px from every other, so two neighbours do not read as one name; the final check holds them to it.

A plain turnout's switch number on the Layout Editor panel has two more kinds of spot. It may stand in its frog: the wedge between its two legs past where they meet, the box against either leg and a few pixels off it. And it may stack further out on a side, past a mast icon or label that stands above or below the turnout in the column the number would take, centred on the turnout or over what it stacks past. Both are tried after the spots around the turnout at the same distance, ranked by their own distance, so the old spots keep their order and a number found clean nearer keeps its place; both are judged like any spot (clear of track, the other leg and every box, no nearer another turnout). A crossover drawn as one crossover keeps its number around the crossover; one drawn as two turnouts on its one name (split names) may take these spots like a plain turnout. A switch in `numbers_below` gets only the new spots below its turnout, so a frog or a mast above does not take its number above the turnout before the old spots below it further out.

On a band with `names_last`, a track name that would be left out makes room where it can: it takes its first spot that only placed block contents icons keep from being clean when each of those icons finds another clean spot (at its full reserve, else its short one) or makes room the same way one step further. Only then may switch numbers and other names move like that too. Before a left-out name is put first in a later round (the lead), an item that round leaves with no spot may make room the same way. Each move is logged ("room made"), nothing is ever left out or moved for nothing, and a name with no such spot is still left out. Placing by band, only the band's own items move: what an earlier band placed stands where it is, like the drawing. Two track names with one text on a band are still two items, each moved on its own.

A band's label options take `names_first`: track names that `names_last` leaves in their usual place, before the block contents icons, and that must be placed. Each sits next to its own track and the icons near it take the next clean spots. A name on no track of the band stops.

The label option `name_steps` (a band's, groups of track names) centres each name the same distance in from the west end of its track's level run, half the shortest run in its group, so the names of a fan of tracks step with the tracks' ends.

`le.panel(..., mast_room=[band key, ...])` lets a band's drawing out along its rows where a mast's icon has too short a straight before its boundary, or no clean spot there (sloped lines through a switch keep their slope, so no switch changes shape); and a `names_last` name (or an `optional_block_contents` icon) left out is tried again first, kept there when every other item still finds a spot.

`le.panel(..., name_room=[band key, ...])` lets a band out in the same pass where a named track's straight is shorter than its name, while the band stays no wider than the widest band, so a crowded band with width to spare places its names.

A helix end's "HELIX TO" label that lies on a track beside its circle goes above the circle, else below it (logged); a label clear at its own spot is drawn as before. `le_labels` may list `crowded_block_contents`: blocks whose contents icon, when no clean spot is left, is drawn at its first spot anyway, overlaps allowed and logged (the check passes it over), where `optional_block_contents` would leave it out.

### Layout Editor preferences

These are read by `le` and `tables` only. Their full forms are in [`le-panel.md`](../skills/schematic-maps/references/le-panel.md).

Layout Editor geometry knobs are preferences, read only by `le` (`schematic/le_prefs.py`): a band's `le_shift` (part of a band moved whole columns along), `le_longer_straights` (a track's straight lengthened at one switch by moving its bend) and `le_crossover_angle` (every crossover at one angle), the page's `le_title_clear` (gaps between bands that fit the drawing, with `band_bottoms` for a caller's own items) and `le_stretch` (`le.stretched` and `le.check_stretch`, for a panel widened to a window's shape), and a band's `le_labels` `extra_steps` and `extra_follow` (caller's items stepped along one slope). See [`skills/schematic-maps/references/le-panel.md`](../skills/schematic-maps/references/le-panel.md).

The Layout Editor panel takes its drawing adjustments as preferences (`le_shift`, `le_longer_straights`, `le_crossover_angle`, `le_title_clear`, `le_stretch`, and `extra_steps`/`extra_follow` in `le_labels`), checked before drawing; see [`references/le-panel.md`](../skills/schematic-maps/references/le-panel.md).

Four more `le.panel` arguments can be set as a band's preferences: `le_tight_crossovers`, `le_split_crossovers`, `le_mast_room` and `le_name_room`. They apply to a panel at a given grid, as `le_crossover_angle` does. A fitted panel draws without them and logs that, and setting both the argument and the preference stops the run. Two page preferences are new for callers: `le_window` (`[width, height]` of the window a panel opens in, read with `le.window(page)`) and `le_row` (the px rows a caller draws at, read with `le.row(page)`; `le.ROW` when not set).

A band's label options can also be set as the band preference `le_band_labels` (`{band: {le_labels key: value}}`), for a preferences file that sets the page and several bands at once, where a flat `le_labels` reaches all of them. A band's options are the defaults, then the page's `le_labels`, then the band's own `le_labels` and its `le_band_labels` entry; a key set in both of the band's own stops (in a file that sets the page and its bands, set a key flat for every band or per band, not both). A new band label option, `hidden_names`, lists track names the Layout Editor panel leaves off: no label and no room kept for one, while the name still names the block and joins a helix, and the sheet keeps it. A listed name on no track of the band stops.

`le_crossover_pairs` (`{band: [[switch, switch], ...]}`, also `le.panel`'s `crossover_pairs`) names two plain turnouts of different numbers, joined by one track, that are one crossover on the ground: that track crosses at the band's `le_crossover_angle`, the east switch and everything east of it (but the band's east edge, so the band keeps its width) slid along the rows to give it, in the same rounds that let in mast and name room; `P.pair_angles` and the log give each pair's angle.

A crossover drawn tight beside one drawn as turnouts is bounded by those turnouts' legs; a split crossover's moved half is checked along its track, so one slid past its far end stops; `split_crossovers` work with `fit`; a double crossover takes a `crossover_run` shorter than as drawn; a crossover rounded to whole pixels past its room is logged (over 1.5 px it stops); and a `lamp_columns` track with no level piece at its column stops naming the track. Known limit: a double crossover's room does not reserve its far switch's leg; the run stops (a track shorter than its switches' legs) if that leaves a track too short.

A track end joined to another band is an anchor numbered among the end bumpers (`AGE<n>`), not among the other anchors, so joining bands renumbers nothing else of either. A panel built before then numbered those ends `AG<n>`, so the generated `AG<n>` idents of the anchors after them change: a saved reference to one of those (a script, an audit, a contract naming a generated ident) must be read again from the new panel. Given idents (`idents`) are unaffected.

## CATS panel

`schematic cats` writes a CATS Designer panel (XML) from the solved bands, so a dispatcher panel starts from the same track as the drawing. Each schematic grid unit is two CATS cells, so every 45 degree leg lands on whole cells and each track has a free row below it for its name. Bands stack top to bottom; `--band` keeps the bands whose title starts with the text. It writes the track, switch points with two routes (normal is leg B, or a single crossover half's through leg), a double crossover as its X with a crossing edge, turnbacks as a vertical run, one block per track and one OS block per switch, switch numbers and track names as labels, and logical joins for connector letters and helix tracks that appear on two drawn bands. A turnback joining two differently named tracks is two blocks, parted in the middle of its run. Every block boundary edge names its block in full. Compress Screen and Automatic Wrapping are turned off in the file.

CATS draws every cell at a fixed 30 pixels and has no zoom, so a panel two cells per unit is often wider than the dispatcher's screen. `--cells-per-unit 1` draws one cell per grid unit, half the size each way, with one empty column on the left: names go on the track (over or under it in its own cells; a yard's parallel tracks are named in one column), each label is placed where it covers no track line, signal or other label at the 30 pixel grid, and a connector or helix label sits beside its end on its own row (else over a connector's or under a helix track's last level cells), without "(JOINED)". OS blocks end a whole step past the points where the track allows, else one cell (mid-slope). Bound masts' gaps slide along their own tracks, between the same two blocks, so a control point's masts stand in one column per direction (a gantry) and out of switch cells. Each mast is then drawn at its clearest spot: lamps pointing the way of the move, on its right-hand side, clear of track, points and other masts. The rules and the renders behind them are in [`skills/schematic-maps/references/cats-signals.md`](../skills/schematic-maps/references/cats-signals.md). To keep the OS blocks of switches joined by a one-unit level track apart, that grid column gets a second cell (a slope across it takes the extra cell as level track at a bend); a column that cannot widen (a one-row slope from points to points crosses it) is logged and its switches share an OS block. `--fit COLSxROWS` stops the run when the panel shows more cells than that: 63x36 for a 1900 x 1200 screen, allowing about 100 pixels for the menu and title bars.

A double crossover takes switch routes in the bindings (one turnout moves all four points: B along the through tracks, C into the X), and `panel(..., helix_blocks="apart")` (`--helix-blocks apart`) makes a joined helix track a block on each band, parted at the join, where the layout's detection parts there.

Without `--bindings` the panel has no sensor or turnout bindings and no signals; add them in the Designer.

`--templates-from DESK.xml` copies the `SIGNALTEMPLATE`, `JMRINAME` and `COLORDEFINITION` elements of an existing CATS panel, so the masts' templates and the IOSPECs' device prefixes resolve and the colors match (CATS paints a block with no occupancy sensors in its DARK color, gray by default). A mast naming a template the panel has no `SIGNALTEMPLATE` for stops the run, and `signal_logic` does not change copied templates.

The cell rules are in [`cats-grid.md`](../skills/schematic-maps/references/cats-grid.md), the mast placement in [`cats-signals.md`](../skills/schematic-maps/references/cats-signals.md).

### Bindings written by `tables`

`schematic tables --cats-bindings b.json` writes the bindings of the same turnouts, sensors and masts. Run both commands again when the plan changes.

- The blocks and the closed leg of each switch are those of the Layout Editor panel. A track too short for a block of its own between its neighbours gets more cells. The middle of a double crossover (`OS 6 X`) has no detector.
- CATS reads a switch from its turnout's state in JMRI: from the sensors given as `feedback`, or the last command where there are none.
- The CATS panel holds the signal templates its masts use: `single` and `double` for the `basic` signal system, and one named as the JMRI mast type for the others. With `--templates-from` they come from that panel instead, and `signal_logic` does not change them. Hidden masts are left out.
- CATS reads internal, MQTT and LCC names as JMRI writes them. Load the tables before the CATS panel. The bindings hold `"initial_refresh": true`, which turns on CATS's *Initial Refresh*: CATS then reads every sensor and turnout when it loads the panel. Without it a block already occupied, or a switch already thrown, shows only after it next changes. Bindings written before this key was added need writing again.

### Bindings file

```json
{"switches": {"3":   {"block": "OS Switch 3", "normal": "B",
                      "routes": {"B": {"ROUTECOMMAND":   {"DECADDR": "12", "JMRIPREFIX": "IT", "USER_NAME": "Switch 3", "command": "close"},
                                       "SELECTEDREPORT": {"DECADDR": "12", "JMRIPREFIX": "IT", "USER_NAME": "Switch 3", "command": "close"}},
                                 "C": {"ROUTECOMMAND":   {"DECADDR": "12", "JMRIPREFIX": "IT", "command": "throw"}}}},
              "7/7b": {"block": "OS Switch 7b"}},
 "blocks":   {"Main": {"name": "Track Main", "station": "Main", "discipline": "CTC",
                       "occupied":   {"DECADDR": "40", "JMRIPREFIX": "IS", "USER_NAME": "Main occupied", "command": "close"},
                       "unoccupied": {"DECADDR": "40", "JMRIPREFIX": "IS", "command": "throw"}},
              "3-5":  {"name": "OS Switch 3"}},
 "masts":    {"12C":  {"name": "Mast 12C", "template": "double", "pantype": "LAMP2"}}}
```

- **signal_logic**, `"jmri"` (the default) or `"cats"`, as in the plan overrides; `schematic tables` writes it.
- **initial_refresh**, `true` or `false` (the default): whether CATS reads the devices when it loads the panel (Initial Refresh, which has no menu item in CATS 3.1). `schematic tables` writes `true`.
- **switches**, by label, or `label/alias` for one of several switches with that number (a key that is not a whole label splits at its last `/`; labels compare as text): `block` names its OS block (or, for a double crossover, `corners` names a block for each leg A to D and `X` the middle, by default `OS <number>a` to `d` and `OS <number> X`, and `"corners": "one"` or a `block` makes it one OS block; see [Blocks, crossovers and masts](#blocks-crossovers-and-masts)) (switches of one number given different blocks keep apart; switches given one block name share one block, and that name is never suffixed or shared with another block), `normal` picks the CATS normal leg (default B; for a single crossover half, its leg that is not the link to the other half), `label` replaces the number shown at its points (such as 23A and 23B for the two halves of a crossover), and `routes` gives each leg's IOSPECs (`ROUTECOMMAND`, `SELECTEDREPORT`, `NOTSELECTEDREPORT`). Double crossovers take a `block` or `corners`, not both.
- **blocks**, by the panel's block name (after the switches' `block`s): `name` renames it, so a short track between two switches can join one of their OS blocks. Blocks end up as one only when the bindings name them all (a block keyed in `blocks` or named by a switch `block` keeps its own name); renaming onto a block the bindings do not mention stops the run, and each merge is reported; `station`, `discipline`, and the `occupied` and `unoccupied` IOSPECs.
- **masts**, by the name in the signals layer, field or planned (virtual masts are not drawn): `name` is the SECSIGNAL text (the layout's mast name), `template` the physical signal template, `pantype` the panel lamp (default `LAMP` and the head count). Each mast goes on the block boundary nearest where it stands on its run, on the edge of the block it protects (the side its move is heading for), facing out of that block, on the right-hand side of the move.
- **tracks**, and a mast's `place`, are written by `schematic tables --cats-bindings`: the block each track is in, by track id, and where a mast stands, which then needs no entry in the signals layer.
- An IOSPEC holds `DECADDR`, `JMRIPREFIX`, `USER_NAME` (also `JMRIDEVICE`, `EXIT_CMD`, `DELAY`) and its `command`, `close` or `throw`. Keys starting with `_` are notes. A name the panel does not have, or an unknown field, stops the run.

### CATS preferences

A CATS panel's choices can be set as page preferences, read by the command's `cats` and by scripts through `cats.options(page, bands)` (`schematic/cats_prefs.py`): `cats_cells_per_unit` (as `--cells-per-unit`), `cats_helix_blocks` (as `--helix-blocks`) and `cats_window` (`[width, height]` in px, as `--window`). `cats_window` also fits the panel to that window: it takes out level columns past the cells it shows and then stops when the panel shows more, as `--fit` does, counting CATS's own frame, title, menu and status lines (`cats.CHROME`, 20 x 100 px). Setting an option and its preference both stops, as does a `cats_` key no panel reads, or one a band's own file holds with another value.

Two more CATS page preferences set the rows between bands: `cats_band_gap` (empty rows between a band's lowest cell and the next band's title; 2 on a compact panel, 3 else) and `cats_title_gap` (empty rows between a band's title and its top track; 1), also `cats.panel`'s `band_gap` and `title_gap`. Fewer rows than the defaults need a compact panel (`cats_cells_per_unit` 1), whose labels are placed around them and their clashes logged.

`schematic cats --fit` also takes out level columns past the cells it allows (as the `cats_window` preference does), then stops if the panel still shows more; before, only the preference trimmed. When gaps need a compact panel, the command's error names the gap preferences and where the scale came from (`--cells-per-unit` or `cats_cells_per_unit`); scripts can run the same check with `cats.check_gaps(scale, band_gap, title_gap, names)`.

### Desk faults

`cats.faults(P, fit)` lists a finished CATS panel's desk faults by their cause, one line each: two blocks landing in one cell (a block boundary on a switch's points, on a crossing, or where two blocks in one cell reach one edge, which CATS cannot hold: it would drop the points), named by the band the cell is drawn on, blocks, cell and switch, once per boundary; and, with `fit`, a desk wider or taller than its window, with the columns each band takes. `schematic cats` prints `desk faults: N` and writes nothing when there is one. The error for a desk whose track still reaches past `--fit` once every plain column is out says the desk is wider than its window and gives each band's columns.

## For scripts

A script that imports the `schematic` package can use these. Each module's docstring has its arguments.

| Module | Gives |
|---|---|
| `plan_tracks`, `mast_routes` | A solved sheet's tracks between switches and ends, and the routes from a switch leg |
| `block_layer`, `block_overrides` | Detection blocks by rule (`layer`) and the owner's exceptions as rows: also `no_home`, no home mast at a track's end |
| `mast_plan`, `mast_rule`, `direction_breaks` | Every mast of a sheet, and the way every switch faces |
| `mast_check` | `check_masts` stops when a mast of a Layout Editor panel is not in the one slot that fits it; `check_unplaced` stops on a mast the panel could not place |
| `cats_devices` | The parts of a CATS bindings file that come from JMRI devices |
| `jmri_xml` | The form JMRI 5.16 stores: sections, bean order, blocks, masts, a LogixNG that sets sensors and turnouts at load, and name checks |
| `jmri_sml` | Takes discovered Signal Mast Logic out of a Store, merges it into tables built again, and names the masts that lack it |

`jython/discover_sml.py` runs inside PanelPro. It discovers the Signal Mast Logic of the loaded tables and can store them and quit, for a run with nobody at the screen; its first lines list the settings. It commands no turnout or signal.
