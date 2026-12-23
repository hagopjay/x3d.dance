"""exp, sin, cos and atan2 that give the same bits on every machine and in every language.

The ones in math come from the platform and differ in the last digit.  These use only + - * / and sqrt, whose
rounding IEEE 754 fixes.  They stay within 2 units in the last place of the true value over the ranges the solver
uses.  jiggle-lab/spring.mjs has the same four functions, operation for operation."""
from math import floor, sqrt

LN2_HI, LN2_LO, LOG2E = 0.6931471803691238, 1.9082149292705877e-10, 1.4426950408889634
P2_HI, P2_LO, TWO_PI_INV = 1.5707963267341256, 6.077100506506192e-11, 0.6366197723675814
EXP = [1 / 6227020800, 1 / 479001600, 1 / 39916800, 1 / 3628800, 1 / 362880, 1 / 40320, 1 / 5040, 1 / 720, 1 / 120, 1 / 24, 1 / 6, 0.5]
SIN = [1 / 355687428096000, -1 / 1307674368000, 1 / 6227020800, -1 / 39916800, 1 / 362880, -1 / 5040, 1 / 120, -1 / 6]
COS = [1 / 20922789888000, -1 / 87178291200, 1 / 479001600, -1 / 3628800, 1 / 40320, -1 / 720, 1 / 24]
ATAN = [1 / 25, -1 / 23, 1 / 21, -1 / 19, 1 / 17, -1 / 15, 1 / 13, -1 / 11, 1 / 9, -1 / 7, 1 / 5, -1 / 3]


def exp(x):
    if x < -700.0: return 0.0
    if x > 700.0: return float("inf")
    k = floor(x * LOG2E + 0.5); r = (x - k * LN2_HI) - k * LN2_LO; p = 0.0
    for c in EXP: p = p * r + c
    y = 1.0 + (r + r * r * p); f = 2.0 if k > 0 else 0.5
    for _ in range(abs(k)): y *= f
    return y


def _quarter(x):
    k = floor(x * TWO_PI_INV + 0.5); return k & 3, (x - k * P2_HI) - k * P2_LO


def _s(r):
    z = r * r; p = 0.0
    for c in SIN: p = p * z + c
    return r + r * z * p


def _c(r):
    z = r * r; p = 0.0
    for c in COS: p = p * z + c
    h = 0.5 * z; w = 1.0 - h; return w + (((1.0 - w) - h) + z * z * p)


def sin(x):
    q, r = _quarter(x)
    return _s(r) if q == 0 else _c(r) if q == 1 else -_s(r) if q == 2 else -_c(r)


def cos(x):
    q, r = _quarter(x)
    return _c(r) if q == 0 else -_s(r) if q == 1 else -_c(r) if q == 2 else _s(r)


def atan2(y, x):
    """For y >= 0, which is all the solver needs: the angle of (x, y), 0 to pi."""
    if y == 0.0 and x >= 0.0: return 0.0
    t = y / (sqrt(x * x + y * y) + abs(x))                 # tangent of half the angle to the x axis: 0 to 1
    t = t / (1.0 + sqrt(1.0 + t * t)); t = t / (1.0 + sqrt(1.0 + t * t))
    z = t * t; p = 0.0
    for c in ATAN: p = p * z + c
    a = 8.0 * (t + t * z * p)
    return a if x >= 0.0 else 3.141592653589793 - a
