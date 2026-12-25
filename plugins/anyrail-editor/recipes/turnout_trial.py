"""Run with Python 3.10+ in a directory containing the three supplied tunrout_*.any files.
Fixture-specific native edits only. Never overwrites an existing output."""
import struct, math, hashlib
from pathlib import Path
files = [Path(f'tunrout_{i}.any').read_bytes() for i in (1, 2, 3)]
if [hashlib.sha256(d).hexdigest() for d in files] != ['6ea1f18face14131ddbb2a1985fba55df0ac9d0812c976be9cfc47619109c145', '23dc67d3739a0b5a35d301fc4475ff5de4c4c1dc638beb935ce4c4bf42fa1dd3', 'b9f4811102b1ff54bce89d31e9ebdc8578900f7a6f87fbb691fe8d3934d53cbf']:
    raise ValueError('Unexpected test files')
A, B, C = files

def xy(d, i):
    return complex(*struct.unpack_from('<dd', d, i))

def angle(d, i):
    return struct.unpack_from('<d', d, i)[0]

def put(d, i, z):
    struct.pack_into('<dd', d, i, z.real, z.imag)

def unit(t):
    return complex(math.cos(t), math.sin(t))
ends = [2167, 2223, 2279, 3131, 3187, 3924, 3980, 4712, 4768]
coords = [1535, 1555, 1779, 1799, 2040] + ends + [i + 22 * k for i in (3252, 4040, 4828) for k in range(4)]
angles = [2056] + [i + 24 for i in ends]

def rigid(src, target, delta):
    d = bytearray(src)
    for i in coords:
        put(d, i, target + (xy(src, i) - xy(src, 2167)) * unit(-delta))
    for i in angles:
        struct.pack_into('<d', d, i, (angle(src, i) + delta) % math.tau)
    return d
rot = rigid(A, xy(B, 2167), angle(B, 2191) - angle(A, 2191))
mask = {i + k for seq, n in [(coords, 16), (angles, 8)] for i in seq for k in range(n)}
assert all((rot[i] == B[i] for i in range(len(B)) if i not in mask))
print('Rotation max cm and rad errors', max((abs(xy(rot, i) - xy(B, i)) for i in coords)), max((abs(angle(rot, i) - angle(B, i)) for i in angles)))

def bend(radius_cm, degrees):
    d = bytearray(C)
    t = math.radians(degrees)
    origin = xy(C, 4768)
    v = unit(math.pi / 2 - angle(C, 4792))
    w = v * unit(-t)
    tip = origin + 1j * radius_cm * (w - v)
    handle = 4 * radius_cm * math.tan(t / 4) / 3
    for i, z in [(4712, tip), (4828, tip), (4850, tip - handle * w), (4872, origin + handle * v)]:
        put(d, i, z)
    struct.pack_into('<d', d, 4736, (angle(C, 4792) + math.pi + t) % math.tau)
    struct.pack_into('<dd', d, 4930, t, radius_cm)
    return d
check = bend(45, 45)
print('Arc max error cm', max((abs(xy(check, i) - xy(C, i)) for i in (4712, 4828, 4850, 4872))))
assert max((abs(xy(check, i) - xy(C, i)) for i in (4712, 4828, 4850, 4872))) < 1e-09
assert abs(angle(check, 4736) - angle(C, 4736)) < 1e-10
for name, d in [('Turnout_Rotation.any', rot), ('Turnout_28p5in_30deg.any', bend(28.5 * 2.54, 30))]:
    with open(name, 'xb') as f:
        f.write(d)
