---
name: anyrail-editor
description: Inspect layers, save or apply visibility presets, or rename one layer in a copy of a native AnyRail .any track plan. Read and edit sharp, round or curved corners in individual scenery records. Includes experimental track construction recipes for exact test inputs.
---

Use Python 3.11+ from the plugin directory two levels above this skill.
Run `python3 editor.py layers PLAN.any` before editing. Preserve the input.
Run `python3 editor.py rename PLAN.any "Old name" "New name" OUTPUT.any` with a fresh destination.
Report any format error and stop the edit. Never bypass a format check.
Review the output layer list and have the owner open the copy in AnyRail before adopting it.
For connectivity and grade analysis use schematic-maps. Read README.md before replaying
a track experiment. Only replay on the matching fixtures, never on a production plan.

For the two validated grade trials, run `python3 recipes/grades.py INPUT.any OUTPUT.any` on the exact turnout or ladder fixture described in README.md. General grade editing is unsupported.

For visibility, export with `python3 editor.py visible PLAN.any > original.json`.
Review the exact layer names, then run `python3 editor.py view PLAN.any preset.json COPY.any`.
The list replaces all visibility settings. Read EDITING.md before changing scenery, track geometry, sections or connections.

For individual scenery records, use `corner_modes` and `with_corners` from
`recipes/scenery.py` in XY definition order. Use 0 for sharp, 1 for round and
2 for curved. For new points, pass `corners=` to `shape` explicitly. Check the
edited record and its surroundings in AnyRail. Archive insertion is separate.
