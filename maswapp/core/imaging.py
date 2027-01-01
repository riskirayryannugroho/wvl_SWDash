"""One position with Moving Zone or CMPCC: image, automatic pick and its spread."""
import numpy as np

from . import methods as m
from .project import Curve, Position


def image_position(line, x, method, p, vels, spacing):
    """p is an ImageSettings. None where the position has too few shots."""
    f, short = line.freqs, 2 * spacing
    if method == "zone":
        im, _, side = m.zone_images(line, x, p.zone_length, vels, p.min_offset, p.max_offset, p.min_receivers)
        if len(im) < p.min_shots:
            return None
        c = _curve(lambda w=None: m.zone_stack(im, w), len(im), f, vels, p.resamples, short)
        c.count = len(im)
        for k, name in ((1, "forward"), (-1, "reverse")):
            if (side == k).sum() >= 2:
                setattr(c, name, m.pick(m.zone_stack(im[side == k]), f, vels, shortest=short))
        return Position(float(x), c)
    g, sp, n, _ = m.cmpcc_gathers(line, x, p.bin_width, p.max_spacing, p.min_offset, p.max_offset, p.whiten)
    has = n.sum(axis=1) > 0
    # four different spacings are the least that can define a phase slope with any redundancy
    if has.sum() < p.min_shots or (n.sum(axis=0) > 0).sum() < 4:
        return None
    g, n = g[has], n[has]
    c = _curve(lambda w=None: m.cmpcc_image(g, sp, n, f, vels, w), len(g), f, vels, p.resamples, short)
    c.count = int(n.sum())
    return Position(float(x), c)


def image_ensemble(x, span, record, spec, offset, freqs, p, vels):
    """One Ensemble: spec (receivers, nf) at signed distances from the source. With one shot there are no others
    to redraw, so the spread of the picks comes from redrawing the receivers."""
    d = np.abs(offset)
    gap = float(np.median(np.diff(np.sort(offset))))
    terms = m.single_terms(spec, d, freqs, vels)
    c = _curve(lambda w=None: m.single_image(terms, w), len(d), freqs, vels, p.resamples, 2 * gap)
    c.count, c.shots, c.record, (c.lo, c.hi) = len(d), 1, record, span
    c.spacing, c.length = gap, float(np.ptp(d))
    sides = (("forward", offset >= 0), ("reverse", offset <= 0))
    if all(on.sum() >= p.min_receivers for _, on in sides):
        for name, on in sides:
            setattr(c, name, m.pick(m.single_image(terms[:, on]), freqs, vels, shortest=2 * gap))
    return Position(float(x), c)


def cmp_gather(line, x, p):
    """The stacked correlations of one midpoint as traces, ordered by spacing: what CMPCC images.
    Returns spacings (n,), lag times (nt,) and traces (n, nt)."""
    g, sp, n, _ = m.cmpcc_gathers(line, x, p.bin_width, p.max_spacing, p.min_offset, p.max_offset, p.whiten)
    fold = n.sum(axis=0)
    keep = fold > 0
    sp, stack = sp[keep], g.sum(axis=0)[keep] / fold[keep][:, None]
    f = line.freqs
    # the spectrum repeats after 1 / frequency step, so half of that is free of wrap-around
    end = min(0.5 / (f[1] - f[0]), 1.5 * p.max_spacing / p.vmin)
    t = np.arange(-0.15 * end, end, 0.25 / f[-1] / 2)
    # tapered at the ends of the band to calm the ringing
    taper = np.hanning(len(f) + 2)[1:-1]
    return sp, t, (stack * taper @ np.exp(2j * np.pi * f[:, None] * t[None])).real


def _curve(make, shots, f, vels, resamples, short):
    img = make()
    pick = m.pick(img, f, vels, shortest=short)
    sd = m.bootstrap(make, shots, f, vels, resamples, shortest=short) if resamples > 1 else np.zeros(len(f))
    return Curve(img, pick, pick.copy(), sd, 0, shots)


def reliable(freqs, c, spacing, length):
    """Picks inside the wavelength limits: over two receiver spacings, up to `length`."""
    lam = c / freqs
    with np.errstate(invalid="ignore"):
        return np.isfinite(c) & (lam >= 2 * spacing) & (lam <= length)


def disagreement(a, b, ok):
    """Median difference of two curves in % of velocity; NaN if they share under 5 picks."""
    ok = ok & np.isfinite(a) & np.isfinite(b)
    return float(100 * np.median(np.abs(a[ok] / b[ok] - 1))) if ok.sum() >= 5 else np.nan
