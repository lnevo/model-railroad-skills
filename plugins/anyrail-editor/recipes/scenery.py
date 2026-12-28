"""Inspect and build individual scenery records. No archive insertion or file writes."""
from collections.abc import Mapping, Set
import math
import struct


SHARP = 0
ROUND = 1
CURVED = 2
_MODES = (SHARP, ROUND, CURVED)


def _corner_offsets(record, expected_code=None):
    """Validate the record and locate reference fields in point definition order."""
    if len(record) < 34:
        raise ValueError("Expected one complete native record")
    code = struct.unpack_from("<H", record)[0]
    if code not in (49, 103) or (expected_code is not None and code != expected_code):
        raise ValueError("Wrong template type at offset 0")
    if struct.unpack_from("<Q", record, 10)[0] != 0:
        raise ValueError("Expected zero header field at offset 10")
    count = struct.unpack_from("<Q", record, 26)[0]
    minimum, fixed = (2, 104) if code == 49 else (3, 69)
    if count < minimum or len(record) != fixed + 36 * count:
        raise ValueError("Invalid point count at offset 26 or incomplete native record")
    table = 34 + 22 * count
    size, reserved = struct.unpack_from("<QI", record, table)
    if size != count:
        raise ValueError(f"Invalid point table count at offset {table}")
    if reserved != 0:
        raise ValueError(f"Expected zero table field at offset {table + 8}")

    # Native references can be in a different order from the XY definitions.
    indices = {}
    for i in range(count):
        pos = 34 + 22 * i
        tag, point = struct.unpack_from("<HI", record, pos)
        if tag != 53:
            raise ValueError(f"Invalid point tag at offset {pos}")
        if point in indices:
            raise ValueError(f"Duplicate point handle at offset {pos + 2}")
        indices[point] = i

    offsets = [None] * count
    for i in range(count):
        pos = table + 12 + 14 * i
        tag, point, _, mode = struct.unpack_from("<HIII", record, pos)
        if tag != 53:
            raise ValueError(f"Invalid reference tag at offset {pos}")
        if mode not in _MODES:
            raise ValueError(f"Unknown reference corner {mode} at offset {pos + 10}")
        if point not in indices:
            raise ValueError(f"Unknown or repeated point reference at offset {pos + 2}")
        offsets[indices.pop(point)] = pos + 10
    return offsets


def _modes(corners, count):
    if isinstance(corners, (Mapping, Set, str, bytes, bytearray)):
        raise ValueError("Expected ordered corner modes, one per point")
    try:
        modes = tuple(corners)
    except TypeError as exc:
        raise ValueError("Expected one corner mode per point") from exc
    if len(modes) != count:
        raise ValueError(f"Expected {count} corner modes, got {len(modes)}")
    for i, mode in enumerate(modes):
        if type(mode) is not int or mode not in _MODES:
            raise ValueError(f"Invalid corner mode at point {i}, expected 0, 1 or 2")
    return modes


def corner_modes(record):
    """Read one mode per XY definition, matching references by point handle."""
    return tuple(struct.unpack_from("<I", record, pos)[0] for pos in _corner_offsets(record))


def with_corners(record, corners):
    """Return a copy changing only corner fields, in XY definition order."""
    offsets = _corner_offsets(record)
    modes = _modes(corners, len(offsets))
    out = bytearray(record)
    for pos, mode in zip(offsets, modes):
        struct.pack_into("<I", out, pos, mode)
    return bytes(out)


def shape(template, points, handle, serial, elevation, rgb, width=None, *, corners=None):
    """Use one vetted surface or multiline record. XY and elevation in inches.

    Width uses the raw template units. Return bytes and next free archive handle.
    Pass a mode for every new point when the template contains any bends.
    """
    points = list(points)
    n = len(points)
    line = width is not None
    code = 49 if line else 103
    offsets = _corner_offsets(template, code)
    old = len(offsets)
    if corners is None:
        for pos in offsets:
            if struct.unpack_from("<I", template, pos)[0] != SHARP:
                raise ValueError(f"Nonzero reference corner at offset {pos}, supply corners explicitly")
        modes = (SHARP,) * n
    else:
        modes = _modes(corners, n)
    if n < (2 if line else 3) or not math.isfinite(elevation):
        raise ValueError("Invalid geometry")
    color = bytes.fromhex(rgb)
    if len(color) != 3:
        raise ValueError("Expected six RGB digits")
    out = bytearray(struct.pack("<HIIQdQ", code, handle, serial, 0, elevation * 2.54, n))
    for i, (x, y) in enumerate(points):
        if not math.isfinite(x) or not math.isfinite(y) or (
                i and math.dist(points[i-1], points[i]) <= 1e-5):
            raise ValueError("Invalid or repeated point")
        out.extend(struct.pack("<HIdd", 53, handle+i+1, x*2.54, y*2.54))
    out.extend(struct.pack("<QI", n, 0))
    for i, mode in enumerate(modes):
        out.extend(struct.pack("<HIII", 53, handle+i+1, handle+n+i+1, mode))
    tail = bytearray(template[46+36*old:])
    if line:
        if width <= 0 or not math.isfinite(width):
            raise ValueError("Invalid line width")
        tail[4:7] = color
    else:
        tail[-7:-4] = tail[5:8] = color
    struct.pack_into("<d", tail, 8, width if line else .035)
    return bytes(out + tail), handle + 1 + 2*n
