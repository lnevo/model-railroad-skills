# Waybills and train cards

Both commands read a list the reader writes, or exports from another program, as a `.json` or `.csv` file in UTF-8. They read nothing else. The file is checked before anything is drawn, and an error names the row and the column. In a CSV file the row is the spreadsheet's row number, with the header as row 1.

JSON is a list of objects with the columns below as keys; every value is text in quotes, so a spot is `"3"`, not `3`. CSV has a header line with the column names, in any order. A column the command does not know is refused. An optional column may be left out or blank, and prints a dash.

## Waybills

```
cards waybills shipments.csv
cards waybills shipments.csv --only COAL-1,LUMBER-2 --out reprint.docx
```

Each shipment prints two labels, one to a card slot, nine to a sheet:

- an **empty** bill, which sends an empty car to the loading station;
- a **freight** bill, which sends the load on to the unloading station.

Blank bills to fill in by hand complete the last page. `--only` prints the codes it names, in that order; a code named twice prints two pairs.

| Column | Needed | What it is |
|--------|--------|------------|
| `code` | yes | The shipment's code, used once in the file |
| `load_location`, `unload_location` | yes | Where the car goes, as your operators know the place, e.g. `MINE-LOADER` |
| `load_station`, `unload_station` | | The station or customer. It prints on a new line after each comma; commas in brackets do not count. `waybills.logos` looks up this name. |
| `load_track`, `unload_track` | | The track |
| `load_spot`, `unload_spot` | | The spot on that track |
| `load_color`, `unload_color` | | The bar under the title: a name from `waybills.colors`. Blank is grey. |
| `commodity` | | What the car carries |
| `car_type` | | The kind of car to send |
| `description` | | The shipment in words, printed on the empty bill. It breaks after commas as a station does. |

```json
[
  {"code": "COAL-1", "commodity": "Coal", "car_type": "Hopper", "description": "Hilltop Mine to Riverside Power",
   "load_location": "MINE-LOADER", "load_station": "Hilltop Mine, Loader", "load_track": "Mine Lead", "load_spot": "2",
   "load_color": "green",
   "unload_location": "POWER-DUMP", "unload_station": "Riverside Power (Dover, OH)", "unload_track": "Plant Track",
   "unload_color": "blue"}
]
```

The form line, the logos, the colors and the staging rule are under `[waybills]` in `cards.toml`; see `settings.md`.

## Train cards

```
cards trains trains.json
```

A train card is the car card with a list of work orders, then ruled lines to write on, in place of the picture. Its foot prints `railroad.form`.

| Column | Needed | What it is |
|--------|--------|------------|
| `road_name` | yes | The railroad, printed as written |
| `road_number` | yes | The train's symbol or number |
| `type` | | The boxed title, in capitals. Blank prints `TRAIN`. |
| `description` | | The third line |
| `orders` | | The work orders, at most seven lines. JSON: a list of lines. CSV: one cell, with `\|` between lines. |

Keep an order under about 50 characters. A longer one wraps and takes the room of the last ruled line.

```json
[
  {"road_name": "Valley Central", "road_number": "VC-7", "description": "Hilltop turn",
   "orders": ["1. Pick up the empties at the yard.", "2. Run to Hilltop; spot the loader."]}
]
```

## From a Python program

With the plugin folder on `sys.path`, a program can pass the same records as plain dicts:

```python
from pathlib import Path
from cards import config, layout, trains, waybills

cfg = config.load(Path("my-cards"))            # or config.from_dict({...}, root)
waybills.build_waybills(shipments, Path("waybills.docx"), cfg)
layout.build_sheet(trains.train_cards(train_records), Path("trains.docx"), cfg)
```

`waybills.select_shipments(shipments, codes)` does what `--only` does. `waybills.bills_for` and `waybills.build_bill` give the bills and draw one into a cell. A mistake in the records raises `SystemExit` with the message the command prints.
