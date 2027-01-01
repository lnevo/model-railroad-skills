# Schematic maps: from an AnyRail plan to JMRI and CATS

`schematic-maps` takes a model railroad's AnyRail plan and writes:

- JMRI tables with occupancy blocks, turnouts, sensors, signal heads and signal masts, in one file with a Layout Editor panel bound to them.
- A CATS Designer panel on the same devices.
- A schematic sheet of the track (SVG): a band for each level, the main line level through every switch, yard ladders, loops and helix tracks. It also draws station detail sheets.

You give it the plan and a small file of facts only you know. Run it again when the plan changes.

![The schematic sheet of the made-up example](docs/example-sheet.svg)

## What you need

- An AnyRail plan: the `.any` file, or AnyRail's "export to JMRI" XML. Other planners' files are not read.
- Python 3.11 or later. The commands need nothing else.
- JMRI 5.16, the version the tables are written for, to use the tables and the panel.
- CATS, if you want a dispatcher panel in CATS.

As a Claude Code plugin:

```
claude plugin marketplace add lnevo/model-railroad-skills
claude plugin install schematic-maps@model-railroad-skills
```

The plugin's skill asks you for your facts and runs the commands. The commands also work alone, from a copy of the repository.

## The example

The Pine Hollow & Eastern is a made-up railroad that comes with the tests: two levels, a yard ladder, a double crossover, a loop and a helix. Run this in an empty folder.

```
git clone https://github.com/lnevo/model-railroad-skills
P="$PWD/model-railroad-skills/plugins/schematic-maps"
PYTHONPATH="$P/tests" python3 -c 'import example; example.write("phe")'
```

The folder `phe` now holds the plan export (`plan.xml`), the plan's parts (`parts.json`) and the facts (`example.plan_overrides.json`). The facts include MQTT and LCC device names. Take them out, so the files load with no hardware and no such connections in JMRI:

```
python3 -c 'import json; f="phe/example.plan_overrides.json"; o=json.load(open(f)); del o["connections"], o["devices"]; json.dump(o, open(f,"w"), indent=1)'
```

### 1. Read the plan

```
"$P/bin/schematic" plan phe/plan.xml phe/graph.json --parts phe/parts.json
```

```
joined 1 pairs of track ends that met
scale correction 1.0 1.0
matched 12 of 12 junctions to plan parts
lengths at 4.7244 px per cm, fitted to the parts
{'switch': 11, 'dx': 1, 'end': 9} 23 edges; districts: {'LowerBranch': 11, 'LowerMainline': 8, 'UpperMainline': 2, 'UpperBranch': 2}
```

### 2. Draw the sheet

```
"$P/bin/schematic" draw phe/sheet.svg --data phe phe/graph.json:example
```

```
Lower level: 0 drawing faults []
Upper level: 0 drawing faults []
phe/sheet.svg: 49 labels, 0 label faults {}
```

`phe/sheet.svg` is the picture above. `phe/graph.json:example` means this graph, with the facts in the files named `example.*`.

### 3. Write the JMRI tables and panel

```
"$P/bin/schematic" tables phe/graph.json example phe/tables.xml --data phe --cats-bindings phe/bindings.json
```

The output, without its lines starting `panel:`, which say where labels and masts went:

```
main line: the overrides' main_route, 9 hops
interlockings: the overrides'
  West: switch 1, 2, 11
  Middle: switch 6
  East: switch 3, 8, 4
  Loop: switch 5
  Summit: switch 21, 22
the panel has little room for the icon of Mast 3LB, Mast 5LA, Mast 5LB, Mast 4: move it in Layout Editor
CATS bindings: OS 6 X, the middle of a double crossover, has no detector
signals: basic, set by JMRI's Signal Mast Logic. A signal gives no warning that the next one shows Approach or a diverging route.
wrote phe/tables.xml: 12 turnouts, 36 sensors, 36 blocks, 34 signalheads, 0 signalmastlogics, 29 signalmasts (7 hidden), panel 'Pine Hollow & Eastern'
wrote phe/bindings.json: CATS bindings of 12 switches, 36 blocks, 22 masts
```

### 4. Write the CATS panel

```
"$P/bin/schematic" cats phe/cats.xml --data phe phe/graph.json:example --bindings phe/bindings.json
```

```
desk faults: 0
Upper level, Lower level: 185 track cells, 15 switch points, 1 crossings, 37 blocks, 2 logical joins, 40 labels; bound: 36 block sensors, 15 switch points, 22 masts; shows 56 x 24 cells
```

### 5. Add the signal logic

The tables hold no Signal Mast Logic yet. JMRI discovers it, and you run that:

1. Start PanelPro and load `phe/tables.xml`.
2. Panels, Run Script: `jython/discover_sml.py` in the plugin folder. Its first lines describe its settings. It commands no turnout or signal.
3. When it has finished, store configuration and panels to a new file, here `phe/stored.xml`.

Then put the logic into the tables:

