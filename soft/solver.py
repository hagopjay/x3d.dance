"""Soft Tissue Lab solver: pure Python, no bpy, so it runs (and is tested) outside Blender.

Every tissue region is a point mass on an anisotropic spring-damper hung from an anchor frame
(a bone).  Parameters are authored in physical units -- natural frequency f (Hz) per local axis
and damping ratio zeta -- the same canonical pair the physics-arena compliance proposal uses in
place of ERP/CFM.  Seven integrators are offered so the difference between what you author and
what a solver actually does is visible: `effective()` measures it exactly from the eigenvalues of
each integrator's one-step amplification matrix.

Bit exact: the time step uses only + - * / and sqrt, which IEEE 754 rounds the same way everywhere, with exp, sin
and cos built from those in exactmath.py.  So any port that keeps the order of operations gives the same bits, and
jiggle-lab/spring.mjs does.  Keep the two files in step, line by line.

Relative formulation (world frame, anchor frame R constant over one substep):
    y = p - t      (tissue point minus its rest target),   u = dp/dt - dt/dt
    y'' = -K y - C u + g_eff - a_t + f_extra
with K = R diag(w_i^2) R^T and C = R diag(2 zeta_i w_i) R^T, a_t the target's acceleration and
g_eff = g_world - R g_rest_local: the rest shape already hangs under gravity in the bind pose, so
only the *change* of gravity in the body frame moves it (lie down and the sag shifts; zero-g lifts).
"""
from math import atan2, ceil, isfinite, log, pi, sin as libm_sin, sqrt

from exactmath import cos, exp, sin

TAU = 2.0 * pi
METHODS = ('EXACT', 'IMPLICIT', 'SYMPLECTIC', 'EXPLICIT', 'XPBD', 'VRM_FORCE', 'VRM_POSITION')


# ------------------------------------------------------------------------------------ tiny vec3
def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def length(a): return sqrt(dot(a, a))
def mat_t_vec(R, v):   # R^T v, R given as 3 column vectors (local axes in world)
    return (dot(R[0], v), dot(R[1], v), dot(R[2], v))
def mat_vec(R, v):     # R v
    return (R[0][0] * v[0] + R[1][0] * v[1] + R[2][0] * v[2],
            R[0][1] * v[0] + R[1][1] * v[1] + R[2][1] * v[2],
            R[0][2] * v[0] + R[1][2] * v[1] + R[2][2] * v[2])


# ------------------------------------------------------------------------ VRM (v1) tuning maps
# Ported from Spring Bone Lab v1 (springbone-script.js): a Verlet spring bone's per-step damping d and
# elasticity e chosen so its sampled response equals the oscillator's.  POSITION has a damping floor.
def _roots_sp(w, zeta, h):
    if zeta < 1:
        wd = w * sqrt(1 - zeta * zeta)
        return 2 * exp(-zeta * w * h) * cos(wd * h), exp(-2 * zeta * w * h)
    r = sqrt(zeta * zeta - 1)
    return exp((-zeta + r) * w * h) + exp((-zeta - r) * w * h), exp(-2 * zeta * w * h)


def vrm_tuning(w, zeta, h, model):
    S, P = _roots_sp(w, zeta, h)
    if model == 'VRM_FORCE':
        d, e = 1 - P, 1 + P - S
    else:
        e = 1 - (S - P)
        d = 1 - P / (S - P) if S != P else 1.0
    feasible = 0 <= e <= 1 and 0 <= d <= 1
    return min(max(d, 0.0), 1.0), min(max(e, 0.0), 1.0), feasible


