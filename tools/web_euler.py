"""Euler (degrees, X Y Z, order ZXY as in X_ITE setEuler / web/src/math.js)
to X3D SFRotation (axis + angle)."""
import math


def quat_from_euler(xd, yd, zd):
    x, y, z = (math.radians(v) / 2 for v in (xd, yd, zd))
    sx, sy, sz = math.sin(x), math.sin(y), math.sin(z)
    cx, cy, cz = math.cos(x), math.cos(y), math.cos(z)
    return (sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz,
            cx * cy * sz + sx * sy * cz, cx * cy * cz - sx * sy * sz)


def euler_to_rotation(xd, yd, zd):
    qx, qy, qz, qw = quat_from_euler(xd, yd, zd)
    if qw < 0:
        qx, qy, qz, qw = -qx, -qy, -qz, -qw
    s = math.sqrt(qx * qx + qy * qy + qz * qz)
    if s < 1e-9:
        return [0.0, 0.0, 1.0, 0.0]
    return [qx / s, qy / s, qz / s, 2 * math.atan2(s, qw)]