```
"$P/bin/schematic" tables phe/graph.json example phe/tables.xml --data phe --logic phe/stored.xml --cats-bindings phe/bindings.json
```

It names any mast that has no logic. Load the new `phe/tables.xml` in JMRI. For CATS, load the tables first and then open `phe/cats.xml` in CATS. The [`cats-on-jmri`](../../skills/cats-on-jmri/SKILL.md) skill covers installing and running CATS.

Loading a panel the plugin wrote moves no switch: CATS reads the devices at load. *Refresh Layout* is different. It commands every switch to the last route picked in CATS, or to normal.

## What was tested

The made-up example with internal devices, in stock JMRI 5.16 (Java 21) and CATS 3.1, in a container with no network.

| Choice | Result |
|---|---|
| `basic`, JMRI works the signals | Loads with no error. JMRI's discovery found 40 signal pairs. 177 combinations of routes and occupied blocks gave the right aspect at every mast, and the same after Store and reload. In CATS all 36 sensors, 12 turnouts and 22 masts bind, and all 40 routes hold and release |
| `basic`, CATS works the signals | All 40 routes right. A route to a buffer stop stays at Stop |
| CSX-1998 with two and three heads, and BNSF-1996, each with `jmri` and with `cats` | Load with no exception. 15 routes each (40 for CSX-1998 with two heads and `cats`) fit the stated limits |
| One detector shared by several blocks | Its blocks go occupied and clear together, every signal protecting one goes to Stop, and it survives a Store and reload |

Not tested: MQTT or LCC devices, turnout feedback sensors, real signal heads, tracks set to `Slow` or `Limited`, and Store and reload for CSX-1998 and BNSF-1996.

## Your own plan

The steps are the same. The work is in the facts file. Run these from your own folder, with your plan saved as `layout.any` and `P` set as above.

### 1. Check and read the plan

```
"$P/bin/schematic" anyplan layout.any --report
"$P/bin/schematic" plan layout.any graph.json
```