# ------------------------------------------------------------------------------ one axis, one step
def step_axis(method, y, u, w, z, f, h, tune=None):
    """Advance y'' + 2 z w y' + w^2 y = f by h.  Returns (y, u)."""
    w2 = w * w
    if method == 'EXACT':
        # exponential integrator: exact for constant f over the step (all three damping regimes)
        ys = f / w2 if w2 > 0 else 0.0
        e0, v0 = y - ys, u
        if w2 <= 0:
            return y + u * h + 0.5 * f * h * h, u + f * h
        if z < 1 - 1e-9:
            wd = w * sqrt(1 - z * z); ex = exp(-z * w * h); c = cos(wd * h); s = sin(wd * h)
            A = e0; B = (v0 + z * w * e0) / wd
            e1 = ex * (A * c + B * s)
            v1 = ex * ((-z * w) * (A * c + B * s) + (-A * wd * s + B * wd * c))
        elif z > 1 + 1e-9:
            r = w * sqrt(z * z - 1); s1, s2 = -z * w + r, -z * w - r
            c2 = (v0 - s1 * e0) / (s2 - s1); c1 = e0 - c2
            e1 = c1 * exp(s1 * h) + c2 * exp(s2 * h); v1 = c1 * s1 * exp(s1 * h) + c2 * s2 * exp(s2 * h)
        else:
            ex = exp(-w * h); B = v0 + w * e0
            e1 = (e0 + B * h) * ex; v1 = (B - w * (e0 + B * h)) * ex
        return ys + e1, v1
    if method == 'IMPLICIT':      # backward Euler: unconditionally stable, adds damping ~ w h / 2
        un = (u + h * f - h * w2 * y) / (1 + 2 * z * w * h + h * h * w2)
        return y + h * un, un
    if method == 'SYMPLECTIC':    # semi-implicit Euler: stable for w h < 2, frequency slightly high
        un = u + h * (f - w2 * y - 2 * z * w * u)
        return y + h * un, un
    if method == 'EXPLICIT':      # forward Euler: grows without damping (here to be watched failing)
        return y + h * u, u + h * (f - w2 * y - 2 * z * w * u)
    if method == 'XPBD':          # one XPBD iteration per substep, compliance 1/k, Macklin damping
        yp = y + h * u + h * h * f
        at = 1.0 / (w2 * h * h) if w2 > 0 else 1e30
        g = 2 * z / (w * h) if w > 0 else 0.0
        dy = (-yp - g * (yp - y)) / (1 + g + at)
        yn = yp + dy
        return yn, (yn - y) / h
    if method in ('VRM_FORCE', 'VRM_POSITION'):
        d, e = tune if tune else vrm_tuning(w, z, h, method)[:2]
        yprev = y - h * u
        if method == 'VRM_FORCE':
            yn = (2 - d - e) * y - (1 - d) * yprev + h * h * f
        else:
            yn = (1 - e) * ((2 - d) * y - (1 - d) * yprev + h * h * f)
        return yn, (yn - y) / h
    raise ValueError(method)


# ----------------------------------------------------------------- what the integrator really does
def effective(method, f_hz, zeta, h):
    """Exact small-motion frequency, damping ratio and spectral radius of `method` at step h.

    Builds the 2x2 one-step amplification matrix by stepping unit states with no forcing, then reads
    the oscillator it is equivalent to off its eigenvalues (same idea as v1's physicalFromTuning)."""
    w = TAU * f_hz
    tune = vrm_tuning(w, zeta, h, method) if method.startswith('VRM') else None
    a = step_axis(method, 1.0, 0.0, w, zeta, 0.0, h, tune[:2] if tune else None)
    b = step_axis(method, 0.0, 1.0, w, zeta, 0.0, h, tune[:2] if tune else None)
    m11, m21, m12, m22 = a[0], a[1], b[0], b[1]
    tr, det = m11 + m22, m11 * m22 - m12 * m21
    disc = tr * tr - 4 * det
    out = {'method': method, 'f_authored': f_hz, 'zeta_authored': zeta, 'wh': w * h,
           'feasible': tune[2] if tune else True}
    if disc < 0:
        r = sqrt(det); th = atan2(sqrt(-disc), tr)
        sigma = log(r) / h; wd = th / h; wn = sqrt(sigma * sigma + wd * wd)
        out.update(f=wn / TAU, zeta=-sigma / wn if wn else 0.0, rho=r, oscillates=True)
    else:
        l1, l2 = (tr + sqrt(disc)) / 2, (tr - sqrt(disc)) / 2
        rho = max(abs(l1), abs(l2))
        if l1 > 0 and l2 > 0:
            s1, s2 = log(l1) / h, log(l2) / h; wn = sqrt(s1 * s2) if s1 * s2 > 0 else 0.0
            out.update(f=wn / TAU, zeta=-(s1 + s2) / (2 * wn) if wn else float('inf'), rho=rho, oscillates=False)
        else:
            out.update(f=float('nan'), zeta=float('nan'), rho=rho, oscillates=True,
                       note='negative real root: flips sign every step')
    out['stable'] = out['rho'] <= 1 + 1e-12
    out['f_error_pct'] = 100 * (out['f'] / f_hz - 1) if f_hz and isfinite(out['f']) else float('nan')
    return out


