"""Common Zone and CMPCC at one position: image, automatic pick and its spread."""
import numpy as np

from . import methods as m
from .project import Curve, Position


def image_position(line, x, p, vels, spacing):
    """p is an ImageSettings. A method is left out where the position has too few shots."""
    f, pos, short = line.freqs, Position(float(x)), 2 * spacing
    im, _, side = m.zone_images(line, x, p.zone_length, vels, p.min_offset, p.max_offset, p.min_receivers)
    if len(im) >= p.min_shots:
        c = _curve(lambda w=None: m.zone_stack(im, w), len(im), f, vels, p.resamples, short)
        c.count = len(im)
        for k, name in ((1, "forward"), (-1, "reverse")):
            if (side == k).sum() >= 2:
                setattr(c, name, m.pick(m.zone_stack(im[side == k]), f, vels, shortest=short))
        pos.curves["zone"] = c
    g, sp, n, _ = m.cmpcc_gathers(line, x, p.bin_width, p.max_spacing, p.min_offset, p.max_offset)
    has = n.sum(axis=1) > 0
    # four different spacings are the least that can define a phase slope with any redundancy
    if has.sum() >= p.min_shots and (n.sum(axis=0) > 0).sum() >= 4:
        g, n = g[has], n[has]
        c = _curve(lambda w=None: m.cmpcc_image(g, sp, n, f, vels, w), len(g), f, vels, p.resamples, short)
        c.count = int(n.sum())
        pos.curves["cmpcc"] = c
    return pos


def _curve(make, shots, f, vels, resamples, short):
    img = make()
    pick = m.pick(img, f, vels, shortest=short)
    sd = m.bootstrap(make, shots, f, vels, resamples, shortest=short) if resamples > 1 else np.zeros(len(f))
    return Curve(img, pick, pick.copy(), sd, 0, shots)


def reliable(freqs, c, spacing, length):
    """Picks inside the wavelength limits: over two receiver spacings, up to the zone length."""
    lam = c / freqs
    with np.errstate(invalid="ignore"):
        return np.isfinite(c) & (lam >= 2 * spacing) & (lam <= length)


def disagreement(a, b, ok):
    """Median difference of two curves in % of velocity; NaN if they share under 5 picks."""
    ok = ok & np.isfinite(a) & np.isfinite(b)
    return float(100 * np.median(np.abs(a[ok] / b[ok] - 1))) if ok.sum() >= 5 else np.nan