The report lists the levels by height, free track ends and likely faults. Fix those in AnyRail. Every leg of every switch needs a track, if only a short one to a track end. `--leave-out "Loose*"` drops the track on matching layers. For an XML export, give `plan` the export instead: see [`plan`'s options](docs/reference.md#commands).

### 2. Write what only you know

Create `mine.plan_overrides.json`. Start with switch numbers and the longest train, in centimeters:

```json
{
  "edits": [
    {"op": "relabel", "places": [{"cm": [260, 300], "label": "1"},
                                 {"cm": [420, 300], "label": "3"}]}
  ],
  "train_cm": 150
}
```

Replace these positions with your own. `graph.json` gives each junction's `place` in centimeters. Numbers are given by place because AnyRail renumbers its parts when it saves.

Then add what applies:

| What you know | Key |
|---|---|
| Switches not built, or added after the plan | `remove` and `switch` edits |
| Track names, and which tracks are main | `name` edits |
| The main line, west to east. This also says which way is east | `main_route` |
| Which heights make a level | `levels` |
| Helix tracks and their length | `helix`, `helix_length_in` |
| Where mileposts start (some intermediate signals need them) | `milepost_origin`, `scale_ratio` |

The [reference](docs/reference.md#plan-overrides) has each form. Draw, and correct the file until the sheet matches your railroad:

```
"$P/bin/schematic" draw sheet.svg --data . graph.json:mine
"$P/bin/schematic" report --data . graph.json:mine
```

A command that cannot go on stops and names the switch or track at fault.

### 3. Main line and interlockings

```
"$P/bin/schematic" propose graph.json mine proposed.json --data . --train-cm 150
```

The plugin proposes `main_route` and `interlockings` (which switches form each control point). Where the plan marks no main track, name the line's two ends with `--ends WEST EAST`, each a switch number or a named track end. Check the printed list, copy both keys into your facts file and correct them. A second run does not change what the file holds.

### 4. Connections, signals and exceptions

Add these to the facts file. Each has a default.

| What you know | Key | Left out |
|---|---|---|
| Your JMRI connections | `connections` | Internal only |
| Device names of turnouts, feedback and occupancy sensors | `devices` | Internal |
| The signal system | `signal_system` | `basic` |
| Who works a CATS panel's signals | `signal_logic` | `jmri` |
| Where your railroad differs from the rules | `exceptions` | None |

Then write the files as in steps 3 to 5 of the example, with `graph.json`, `mine` and `--data .` in place of the example's names.

## Choices

### Connections

`internal`, `mqtt` and `lcc`. Each JMRI connection is given by its prefix, and each device by the system name JMRI has for it:

```json
"connections": {"M2": "mqtt", "L": "lcc"},
"devices": {
  "turnouts": {"6": "M2T60"},
  "feedback": {"6": ["M2S61", "M2S62"]},
  "sensors": {"Track 1-2": "M2S100"}
}
```

A device left out is internal, so you can try the panel before any hardware exists. The tables set internal occupancy sensors inactive and internal turnouts closed when they load.

### Signal systems

The masts stand in the same places with each system. Only what they can show differs. These are the limits when JMRI's Signal Mast Logic sets the signals.

| `signal_system` | Where a route can diverge | Known limit |
|---|---|---|
| `basic` | two heads | No warning that the next signal shows Approach or a diverging route |
| `CSX-1998` | two heads | A diverging route can show an aspect for a straight one, depending on the next signal. On a two-head dwarf a straight route up to a Stop shows a diverging aspect |
| `CSX-1998-three-heads` | three heads on a high mast, two on a dwarf | The same two limits, on two-head dwarfs only |
| `BNSF-1996` | two heads | JMRI has no dwarf of it, so a dwarf is drawn as a high signal. Two aspects flash, so the heads must be able to |

A one-head mast has no diverging aspect in any of them. A signal shows Restricting for a route with no signal beyond it, such as one to a buffer stop. `basic` and the two-head and three-head masts of CSX-1998 have no Restricting, so they stay at Stop there.

### Who works the signals

`signal_logic` matters with a CATS panel. A mast has one owner.

`jmri` (default): JMRI's Signal Mast Logic sets every signal. CATS only holds a signal at Stop and releases it. Any signal system works.

- CATS colors a signal by the aspect its mast shows. A flashing yellow is drawn green.
- CATS sends its own indication to the masts when a panel loads and on *Refresh Layout*. Until JMRI sets it again a mast may show Stop or Restricting, or with CSX or BNSF a faster aspect than JMRI gives.
- Do not set a track to `Slow` in Designer: with the two-head CSX masts both would then fail.

`cats`: CATS sets every signal and the tables hold no Signal Mast Logic. Skip step 5 of the example. Signals work only while CATS runs. The limits differ:

| `signal_system` | Known limit when CATS sets the signals |
|---|---|
| `basic` | No warning that the next signal shows Approach or a diverging route |
| `CSX-1998` | A diverging route on two heads shows Medium Approach when the next signal is at Stop and when its route diverges too, and on a high mast also when it is at Approach. A two-head dwarf has no Approach or Advance Approach. A two-head high mast stays at Stop for a route at `Slow`. Before a one-head dwarf a mast can show a faster aspect than JMRI's logic would |
| `CSX-1998-three-heads` | The same on two-head dwarfs and before one-head dwarfs |
| `BNSF-1996` | Dwarfs and flashing aspects as above. Advance Approach, Approach Restricting and Diverging Clear for 50 MPH are not used. A mast shows Clear before a two-head one at Approach Medium (Diverging) |

With a CSX system, CATS may draw a signal that is not at a control point green when it shows yellow.

With either choice, do not use *Refresh Layout* while trains run. It sends every switch the last route picked in CATS, or the normal one where none was, so it moves a switch thrown from elsewhere, even under a cleared signal.

### Exceptions

`exceptions` is a list of rows, each with its reason. Names are those of the tables.

```json
"exceptions": [
  {"give": "Track 4-8", "to": "OS 4", "reason": "no gap at switch 4"},
  {"no_mast": "Mast 7LB", "reason": "no room beside the passing track"}
]
```

A row can give a track, or part of it, to a switch's block (`give`), split a track into two blocks (`split`), leave out a mast (`no_mast`), add a dwarf at the end of a spur (`exit_dwarf`) or mark a track as running track (`running`). See [Exceptions](docs/reference.md#exceptions).

## Limits

- Only AnyRail plans are read. Level crossings, slips, turntables and other turnout types are not read as switches, and track is cut at a crossing or slip.
- The signals give automatic block protection (ABS). Opposing trains need CTC or a dispatcher.
- Signal Mast Logic comes from JMRI's own discovery, which you run.
- Each signal system, and `cats`, has the limits in the tables above.
- Do not use *Refresh Layout* in CATS while trains run: it commands switches.
- A track can be split only where it is drawn with one turnback.
- Leaving out a mast has side effects. A block signal before it always has one head, so it cannot show a diverging route beyond the left-out mast. Leaving out a mast before a helix can drop the hidden masts at the buffer stops beyond it.
- The middle of a double crossover has no detector.
- Some panel icons and labels may need moving by hand. The command names the masts.

## Where to go next

- [Reference](docs/reference.md): every command, option and key, including the look of the sheet, detail sheets, and binding a Layout Editor panel to objects you already have.
- [Changelog](CHANGELOG.md).
- [The skill](skills/schematic-maps/SKILL.md): the questions Claude asks you.
- [Results on AnyRail's 38 example layouts](docs/anyrail-examples/README.md).
- The [`anyrail-track-plans`](skills/anyrail-track-plans/SKILL.md) skill: what an AnyRail plan holds.
- Tests, from the plugin folder: `python3 -m unittest discover -s tests`.

The code began as a trial on one railroad and was rebuilt as tested modules.