def base_excitation_gain(r, zeta):
    """Closed-form |relative displacement / base displacement| of a base-excited oscillator, r = f/fn."""
    return r * r / sqrt((1 - r * r) ** 2 + (2 * zeta * r) ** 2)


# ------------------------------------------------------------------------------------- the region
KNEE = 0.55            # the soft stop starts at this fraction of the limit
STOP_SPEED = 4.0       # m/s of outward tissue speed the soft stop absorbs before the limit is reached
STOP_LOSS = 0.7        # damping of the soft stop, as a fraction of its own rate
CONTACT_TAU = 0.008    # s: how fast an overlap with a collider is pushed out (soft bodies give a little)
MAX_MICRO = 12         # most internal divisions of one substep


class Region:
    """State and parameters of one tissue mass.  Units: scene units and seconds."""

    def __init__(self, name, freq=(2.5, 2.0, 2.5), zeta=0.15, beta=0.0, max_disp=0.12, radius=0.08,
                 wall=0.03, mass_kg=0.5, taut=1.0, stop_speed=STOP_SPEED):
        self.name = name
        self.freq = list(freq)     # Hz along the anchor's local X, Y (out along the bone), Z (up)
        self.zeta = zeta
        self.beta = beta           # strain stiffening: w^2 (1 + beta (|y| / max_disp)^2)
        self.taut = taut           # stiffness ratio below rest (local -Z): skin and ligaments pull tight there
        self.max_disp = max_disp   # displacement limit (scene units), approached through a soft stop; 0 = none
        self.stop_speed = stop_speed   # scene units / s
        self.radius = radius       # tissue sphere radius for collisions
        self.wall = wall           # how far the mass may sink back into the body along -Y
        self.mass_kg = mass_kg     # reported, and used by the energy readout
        self.partner = None        # coupled region (left/right)
        self.partners = None       # or several (skirt hem: both ring neighbours)
        self.collide_partner = False
        self.g_rest = (0.0, 0.0, 0.0)  # gravity already in the modelled shape, in the anchor's own axes
        self.f_couple = 0.0        # Hz; adds w_c^2 (y - y_partner) to the force
        self.reset()

    def reset(self, t=None):
        self.y = (0.0, 0.0, 0.0); self.u = (0.0, 0.0, 0.0)
        self.t_prev = t; self.vt_prev = None; self.R_prev = None
        self.contact = False; self.peak = 0.0; self.energy = 0.0; self.clamped = 0; self.blown = False

    def omegas(self, soft=1.0):
        return [TAU * f * soft for f in self.freq]

    def links(self):
        if self.f_couple <= 0: return ()
        return self.partners if self.partners else ((self.partner,) if self.partner is not None else ())


def _stop(reg):
    """Soft stop: (knee radius, width d, peak acceleration A).  A s^2 over d absorbs stop_speed^2 / 2."""
    d = (1.0 - KNEE) * reg.max_disp
    return KNEE * reg.max_disp, d, 1.5 * (reg.stop_speed * reg.stop_speed) / d


def _stiffest(reg, w):
    """Fastest rate (rad/s) of the nonlinear terms, used to choose the internal step."""
    top = max(w); wc = TAU * reg.f_couple
    k = top * top * (3.0 * reg.beta + max(reg.taut - 1.0, 0.0)) + 2 * len(reg.links()) * (wc * wc)
    if reg.max_disp > 0: k += 2 * _stop(reg)[2] / _stop(reg)[1]
    return sqrt(k)


