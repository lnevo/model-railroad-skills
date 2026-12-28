"""Build isolated native scenery records. No archive insertion or file writes."""
import math
import struct


def shape(template, points, handle, serial, elevation, rgb, width=None):
    """Use one vetted surface or multiline record. XY and elevation in inches.

    Width uses the raw template units. Return bytes and next free archive handle.
    """
    points = list(points)
    n = len(points)
    line = width is not None
    code, fixed = (49, 104) if line else (103, 69)
    if len(template) < fixed or struct.unpack_from("<H", template)[0] != code:
        raise ValueError("Wrong template type")
    old = struct.unpack_from("<Q", template, 26)[0]
    if old < (2 if line else 3) or len(template) != fixed + 36 * old:
        raise ValueError("Expected one complete native record")
    if struct.unpack_from("<QI", template, 34 + 22 * old) != (old, 0):
        raise ValueError("Invalid point table")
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
    for i in range(n):
        out.extend(struct.pack("<HIII", 53, handle+i+1, handle+n+i+1, 0))
    tail = bytearray(template[46+36*old:])
    if line:
        if width <= 0 or not math.isfinite(width):
            raise ValueError("Invalid line width")
        tail[4:7] = color
    else:
        tail[-7:-4] = tail[5:8] = color
    struct.pack_into("<d", tail, 8, width if line else .035)
    return bytes(out + tail), handle + 1 + 2*n
