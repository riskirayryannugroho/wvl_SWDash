"""1D inversion behind one function, so that the engine can be replaced.

An engine takes (freqs, c, error, depth, settings) in Hz, m/s and m, and returns
(z, vs, curves, misfit): depths (nz,), accepted profiles (models, nz), their calculated
curves (models, nf) and the best misfit. Add a new engine to ENGINES.
"""
import contextlib
import hashlib
import io

import numpy as np

from .project import Profile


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


def inputs(project, pos, method):
    """Picks that go into the inversion: (mask, error, depth), after the wavelength limits."""
    from .imaging import reliable
    c, length = pos.curves[method], project.made_with["zone_length"]
    ok = reliable(project.freqs, c.pick, project.spacing, length)
    error = np.maximum(np.nan_to_num(c.sd), project.invert.min_error / 100 * np.nan_to_num(c.pick))
    return ok, error, project.invert.depth or length / 2


def key(project, pos, method):
    """Fingerprint of everything one inversion depends on."""
    from dataclasses import astuple
    ok, error, depth = inputs(project, pos, method)
    h = hashlib.sha256(repr((astuple(project.invert), depth)).encode())
    for a in (project.freqs[ok], pos.curves[method].pick[ok], error[ok]):
        h.update(a.tobytes())
    return h.hexdigest()


def job(project, pos, method):
    """Arguments of run(), or None where there are too few usable picks."""
    ok, error, depth = inputs(project, pos, method)
    if ok.sum() < 8:
        return None
    return project.freqs, pos.curves[method].pick, error, ok, depth, project.invert, key(project, pos, method)


def run(freqs, c, error, ok, depth, settings, fingerprint):
    z, vs, curves, misfit = ENGINES[settings.engine](freqs[ok], c[ok], error[ok], depth, settings)
    fit = np.full((len(curves), len(freqs)), np.nan)
    fit[:, ok] = curves
    return Profile(z, vs, fit, misfit, fingerprint, float((c[ok] / freqs[ok]).max() / 2))