def _nonlinear(reg, R, w):
    """World acceleration from everything that is not the linear spring: stiffening, taut side, coupling, stop."""
    yl = mat_t_vec(R, reg.y); L = length(reg.y)
    q = L / reg.max_disp if reg.max_disp > 0 else 0.0
    s = reg.beta * (q * q) if reg.beta > 0 else 0.0
    a = [-w[i] * w[i] * s * yl[i] for i in range(3)]
    if yl[2] < 0: a[2] -= w[2] * w[2] * (reg.taut - 1.0) * yl[2]
    if reg.max_disp > 0:
        knee, d, A = _stop(reg)
        if L > knee:
            q = (L - knee) / d; k = -A * (q * q) / L
            a = [a[i] + k * yl[i] for i in range(3)]
    a = mat_vec(R, a)
    wc = TAU * reg.f_couple; wc2 = wc * wc
    for p in reg.links(): a = sub(a, mul(sub(reg.y, p.y), wc2))
    return a


def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def _spin(R, om, y): return mat_vec(R, _cross(om, mat_t_vec(R, y)))    # world velocity of a point turning with the body


def _bounce(u, vrel, n, restitution, friction):
    """Contact response for relative velocity vrel: normal impulse, then Coulomb friction bounded by it."""
    vn = dot(vrel, n)
    if vn >= 0: return u
    jn = -(1 + restitution) * vn
    vt = sub(vrel, mul(n, vn)); s = length(vt)
    u = add(u, mul(n, jn))
    return sub(u, mul(vt, min(friction * jn / s, 1.0))) if s > 1e-12 else u


def _half_turn(R0, R1, h):
    """Rotation half way from R0 to R1, and the spin (rad/s) between them in the anchor's own axes."""
    c = [mat_t_vec(R0, R1[k]) for k in range(3)]                  # columns of R0^T R1
    w = 0.5 * sqrt(max(1.0 + c[0][0] + c[1][1] + c[2][2], 1e-12))
    v = ((c[1][2] - c[2][1]) / (4 * w), (c[2][0] - c[0][2]) / (4 * w), (c[0][1] - c[1][0]) / (4 * w))
    om = mul(v, 4 * w / (2 * h))
    n = 1 / sqrt((1 + w) * (1 + w) + dot(v, v)); a = (1 + w) * n; x, y, z = mul(v, n)
    H = ((1 - 2 * (y * y + z * z), 2 * (x * y + a * z), 2 * (x * z - a * y)),
         (2 * (x * y - a * z), 1 - 2 * (x * x + z * z), 2 * (y * z + a * x)),
         (2 * (x * z + a * y), 2 * (y * z - a * x), 1 - 2 * (x * x + y * y)))
    return tuple(mat_vec(R0, H[k]) for k in range(3)), om


