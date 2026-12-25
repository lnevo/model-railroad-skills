"""Only for the supplied flex_track_1.any fixture. Python 3.10+, no dependencies.
Run: python flex_trial.py flex_track_1.any flex_track_2.any
Outputs are created exclusively. Run in a fresh directory.
"""
from pathlib import Path
import hashlib, math, struct, sys
src, ref = map(Path, sys.argv[1:])
raw = src.read_bytes()
if hashlib.sha256(raw).hexdigest() != '27f1ace55d9746d3efec3473f39b6239aeda1528574a9ce5d565ae94f749b050':
    raise SystemExit('Requires original flex_track_1.any')
points = (1604, 1660, 1735, 1757, 1779, 1801)
angles = (1628, 1684)

def pair(data, i):
    return struct.unpack_from('<dd', data, i)

def heading(data, i):
    return struct.unpack_from('<d', data, i)[0]

def move(degrees=0, dx_inches=0):
    out = bytearray(raw)
    a = math.radians(degrees)
    x, y = [sum(t) / 2 for t in zip(pair(raw, 1604), pair(raw, 1660))]
    for i in points:
        u, v = pair(raw, i)
        dx, dy = (u - x, v - y)
        X = x + dx * math.cos(a) - dy * math.sin(a) if a else u
        Y = y + dx * math.sin(a) + dy * math.cos(a) if a else v
        struct.pack_into('<dd', out, i, X + 2.54 * dx_inches, Y)
    for i in angles:
        struct.pack_into('<d', out, i, (heading(raw, i) - a) % math.tau)
    assert pair(out, 1604) == pair(out, 1735) and pair(out, 1660) == pair(out, 1801)
    assert abs(math.dist(pair(out, 1604), pair(out, 1660)) - 91.45) < 1e-10
    return out
target = ref.read_bytes()
if hashlib.sha256(target).hexdigest() != '7f20a174bca6888d81f667ac2919ef62e71b173d1903121fc52813f4dfde37bc':
    raise ValueError('Unexpected rotation fixture')
trial = move(42.034018696998245)
assert len(raw) == len(target)
mask = {i + j for i in points + angles for j in range(16 if i in points else 8)}
assert all((raw[i] == trial[i] == target[i] for i in range(len(raw)) if i not in mask))
print('Reference changed bytes:', sum((x != y for x, y in zip(raw, target))))
print('Reconstruction differing bytes:', sum((x != y for x, y in zip(trial, target))))
err = max((math.dist(pair(trial, i), pair(target, i)) for i in points))
print('Maximum point error (cm):', err)
assert err < 1e-10 and max((abs(heading(trial, i) - heading(target, i)) for i in angles)) < 1e-12
shift = move(dx_inches=1)
for i in points:
    assert abs(pair(shift, i)[0] - pair(raw, i)[0] - 2.54) < 1e-12
    assert pair(shift, i)[1] == pair(raw, i)[1]
for name, data in [('Flex_Rotation_Check.any', trial), ('Flex_Right_1in.any', shift)]:
    with open(name, 'xb') as f:
        f.write(data)
