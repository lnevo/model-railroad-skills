"""Run with Python 3.10+ and the original flex_track_1.any in a fresh directory."""
from pathlib import Path
import math, struct, hashlib
raw = Path('flex_track_1.any').read_bytes()
if hashlib.sha256(raw).hexdigest() != '27f1ace55d9746d3efec3473f39b6239aeda1528574a9ce5d565ae94f749b050':
    raise ValueError('Requires the original fixture')
x, y = struct.unpack_from('<dd', raw, 1604)
samples = {'01_Bow': [-5, -5, 0], '02_Adjusted': [-3, -5, 0], '03_S_Curve': [0, 5, 5], '04_Easement': [0, 0, -6]}
for name, ys in samples.items():
    d = bytearray(raw)
    P = [complex(x + 2.54 * i * 32 / 3, y + 2.54 * h) for i, h in enumerate([0] + ys)]
    for o, z in zip([1604, 1660, 1735, 1757, 1779, 1801], [P[0], P[3]] + P):
        struct.pack_into('<dd', d, o, z.real, z.imag)
    for o, v in [(1628, P[1] - P[0]), (1684, P[2] - P[3])]:
        struct.pack_into('<d', d, o, math.atan2(v.real, v.imag) % math.tau)
    struct.pack_into('<ddd', d, 1837, -math.pi / 180, -1.0, -1.0)
    with open('Flex_' + name + '.any', 'xb') as f:
        f.write(d)
