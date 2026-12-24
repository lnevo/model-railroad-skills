# AnyRail editor 0.1.0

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

The recipes encode observed record layouts, connection references, and part-specific geometry.
They do not implement general component insertion, deletion, or conversion of drawings.
The synthetic unit tests cover the layer commands. Reference replays require local files.
