"""1D inversion behind one function, so that the engine can be replaced.

An engine takes (freqs, c, error, depth, settings) in Hz, m/s and m, and returns
(z, vs, curves, misfit): depths (nz,), accepted profiles (models, nz), their calculated
curves (models, nf), best first, and the best misfit. Add a new engine to ENGINES.
The "smooth" engine is separate, because it inverts the whole line at once: see smooth.py.
"""
import contextlib
import hashlib
import io
from dataclasses import astuple

import numpy as np

from .project import METHODS, Profile
from .smooth import invert_line, smooth_curve


def evodcinv_engine(freqs, c, error, depth, s):
    """Global search with evodcinv (CPSO) on disba's forward model.

    max_drop is the largest fall of Vs from one layer to the next. Without it the search also
    accepts a false fast crust, whose slowest mode is trapped below the surface. Accepted:
    curves within the error (misfit at most 1), or within 1.5 x the best if none is."""
    import progress
    from disba import PhaseDispersion
    from evodcinv import Curve as Observed, EarthModel, Layer
    t = 1 / freqs
    o = np.argsort(t)
    k, lo, hi = s.layers, s.vs_min / 1e3, s.vs_max / 1e3
    thick = 1.2 * depth / 1e3 / (k - 1)
    nu = [0.3, 0.45]
    model = EarthModel()
    for _ in range(k - 1):
        model.add(Layer([0.001, max(thick, 0.0015)], [lo, hi], nu))
    model.add(Layer(9.999, [lo, hi], nu))

    def drop(x):
        vs = x[k - 1:2 * k - 1]
        return 0.0 if (vs[1:] >= (1 - s.max_drop / 100) * vs[:-1]).all() else np.inf

    rng, pop = np.random.default_rng(s.seed), 20
    x0 = np.column_stack([rng.uniform(0.001, max(thick, 0.0015), (pop, k - 1)),
                          np.sort(rng.uniform(lo, hi, (pop, k)), axis=1),
                          rng.uniform(*nu, (pop, k))])
    model.configure(optimizer="cpso", misfit="rmse", dc=0.002, extra_terms=[drop],
                    optimizer_args=dict(popsize=pop, maxiter=s.iterations, seed=s.seed, x0=x0))
    # evodcinv's progress bar keeps the stream it found at import, which is missing without a console
    progress.Infinite.file = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()):
        res = model.invert([Observed(t[o], c[o] / 1e3, 0, "rayleigh", "phase",
                                     uncertainties=error[o] / 1e3)], maxrun=s.runs)
    z = np.arange(0.25, depth, 0.5)
    mis = np.asarray(res.misfits)
    ids = np.argsort(mis)
    ids = ids[mis[ids] <= max(1.0, 1.5 * mis.min())]
    ids = ids[np.unique(np.linspace(0, len(ids) - 1, min(len(ids), 300)).astype(int))]
    profiles, curves = [], []
    for i in ids:
        m = np.asarray(res.models[i])
        top = np.concatenate([[0], np.cumsum(m[:-1, 0])]) * 1e3
        profiles.append(m[np.searchsorted(top, z, side="right") - 1, 2] * 1e3)
        y = np.full(len(freqs), np.nan)
        if len(curves) < 60:                # enough to draw
            try:
                d = PhaseDispersion(m[:, 0], m[:, 1], m[:, 2], m[:, 3])(t[o], mode=0)
                y[o] = np.interp(t[o], d.period, d.velocity * 1e3, left=np.nan, right=np.nan)
            except Exception:               # disba finds no root for a few extreme models
                pass
            curves.append(y)
    return z, np.array(profiles), np.array(curves), float(mis[ids[0]])


ENGINES = {"evodcinv": evodcinv_engine}


def curve(project, pos, method):
    """The curve to invert: picks inside the wavelength limits, smoothed as set. NaN elsewhere."""
    from .imaging import reliable
    c = pos.curves[method]
    ok = reliable(project.freqs, c.pick, project.spacing, project.made_with["zone_length"])
    return smooth_curve(project.freqs, np.where(ok, c.pick, np.nan), errors(project, c), project.invert.curve_smoothing)


def errors(project, c):
    return np.maximum(np.nan_to_num(c.sd), project.invert.min_error / 100 * np.nan_to_num(c.pick))


def inputs(project, pos, method):
    """What goes into the inversion: (velocities, mask, error, depth)."""
    v = curve(project, pos, method)
    depth = project.invert.depth or project.made_with["zone_length"] / 2
    return v, np.isfinite(v), errors(project, pos.curves[method]), depth


def _hash(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p.tobytes() if isinstance(p, np.ndarray) else repr(p).encode())
    return h.hexdigest()


def keys(project):
    """Fingerprint of everything each inversion depends on: {(position, method): text}.
    In a smooth inversion every profile depends on the whole line."""
    s, out = astuple(project.invert), {}
    for i, pos in enumerate(project.positions):
        for m in pos.curves:
            v, ok, error, depth = inputs(project, pos, m)
            out[i, m] = _hash(s, depth, project.freqs[ok], v[ok], error[ok])
    if project.invert.engine == "smooth":
        for m in METHODS:
            line = _hash([(project.positions[i].x, k) for (i, n), k in out.items() if n == m])
            out.update({q: line for q in out if q[1] == m})
    return out


def usable(project, method):
    """Positions with enough picks to invert."""
    return [i for i, p in enumerate(project.positions) if method in p.curves and inputs(project, p, method)[1].sum() >= 8]


def _profile(z, vs, fit, ok, misfit, key, freqs, v, engine):
    full = np.full((len(fit), len(ok)), np.nan)
    full[:, ok] = fit
    return Profile(z, vs, full, misfit, key, float((v[ok] / freqs[ok]).max() / 2), engine)


def run(freqs, inp, settings, key):
    """One position with an engine from ENGINES."""
    v, ok, error, depth = inp
    z, vs, curves, misfit = ENGINES[settings.engine](freqs[ok], v[ok], error[ok], depth, settings)
    return _profile(z, vs, curves, ok, misfit, key, freqs, v, settings.engine)


def run_line(freqs, xs, inps, settings, keys_):
    """All positions of one method together, linked sideways."""
    items = [(x, freqs[ok], v[ok], e[ok], depth) for x, (v, ok, e, depth) in zip(xs, inps)]
    return [_profile(z, vs, fit[None], ok, mis, k, freqs, v, "smooth")
            for (z, vs, fit, mis), (v, ok, _, _), k in zip(invert_line(items, settings), inps, keys_)]
