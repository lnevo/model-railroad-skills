# Changelog

What changed in each version of `schematic-maps`. How each feature works now is in [`docs/reference.md`](docs/reference.md). "Breaking" marks a change that can stop a run or redraw a panel that worked before.

## 0.1.88

- The CATS bindings hold `initial_refresh`, so CATS reads every sensor and turnout when it loads the panel. Bindings written before need writing again.
- The CATS signal templates name no aspect JMRI refuses.
- The README is rewritten around the path from a plan to JMRI and CATS files. The option reference is in `docs/reference.md` and the release notes are here.

## 0.1.87

- `exceptions` in the plan overrides: where a railroad differs from the block and mast rules.

## 0.1.86

- `tables --cats-bindings` writes the bindings of a CATS panel. `signal_logic` says whether JMRI or CATS works the signals.

## 0.1.85

- The tables file also holds the Layout Editor panel.

## 0.1.84

- `schematic tables` writes the JMRI tables of a plan. `signal_system` chooses the signal system.

## 0.1.83

- The skills say which CATS they describe.

## 0.1.82

- `schematic.mast_check`, `schematic.cats_devices` and `jython/discover_sml.py` for scripts.

## 0.1.81

- `schematic.jmri_xml` and `schematic.jmri_sml` for scripts that write and check tables.

## 0.1.80

- `schematic propose` proposes the main line and the interlockings.

## 0.1.79

- A track cut by a connector between two bands is measured over both pieces and has a home mast on the second band too, where the rules put one.

## 0.1.78

- Home masts follow the US signal rules more closely. Rows for `running`, `no_home` and `exit_dwarfs`. Mains that a train comes to with no signal are printed.

## 0.1.77

- The masts of a solved sheet come from rules (`schematic.mast_plan`).

## 0.1.76

- Detection blocks come from rules (`schematic.block_layer`, `schematic.block_overrides`).

## 0.1.75

- Scripts can read a solved sheet's tracks and routes (`schematic.plan_tracks`, `schematic.mast_routes`).

## 0.1.74

- The halves of a three-way in a `.any` plan do not depend on the order AnyRail writes its ends.

## 0.1.73

- `station_layers` makes stations from the plan's layers.

## 0.1.72

- `title_align`, `connector_side`, `switch_number_side`, a band's `to`, `milepost_branches`, `band_step`, the object form of `station_side`, and `min_cells` to a bumper.

## 0.1.71

- `helix_side` for each helix track. Mileposts work on a detail sheet with a cut stub at its west end.

## 0.1.69

- `schematic plan` reads the `.any` file itself. `hidden` override.

## 0.1.68

- `relabel` by place and `levels` by height. A height that no band holds stops with an error instead of a traceback.

## 0.1.67

- `helix_tags` and `helix_tag_side`.

## 0.1.66

- `align_column`. A helix track drawn on two bands as one block has one block contents icon.

## 0.1.65

- `shorten` takes a track that ends at a bumper.

## 0.1.64

- `keep_width` for `column_offset`.

## 0.1.63

- The mirror search is faster and says when it reached its limit.

## 0.1.62

- `column_offset`.

## 0.1.61

- `mirror`.

## 0.1.60

- `switch_side`.

## 0.1.59

- Loose pieces: the export's scale is found from the switches that line up, near free ends are joined, stubs for more than one run through a cut, and a bare leg stops with an error.

## 0.1.58

- `row_offset` keeps a drawing with no new fault between tracks that did not move.

## 0.1.57

- `row_offset`.

## 0.1.56

- A cold Layout Editor panel is drawn faster.

## 0.1.55

- `names_first`.

## 0.1.54

- A cold Layout Editor panel is drawn faster.

## 0.1.53

- The solve is faster and draws the same sheets. Big bands get a lighter search.

## 0.1.52

- Switch numbers may stand in a frog or past a mast on the Layout Editor panel.
- `schematic plan` joins track ends that nearly meet, keeps every piece with a switch and lists a piece with no switch.

## 0.1.51

- `schematic pieces`, `schematic anyplan` and the `anyrail-track-plans` skill. A turnout attribute that is not a number stops with a message naming it.

## 0.1.50

- `track_labels`.

## 0.1.49

- A layer kind may be one file with a section for each input.

## 0.1.48

- A three-way part is drawn tight and split by itself. `cats.faults` lists desk faults, and `cats` writes nothing when there is one.
- Breaking: a `tight_crossovers` or `split_crossovers` argument or preference that names a three-way's crossovers now stops the run. Remove the entry.

## 0.1.47

- `label@label` names a junction.

## 0.1.46

- `names_last` makes room for a name before leaving it out. A signals entry may have `leg`, required on a loop.

## 0.1.45

- `turnbacks`, `crowded_block_contents`, and milepost counts through cut helix stubs.

## 0.1.44

- `schematic plan` measures track in the export's own scale when given parts.

## 0.1.43

- A single crossover drawn as two turnouts is numbered once.

## 0.1.42

- Single crossover halves are paired by switch number, and a squeezed crossover is given room.
- Breaking: a Layout Editor `normal` or `leg_b` name for any half of a single crossover stops the run. Remove the entry.
- Breaking: two switches lettered alike (`7A` and `7A`) are not paired.

## 0.1.41

- A double crossover is a block per corner by default on both panels.
- Breaking: panels with a double crossover not named either way redraw, and masts or bindings that named its `OS <number>` block need the corner names or `"one"`.

## 0.1.40

- A switch keeps its straight leg level by default (R8). A ladder is three or more switches. `branch_leg` for the `switch` edit. Sheets may redraw; pin a switch back with `level_leg`.

## 0.1.39

- `le_crossover_pairs` and `name_steps`.

## 0.1.38

- `cats --fit` takes out level columns past the cells it allows.

## 0.1.37

- `cats_band_gap` and `cats_title_gap`.

## 0.1.36

- CATS page preferences.

## 0.1.35

- `le_band_labels` and `hidden_names`.

## 0.1.34

- `le_tight_crossovers`, `le_split_crossovers`, `le_mast_room`, `le_name_room`, `le_window` and `le_row`.

## 0.1.33

- Layout Editor geometry preferences: `le_shift`, `le_longer_straights`, `le_crossover_angle`, `le_title_clear`, `le_stretch`, `extra_steps`, `extra_follow`.

## 0.1.32

- A detail sheet's title block carries the date and revision of its sheet.

## 0.1.31

- CATS `corners` for a double crossover.

## 0.1.30

- `name_room`.

## 0.1.29

- `mast_room`. Double crossover switch routes in CATS bindings, and `--helix-blocks apart`.

## 0.1.28

- `xover_blocks` on the Layout Editor panel.

## 0.1.27

- A Layout Editor mast may name its turnout `leg`. `optional_block_contents` and `"joins": "none"`.

## 0.1.26

- The row search is about twice as fast, and the cache keeps Layout Editor panels.

## 0.1.25

- Fixes for tight and split crossovers.

## 0.1.24

- Breaking: a track end joined to another band is an anchor numbered `AGE<n>`, so a saved reference to a generated `AG<n>` ident must be read again.
