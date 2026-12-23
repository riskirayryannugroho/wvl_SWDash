"""Smooth inversion of a whole line: neighbouring layers and neighbouring profiles are linked.

Damped least squares on log Vs of fixed layers. The link between profiles follows the laterally
constrained inversion of Socco et al. (2009), the link between layers is the smoothing operator
of an Occam-type inversion. Both are given as the change allowed from one to the next, so a
larger number is a weaker link. The uncertainty is the linearised spread around the best model.
"""
import numpy as np

POISSON = 0.375         # middle of the range the layered search uses; Vs hardly depends on it
DENSITY = 1.9           # g/cm3
VP_RATIO = np.sqrt((2 - 2 * POISSON) / (1 - 2 * POISSON))
SAMPLES = 200


def curve(thick, vs, freqs):
    """Fundamental Rayleigh phase velocity in m/s; NaN where none is found."""
    from disba import DispersionError, PhaseDispersion
    t = 1 / freqs
    o = np.argsort(t)
    out = np.full(len(freqs), np.nan)
    try:
        v = vs / 1e3
        d = PhaseDispersion(np.append(thick, 0.0) / 1e3, v * VP_RATIO, v, np.full(len(v), DENSITY), dc=0.002)(t[o], mode=0)
        out[o] = np.interp(t[o], d.period, d.velocity * 1e3, left=np.nan, right=np.nan)
    except DispersionError:
        pass
    return out


def layers(depth, n):
    """Thicknesses that grow with depth, as resolution falls; the last layer is the half-space."""
    grow = 1.15 ** np.arange(n - 1)
    return depth * grow / grow.sum()


def start(freqs, c, thick, lo, hi):
    """Rule of thumb: a wave of length L mostly feels Vs = 1.1 c near depth L / 2.5."""
    top = np.concatenate([[0], np.cumsum(thick)])
    mid = np.append((top[1:] + top[:-1]) / 2, top[-1] * 1.2)
    depth = c / freqs / 2.5
    o = np.argsort(depth)
    v = np.interp(mid, depth[o], np.maximum.accumulate(1.1 * c[o]))
    return np.log(np.clip(v, lo * 1.02, hi * 0.98))


def invert_line(items, s):
    """items: one (x, freqs, c, error, depth) per position. s: InvertSettings.
    Returns per item (z, vs samples, curve of the best model, misfit)."""
    n, k = len(items), s.smooth_layers
    depth = items[0][4]
    thick = layers(depth, k)
    lo, hi = np.log(s.vs_min), np.log(s.vs_max)
    m = np.array([start(f, c, thick, s.vs_min, s.vs_max) for _, f, c, _, _ in items])
    link = _links(np.array([i[0] for i in items]), k, s)

    def misfit(model):
        res = [(curve(thick, np.exp(v), f) - c) / e for v, (_, f, c, e, _) in zip(model, items)]
        # a period without a solution counts as a miss of 5 errors, so such models are avoided
        res = [np.where(np.isfinite(r), r, 5.0) for r in res]
        return res, sum((r ** 2).sum() for r in res) + ((link @ model.ravel()) ** 2).sum()

    res, cost = misfit(m)
    damp, rounds, settled = 1e-3, 12, False
    for it in range(rounds + 1):
        jac = [_jacobian(thick, v, i) for v, i in zip(m, items)]
        a, b = link.T @ link, -(link.T @ (link @ m.ravel()))
        for p in range(n):
            q = slice(p * k, (p + 1) * k)
            a[q, q] += jac[p].T @ jac[p]
            b[q] -= jac[p].T @ res[p]
        if settled or it == rounds:     # a now belongs to the final model
            break
        better = False
        for _ in range(6):
            step = np.linalg.solve(a + damp * np.diag(np.diag(a)), b)
            new = np.clip(m + np.clip(step, -0.4, 0.4).reshape(n, k), lo, hi)
            r2, c2 = misfit(new)
            if c2 < cost:
                settled, better = (cost - c2) / cost < 1e-3, True
                m, res, cost, damp = new, r2, c2, max(damp / 5, 1e-6)
                break
            damp = max(damp * 8, 1e-3)
        if not better:
            break
    # samples come in +/- pairs, so that their median is the best model itself
    root = np.linalg.cholesky(np.linalg.inv(a + 1e-9 * np.eye(n * k)))
    noise = np.random.default_rng(s.seed).standard_normal((SAMPLES // 2, n * k)) @ root.T
    models = np.exp(np.clip(m.ravel() + np.concatenate([noise, -noise]), lo, hi)).reshape(SAMPLES, n, k)
    z = np.arange(0.25, depth, 0.5)
    at = np.searchsorted(np.cumsum(thick), z, side="right").clip(0, k - 1)
    return [(z, models[:, p][:, at], curve(thick, np.exp(m[p]), items[p][1]), float(np.sqrt((res[p] ** 2).mean())))
            for p in range(n)]


def _jacobian(thick, m, item):
    """Change of the scaled curve with log Vs of each layer, by central differences."""
    _, f, _, e, _ = item
    out, h = np.zeros((len(f), len(m))), 0.02
    for j in range(len(m)):
        d = np.zeros(len(m))
        d[j] = h
        out[:, j] = (curve(thick, np.exp(m + d), f) - curve(thick, np.exp(m - d), f)) / (2 * h) / e
    return np.nan_to_num(out)


def _links(x, k, s):
    """Differences between layers and between profiles, divided by the change allowed.
    The change allowed between profiles grows with the square root of their distance."""
    n, rows = len(x), []
    down = np.log(1 + s.link_down / 100)
    for p in range(n):
        for j in range(k - 1):
            r = np.zeros(n * k)
            r[p * k + j], r[p * k + j + 1] = -1 / down, 1 / down
            rows.append(r)
    if s.link_side > 0 and n > 1:
        gap = np.diff(x)
        side = np.log(1 + s.link_side / 100) * np.sqrt(gap / np.median(gap))
        for p in range(n - 1):
            for j in range(k):
                r = np.zeros(n * k)
                r[p * k + j], r[(p + 1) * k + j] = -1 / side[p], 1 / side[p]
                rows.append(r)
    return np.array(rows)


def smooth_curve(freqs, c, error, octaves):
    """Smooth a picked curve along log frequency; NaN picks stay NaN.

    Penalised least squares (Whittaker) on slowness: picks with a small error keep their place,
    uncertain ones follow their neighbours. Features narrower than `octaves` are removed."""
    out, ok = np.array(c, float), np.isfinite(c)
    if octaves <= 0 or ok.sum() < 5:
        return out
    x = np.log2(freqs[ok])
    w = 1 / np.maximum(error[ok], 0.005 * c[ok]) ** 2
    w = np.clip(w / np.median(w), 1e-3, 10)
    h = np.diff(x)
    n = ok.sum()
    d = np.zeros((n - 2, n))
    for i in range(n - 2):          # second derivative on uneven steps
        a, b = h[i], h[i + 1]
        d[i, i:i + 3] = 2 / (a * (a + b)), -2 / (a * b), 2 / (b * (a + b))
        d[i] *= np.sqrt((a + b) / 2)
    dens = np.gradient(x)           # so that the result does not depend on how dense the picks are
    lam = (octaves / (2 * np.pi)) ** 4
    out[ok] = 1 / np.linalg.solve(np.diag(w * dens) + lam * d.T @ d, w * dens / c[ok])
    return out