def step_group(items, h, method, soft=1.0, damp=1.0, restitution=0.0, friction=0.2):
    """Advance regions together by h.  items: [(region, R, t, g_world, colliders)], R = 3 orthonormal world columns
    and t = target, both at the END of the step.

    The target moves in a straight line within a step, so all of its acceleration is a velocity change at the
    start of the step: that is applied to u directly.  It is exact for that path and does not care if h varies.
    Springs use the rotation half way through the step.

    The linear spring-damper is stepped by `method`; stiffening, the taut side, coupling and the soft stop are
    half-kicks before and after it (Strang splitting: second order, and no energy gain at zero damping).  All
    regions kick, then all move, so left and right are treated alike whatever their order in the list.
    Colliders: ('capsule', a, b, r) or ('capsule', a, b, r, va, vb) with end velocities, and ('plane', o, n)."""
    jobs = []; rate = 0.0
    for reg, R1, t, g_world, cols in items:
        if reg.t_prev is None: reg.t_prev = t
        vt = mul(sub(t, reg.t_prev), 1.0 / h)
        if reg.vt_prev is not None: reg.u = sub(reg.u, sub(vt, reg.vt_prev))
        R, om = _half_turn(reg.R_prev, R1, h) if reg.R_prev is not None else (R1, (0.0, 0.0, 0.0))
        reg.t_prev, reg.vt_prev, reg.R_prev = t, vt, R1
        reg.contact = False
        w = reg.omegas(soft)
        rate = max(rate, _stiffest(reg, w))
        tune = [vrm_tuning(wi, reg.zeta * damp, h, method)[:2] for wi in w] if method.startswith('VRM') else None
        jobs.append((reg, R, t, vt, sub(mat_t_vec(R, g_world), reg.g_rest), om, w, cols, tune))

    n = 1 if method.startswith('VRM') else min(max(1, int(ceil(rate * h / 0.5))), MAX_MICRO)
    dh = h / n; push = 1.0 - exp(-dh / CONTACT_TAU)
    for _ in range(n):
        kicks = [_nonlinear(j[0], j[1], j[6]) for j in jobs]
        for (reg, R, t, vt, fl, om, w, cols, tune), a in zip(jobs, kicks):
            reg.u = add(reg.u, mul(a, 0.5 * dh))
            yl, ul = mat_t_vec(R, reg.y), mat_t_vec(R, reg.u)
            mid = add(reg.y, mul(reg.u, 0.5 * dh)); spin = _cross(om, mat_t_vec(R, mid))      # read half a step ahead
            ny, nu = [0.0] * 3, [0.0] * 3
            loss = _stop_loss(reg, mid)
            for i in range(3):
                z = reg.zeta * damp + loss / (2 * w[i])
                ny[i], nu[i] = step_axis(method, yl[i], ul[i], w[i], z, fl[i] + 2 * z * w[i] * spin[i], dh,
                                         tune[i] if tune and not loss else None)
            reg.y, reg.u = mat_vec(R, ny), mat_vec(R, nu)
        kicks = [_nonlinear(j[0], j[1], j[6]) for j in jobs]
        for (reg, R, t, vt, fl, om, w, cols, tune), a in zip(jobs, kicks):
            reg.u = add(reg.u, mul(a, 0.5 * dh))
        for (reg, R, t, vt, fl, om, w, cols, tune) in jobs:
            _contacts(reg, R, t, vt, om, cols, dh, push, restitution, friction)
        for j in jobs:                              # left against right, both moved equally
            reg = j[0]; p = reg.partner
            if not reg.collide_partner or p is None or not p.collide_partner: continue
            k = next((q for q in jobs if q[0] is p), None)
            if k is None or (p.partner is reg and p.name < reg.name): continue
            d = sub(add(j[2], reg.y), add(k[2], p.y)); dist = length(d); lim = reg.radius + p.radius
            if 1e-9 < dist < lim:
                nn = mul(d, 1.0 / dist); m = mul(nn, 0.5 * (lim - dist) * push)
                reg.y, p.y = add(reg.y, m), sub(p.y, m)
                vn = dot(sub(add(reg.u, j[3]), add(p.u, k[3])), nn)
                if vn < 0:
                    m = mul(nn, -0.5 * (1 + restitution) * vn)
                    reg.u, p.u = add(reg.u, m), sub(p.u, m)
                reg.contact = p.contact = True
        for j in jobs: _limit(j[0])
    for (reg, R, t, vt, fl, om, w, cols, tune) in jobs:
        reg.peak = max(reg.peak, length(reg.y))
        yl = mat_t_vec(R, reg.y)
        reg.energy = 0.5 * reg.mass_kg * (dot(reg.u, reg.u) + sum((w[i] * yl[i]) ** 2 for i in range(3)))


def _stop_loss(reg, y):
    """Extra damping rate (1/s) at y.  The soft stop is lossy, like stretched skin.  It goes into the oscillator's own
    damping, read half a step ahead, so a strong stop does not cost accuracy."""
    L = length(y)
    if reg.max_disp <= 0: return 0.0
    knee, d, A = _stop(reg)
    return STOP_LOSS * sqrt(2 * A / d * min((L - knee) / d, 1.0)) if L > knee else 0.0


def _contacts(reg, R, t, vt, om, cols, dh, push, restitution, friction):
    y, u = reg.y, reg.u
    yl = mat_t_vec(R, y)
    if yl[1] < -reg.wall:                       # chest/pelvis wall, which turns with the body
        n = R[1]
        y = add(y, mul(n, (-reg.wall - yl[1]) * push))
        u = _bounce(u, sub(u, _spin(R, om, y)), n, restitution, 0.0); reg.contact = True
    for c in cols:
        p = add(t, y)
        if c[0] == 'capsule':
            a, b, r = c[1], c[2], c[3]
            ab = sub(b, a); s = min(max(dot(sub(p, a), ab) / max(dot(ab, ab), 1e-12), 0.0), 1.0)
            d = sub(p, add(a, mul(ab, s))); dist = length(d); depth = r + reg.radius - dist
            if depth <= 0 or dist < 1e-9: continue
            n = mul(d, 1.0 / dist)
            vc = add(mul(c[4], 1 - s), mul(c[5], s)) if len(c) > 4 else (0.0, 0.0, 0.0)
        else:
            n = c[2]; depth = reg.radius - dot(sub(p, c[1]), n); vc = (0.0, 0.0, 0.0)
            if depth <= 0: continue
        y = add(y, mul(n, depth * push))
        u = _bounce(u, sub(add(u, vt), vc), n, restitution, friction); reg.contact = True
    reg.y, reg.u = y, u


