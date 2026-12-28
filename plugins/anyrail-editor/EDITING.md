# Native editing field notes

## Review views

In the observed archive the first byte after the length-prefixed layer name controls visibility.
Preserve the following lock flag and the selected layer. Never assume display order equals
serialization order. Compare by exact names including spaces. For a visibility-only change,
compare every byte except the verified visibility offsets. Save the original list for recovery.
Separate physical dividers from cosmetic scenery and helix bases from the tracks above them.
Check for shared layers before hiding a route. A visibility preset affects every object on each layer.

## Track, layers and sections

Use stable object serials to match pieces across revisions. Offsets and array indices move.
Record both layer membership and section membership before work. Check the through route
with every industry disabled, then enable each separately. Keep junctions with the through
route and isolate industrial leads beyond the junction. Trace the mainline to its helix
boundary. Retain legacy and hidden records when rebuilding sections.

For the observed cubic flex record the four XY pairs begin 405 bytes from the object
start at a stride of 22. Verify against decoded controls before considering edits.
Store centimeters. Update both endpoint coordinates and inward angles using
(pi/2 - atan2(dy,dx)) modulo 2pi toward the adjacent control. Check opposing tangents
at joins, minimum radius along the entire cubic, spacing past curve crests and turnout
hand against the library part. Compute grade over arc length, write shared heights on
both sides and inspect vertical transitions. Keep profile limits specific to each job.

After a layer move preserve full section and join structure. In the tested archive each
section member occupies six bytes and join records occupy 31 with four references at
relative offsets 6, 12, 18 and 24. Remap typed references including trailing work-area
references. Recompute counts and next serial. Never globally replace integer values.
A matching geometry read alone did not prevent desktop failures. On failure isolate
layer, section and geometry changes against the last desktop-confirmed copy.

## Scenery workflow

Keep private plans out of Git. Use recipes/scenery.py for individual records only. Supply a complete known-good
template from the matching archive. A road deck uses a surface, edge lines and dashes
use multilines. Sample along cumulative length so paint follows bends. For example,
use 1.45 inch dashes spaced 2.204 inches start to start. Split paint at intersections.
Clip bridge sides independently to the fascia and verify rail heights before placing piers.

Each shape has one serial and consumes 1 + 2N archive handles. Point definitions and
their references share the first N child handles. The second N identify reference records.
Copy style bytes only from the same class. Append new layers before sections, update
layer and object counts, shift subsequent archive handles and verify all joins.
The helper deliberately leaves this archive-specific insertion to a verified writer.

For grouped models rotate every point and text anchor about the same center. Subtract
the rotation from text angles. Allocate fresh instance UUIDs and serials on copies,
remap child handles and repeated point references, and preserve model definitions.
Test whole footprints against rails, roads, fascia and neighboring structures. Check
intentional over-track structures separately. Compare track inventory, joins, sections
and heights, then open, save and reopen in AnyRail before adopting a revision.
