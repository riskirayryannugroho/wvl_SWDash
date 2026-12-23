"""1D inversion behind one function, so that the engine can be replaced.

An engine takes (freqs, c, error, depth, settings) in Hz, m/s and m, and returns
(z, vs, curves, misfit): depths (nz,), accepted profiles (models, nz), their calculated
curves (models, nf), best first, and the best misfit. Add a new engine to ENGINES.
"""
import contextlib
import hashlib
import io
from dataclasses import astuple

import numpy as np

from .project import Profile
from .sample import spread
from .smooth import smooth_curve


def evodcinv_engine(freqs, c, error, depth, s):
    """Global search with evodcinv (CPSO), then even sampling of everything that fits as well.

    max_drop is the largest fall of Vs from one layer to the next. Without it the search also
    accepts a false fast crust, whose slowest mode is trapped below the surface. Accepted:
    curves within the error (misfit at most 1), or within 1.5 x the best if none is."""
    import progress
    from disba import DispersionError, PhaseDispersion
    from evodcinv import Curve as Observed, EarthModel, Layer
    from evodcinv._helpers import nafe_drake
    o = np.argsort(1 / freqs)
    t, c, error = 1 / freqs[o], c[o] / 1e3, error[o] / 1e3
    k, nu = s.layers, (0.3, 0.45)
    thick, vs = (0.001, max(1.2 * depth / 1e3 / (k - 1), 0.0015)), (s.vs_min / 1e3, s.vs_max / 1e3)
    model = EarthModel()
    for _ in range(k - 1):
        model.add(Layer(thick, vs, nu))
    model.add(Layer(9.999, vs, nu))

    # a model x is k - 1 thicknesses (km), k Vs (km/s) and k Poisson's ratios
    low, high = (np.repeat([thick[j], vs[j], nu[j]], [k - 1, k, k]) for j in (0, 1))

    def falls(x):
        v = x[k - 1:2 * k - 1]
        return (v[1:] < (1 - s.max_drop / 100) * v[:-1]).any()

    def curve(x):
        """Calculated velocities in km/s at the periods t, or None where the mode does not exist."""
        v, r = x[k - 1:2 * k - 1], x[2 * k - 1:]
        vp = v * np.sqrt((2 - 2 * r) / (1 - 2 * r))
        try:
            d = PhaseDispersion(np.append(x[:k - 1], 0.0), vp, v, nafe_drake(vp), dc=0.002)(t, mode=0)
        except DispersionError:
            return None
        return d.velocity if len(d.velocity) == len(t) else None

    def misfit(x):
        y = None if falls(x) else curve(x)
        return np.inf if y is None else np.sqrt((((y - c) / error) ** 2).mean())

    x0 = np.random.default_rng(s.seed).uniform(low, high, (20, len(low)))
    x0[:, k - 1:2 * k - 1].sort(axis=1)
    model.configure(optimizer="cpso", misfit="rmse", dc=0.002, extra_terms=[lambda x: np.inf if falls(x) else 0.0],
                    optimizer_args=dict(popsize=20, maxiter=s.iterations, seed=s.seed, x0=x0))
    # evodcinv's progress bar keeps the stream it found at import, which is missing without a console
    progress.Infinite.file = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()):
        res = model.invert([Observed(t, c, 0, "rayleigh", "phase", uncertainties=error)], maxrun=s.runs)
    found, mis = np.asarray(res.models), np.asarray(res.misfits)
    ratio = (found[:, :, 1] / found[:, :, 2]) ** 2
    found = np.column_stack([found[:, :-1, 0], found[:, :, 2], (ratio - 2) / (2 * ratio - 2)])
    best, limit = found[mis.argmin()], max(1.0, 1.5 * mis.min())
    models = spread(misfit, found[mis <= limit], low, high, limit, s.seed)

    z = np.arange(0.25, depth, 0.5)
    base = np.cumsum(models[:, :k - 1], axis=1) * 1e3
    profiles = np.array([m[k - 1:2 * k - 1][np.searchsorted(b, z, side="right")] for m, b in zip(models, base)]) * 1e3
    fit = np.full((1, len(t)), np.nan)
    y = curve(best)
    if y is not None:
        fit[0, o] = y * 1e3
    return z, profiles, fit, float(mis.min())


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
    """Fingerprint of everything each inversion depends on: {(position, method): text}."""
    # raise the number when the engine changes, so that older results show as out of date
    s, out = (2, astuple(project.invert)), {}
    for i, pos in enumerate(project.positions):
        for m in pos.curves:
            v, ok, error, depth = inputs(project, pos, m)
            out[i, m] = _hash(s, depth, project.freqs[ok], v[ok], error[ok])
    return out


def usable(project, method):
    """Positions with enough picks to invert."""
    return [i for i, p in enumerate(project.positions) if method in p.curves and inputs(project, p, method)[1].sum() >= 8]


def run(freqs, inp, settings, key):
    """One position with an engine from ENGINES."""
    v, ok, error, depth = inp
    z, vs, curves, misfit = ENGINES[settings.engine](freqs[ok], v[ok], error[ok], depth, settings)
    fit = np.full((len(curves), len(freqs)), np.nan)
    fit[:, ok] = curves
    return Profile(z, vs, fit, misfit, key, float((v[ok] / freqs[ok]).max() / 2))