def _limit(reg):
    """Last resort: the soft stop should make this rare.  reg.clamped counts how often it was needed."""
    L = length(reg.y)
    if reg.max_disp > 0 and L > reg.max_disp:
        n = mul(reg.y, 1.0 / L); reg.y = mul(n, reg.max_disp)
        vn = dot(reg.u, n)
        if vn > 0: reg.u = sub(reg.u, mul(n, vn))
        reg.clamped += 1
    if not all(isfinite(v) for v in reg.y + reg.u):     # an unstable integrator blew up: say so, start over
        reg.y, reg.u = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        reg.blown = True


def substep(reg, R, t, h, method, g_world, soft=1.0, damp=1.0, colliders=(), restitution=0.0, friction=0.2):
    """Advance one region on its own.  Coupled regions must go through step_group together."""
    step_group([(reg, R, t, g_world, colliders)], h, method, soft, damp, restitution, friction)
    return reg.y


# ------------------------------------------------------------------------------- the anchor's path
def path_velocity(t1, t0, tm, dt, dt_prev):
    """Velocity at t1 from three samples (second-order one-sided difference); two samples if tm is None."""
    v = mul(sub(t1, t0), 1.0 / dt)
    if tm is None: return v
    vp = mul(sub(t0, tm), 1.0 / dt_prev)
    return add(v, mul(sub(v, vp), dt / (dt + dt_prev)))


def hermite(t0, v0, t1, v1, dt, a):
    """Cubic between two frames.  Straight lines between frames jump in velocity at every frame, and the tissue
    feels each jump as a tap; this keeps velocity continuous."""
    a2, a3 = a * a, a * a * a
    return add(add(mul(t0, 2 * a3 - 3 * a2 + 1), mul(v0, dt * (a3 - 2 * a2 + a))),
               add(mul(t1, 3 * a2 - 2 * a3), mul(v1, dt * (a3 - a2))))


def static_sag(f_hz, g=9.81, beta=0.0, max_disp=0.0, taut=1.0, stop_speed=STOP_SPEED):
    """Resting displacement under a steady g along one axis, with every nonlinear term (bisection)."""
    r = Region('sag', freq=(f_hz,) * 3, beta=beta, max_disp=max_disp, taut=taut, stop_speed=stop_speed)
    I = ((1, 0, 0), (0, 1, 0), (0, 0, 1)); w = r.omegas(); lo, hi = 0.0, g / w[2] ** 2 * 1.01
    for _ in range(60):
        y = (lo + hi) / 2; r.y = (0.0, 0.0, -y)
        lo, hi = (y, hi) if w[2] ** 2 * y + _nonlinear(r, I, w)[2] < g else (lo, y)
    return min(lo, max_disp) if max_disp > 0 else lo


def measure_response(method, f_n, zeta, h, freqs, amp=1.0, settle_periods=12, measure_periods=4):
    """Stepped-sine base excitation on one axis: steady relative amplitude / base amplitude per frequency."""
    w = TAU * f_n
    tune = vrm_tuning(w, zeta, h, method)[:2] if method.startswith('VRM') else None
    out = []
    for fe in freqs:
        we = TAU * fe
        n_settle = int(settle_periods / fe / h) + 1
        n_meas = int(measure_periods / fe / h) + 1
        y = u = 0.0; t = 0.0; peak = 0.0
        for k in range(n_settle + n_meas):
            a_base = -amp * we * we * libm_sin(we * (t + 0.5 * h))
            y, u = step_axis(method, y, u, w, zeta, -a_base, h, tune)
            t += h
            if not isfinite(y):
                peak = float('inf'); break
            if k >= n_settle: peak = max(peak, abs(y))
        out.append(peak / amp)
    return out
