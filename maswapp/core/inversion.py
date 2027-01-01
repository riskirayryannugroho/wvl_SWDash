"""1D inversion behind one function, so that the engine can be replaced.

An engine takes (freqs, c, error, depth, settings, report) in Hz, m/s and m, and returns
(z, vs, curves, misfit): depths (nz,), accepted profiles (models, nz), their calculated
curves (models, nf), best first, and the best misfit. Add a new engine to ENGINES.

While it works it may call report(said, z, vs, curve), if given: what it is doing, the depths, the Vs
found so far as (1, nz) or as (3, nz) for the 16, 50 and 84% values, and its curve (nf,) or None.
"""
import contextlib
import hashlib
import io
from dataclasses import astuple

import numpy as np

from .project import Profile
from .sample import spread
from .smooth import smooth_curve


POPULATION = 20     # models per step of the search


def evodcinv_engine(freqs, c, error, depth, s, report=None):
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

    z = np.arange(0.25, depth, 0.5)

    def layered(models):
        """Vs in m/s at the depths z, one row per model."""
        base = np.cumsum(models[:, :k - 1], axis=1) * 1e3
        return np.array([m[k - 1:2 * k - 1][np.searchsorted(b, z, side="right")] for m, b in zip(models, base)]) * 1e3

    # evodcinv has no hook for its progress, but it calls these two for each model, in this order
    tried, now, best, best_y = 0, None, (np.inf, None), None

    def told():
        if report and best[1] is not None:
            report(f"Searching: {tried} models tried, best misfit {best[0]:.2f}", z, layered(best[1][None]), best_y)

    def drop(x):
        nonlocal tried, now
        if tried and tried % POPULATION == 0:
            told()
        tried, now = tried + 1, x
        return np.inf if falls(x) else 0.0

    def rmse(r):
        nonlocal best, best_y
        m = np.sqrt((r ** 2).mean())
        if m < best[0]:
            best, best_y = (m, now.copy()), np.empty(len(t))
            best_y[o] = (c + r * error) * 1e3
        return m

    x0 = np.random.default_rng(s.seed).uniform(low, high, (POPULATION, len(low)))
    x0[:, k - 1:2 * k - 1].sort(axis=1)
    model.configure(optimizer="cpso", misfit=rmse, dc=0.002, extra_terms=[drop],
                    optimizer_args=dict(popsize=POPULATION, maxiter=s.iterations, seed=s.seed, x0=x0))
    # evodcinv's progress bar keeps the stream it found at import, which is missing without a console
    progress.Infinite.file = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()):
        res = model.invert([Observed(t, c, 0, "rayleigh", "phase", uncertainties=error)], maxrun=s.runs)
    found, mis = np.asarray(res.models), np.asarray(res.misfits)
    ratio = (found[:, :, 1] / found[:, :, 2]) ** 2
    found = np.column_stack([found[:, :-1, 0], found[:, :, 2], (ratio - 2) / (2 * ratio - 2)])
    top, limit = found[mis.argmin()], max(1.0, 1.5 * mis.min())
    told()
    models = spread(misfit, found[mis <= limit], low, high, limit, s.seed, report and (lambda n, of, p: report(
        f"Sampling the models that fit: step {n} of {of}", z, np.percentile(layered(p), [16, 50, 84], axis=0), best_y)))
    fit = np.full((1, len(t)), np.nan)
    y = curve(top)
    if y is not None:
        fit[0, o] = y * 1e3
    return z, layered(models), fit, float(mis.min())


ENGINES = {"evodcinv": evodcinv_engine}


def curve(project, pos):
    """The curve to invert: picks inside the wavelength limits, smoothed as set. NaN elsewhere."""
    from .imaging import reliable
    c = pos.curve
    ok = reliable(project.freqs, c.pick, *project.limits(c))
    return smooth_curve(project.freqs, np.where(ok, c.pick, np.nan), errors(project, c), project.invert.curve_smoothing)


def from_picks(project, pos):
    """1D Vs read straight off the curve, before any inversion: (depth, Vs), shallow first.

    The one-third wavelength transform: each phase velocity is put, as it is, at a third of its
    wavelength. A rough guide only. The search does not start from it."""
    v = curve(project, pos)
    ok = np.isfinite(v)
    z = v[ok] / project.freqs[ok] / 3
    o = np.argsort(z)
    return z[o], v[ok][o]


def errors(project, c):
    return np.maximum(np.nan_to_num(c.sd), project.invert.min_error / 100 * np.nan_to_num(c.pick))


def inputs(project, pos):
    """What goes into the inversion: (velocities, mask, error, depth)."""
    v = curve(project, pos)
    return v, np.isfinite(v), errors(project, pos.curve), project.invert.depth or project.limits(pos.curve)[1] / 2


def _hash(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p.tobytes() if isinstance(p, np.ndarray) else repr(p).encode())
    return h.hexdigest()


def key(project, pos):
    """Fingerprint of everything one inversion depends on."""
    v, ok, error, depth = inputs(project, pos)
    # raise the number when the engine changes, so that older results show as out of date
    return _hash((2, astuple(project.invert)), depth, project.freqs[ok], v[ok], error[ok])


def run(freqs, inp, settings, key, report=None):
    """One position with an engine from ENGINES. report: see Step in tasks.py."""
    v, ok, error, depth = inp

    def told(said, z, vs, y):
        whole = np.full(len(freqs), np.nan)
        if y is not None:
            whole[ok] = y
        report(said, z, vs, whole)
    z, vs, curves, misfit = ENGINES[settings.engine](freqs[ok], v[ok], error[ok], depth, settings, report and told)
    fit = np.full((len(curves), len(freqs)), np.nan)
    fit[:, ok] = curves
    return Profile(z, vs, fit, misfit, key, float((v[ok] / freqs[ok]).max() / 2))
