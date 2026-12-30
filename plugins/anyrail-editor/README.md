# AnyRail editor 0.1.1

Experimental Python 3.11+ utility for the observed Boost archive variant of native AnyRail plans.
Run from this folder. Keep the original and review each output in AnyRail.

```
python3 editor.py layers layout.any
python3 editor.py rename layout.any "Industry" "Industry 1" revised.any
python3 -m unittest discover -s tests
```

The reader distinguishes the first serialized layer from later records and checks the declared count.
The writer changes one length-prefixed ASCII name, checks the resulting list and creates a new file exclusively.
It does not update text annotations or external references. These checks cannot validate the entire archive.
Applications and file versions may differ. Use schematic-maps for independent geometry checks.

## Active layer checks

A plan can open but crash on track insertion if its saved active layer ID points
to a different object after renumbering. Check a copy before adding track.

```
python3 editor.py active layout.any
python3 editor.py visible layout.any
python3 editor.py repair-active layout.any "Mainline" checked.any
```

Use the last command only for a dangling ID. Choose the exact name of a visible
layer. The command writes a new file and changes only the four-byte reference.
It refuses a valid reference or an unrecognized or ambiguous layout. Rename and
view also require a resolvable reference. Read-only layer listing remains available.
This check covers the observed archive variant. Other damage can still prevent
loading. Verify the copy in AnyRail by inserting a part and undoing the edit.

When rebuilding records, resolve `active_layer(source)` before renumbering,
remap the trailing layer pointer with the other typed references and compare
`active_layer(output)` to the intended name before writing. A stale ID may
coincidentally resolve to another layer. Only a comparison can detect that case.

## Reference experiments

These standalone scripts preserve the binary editing experiments. Every offset is specific to the
original input files. They check input digests and require private test fixtures, which are excluded
from this repository. The general layer commands above work without those fixtures.
Run each experiment in a fresh temporary folder with copies of its inputs using ordinary Python
with assertions enabled. Never change the digest to accept another file.

| Script in recipes/ | Inputs | Experiment |
| --- | --- | --- |
| flex_trial.py | Two flex files as arguments | Rotate and translate |
| flex_bezier.py | flex_track_1.any in working directory | Four freeform curves |
| turnout_trial.py | tunrout_1.any through tunrout_3.any in working directory | Rotate connected track and reshape a branch |
| add_trial.py | add_1.any and add_2.any as arguments | Insert connected flex |
| insert_6r.py | Same pair | Insert a second right-hand number 6 |
| ladder_5.py | Same pair | Build five parallel tracks on 2.25 inch centers |
| threeway_layers.py | threeway_3.any as argument | Reassign a three-way assembly and create five industry layers |
| grades.py | tunrout_1.any or Five_Track_Test.any, then a new output path | 2.50% climb or a shared summit on a 4.25 inch deck |

The recipes encode observed record layouts, connection references, and part-specific geometry.
They do not implement general component insertion, deletion, or conversion of drawings.
Synthetic tests cover layer commands and individual scenery records. Reference replays require local files.

### Grade validation

Run `python3 recipes/grades.py Five_Track_Test.any summit.any` after generating the ladder.
Only UUID text is normalized for input matching. Both records at the summit are raised
to about 5.096 inches. The two adjacent pieces climb and descend at 2.50%.
The single-turnout case raises the free end by about 0.900 inch. Both test layouts were
checked in AnyRail. The sharp crest tests shared endpoint heights only. It does not
implement vertical easing or set a production layout profile.

## Visibility presets and native scenery

Run `python3 editor.py visible layout.any > original.json` to save visible names.
Edit a copy of that JSON list. Apply with `python3 editor.py view layout.any chosen.json review.any`.
The command hides all unlisted layers. Unknown, duplicate and empty selections fail.

Use `recipes/scenery.py` with one complete native surface or multiline record.
For example, to round the second point of a three-point line while preserving its style,
pass the record bytes to the following function.

```python
from recipes.scenery import ROUND, corner_modes, with_corners


def round_second(record):
    modes = list(corner_modes(record))
    modes[1] = ROUND
    return with_corners(record, modes)
```

For new geometry, `shape(..., corners=[0, 1, 2])` assigns a sharp, round and curved
corner to three successive points. Supply one integer per new XY point. Omitting
`corners` is safe only with an all-sharp template. A template with bends requires
an explicit list, even if you want to make all the new points sharp.

The recipe checks the record type, length and point count. It requires zero at
offset 10, tag 53 on every point and reference, and a table header containing
the count followed by zero. It rejects missing or duplicate point references
and unknown corner values. These helpers operate on individual records.
See the [editing notes](EDITING.md#scenery-workflow) for handle allocation,
archive insertion and desktop checks.
