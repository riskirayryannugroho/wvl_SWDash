"""Moving Zone and CMPCC gathers and their dispersion images.

Images are arrays (velocity, frequency). Both routes return one image per shot-resample,
so the same bootstrap over shots gives the uncertainty of either.
"""
import numpy as np


def _unit(z):
    a = np.abs(z)
    return np.divide(z, a, out=np.zeros_like(z), where=a > 0)


def phase_shift(gather, dist, freqs, vels):
    """Phase-shift transform (Park et al. 1998). gather (n, nf) at distances dist (n,)."""
    steer = np.exp(2j * np.pi * freqs[None, None] * dist[None, :, None] / vels[:, None, None])
    return np.abs(np.einsum("vnf,nf->vf", steer, _unit(gather))) / max(len(dist), 1)


def _norm(img):
    top = img.max(axis=0, keepdims=True)
    return np.divide(img, top, out=np.zeros_like(img), where=top > 0)


# ---- Moving Zone ---------------------------------------------------------------------------

def zone_images(line, centre, length, vels, min_off, max_off, min_rx=8):
    """One normalised image per suitable shot. Returns images, shot ids, +1 forward/-1 reverse."""
    inz = np.abs(line.rx - centre) <= length / 2 + 1e-6
    out, ids, sign = [], [], []
    for s, sx in enumerate(line.sx):
        use = inz & line.live[s]
        if use.sum() < min_rx:
            continue
        off = line.rx[use] - sx
        if off.min() < 0 < off.max():          # shot inside the zone
            continue
        d = np.abs(off)
        if d.min() < min_off or d.min() > max_off:
            continue
        out.append(_norm(phase_shift(line.spec[s, use], d, line.freqs, vels)))
        ids.append(s)
        sign.append(1 if off.min() >= 0 else -1)
    return np.array(out), np.array(ids), np.array(sign)


def zone_stack(images, weights=None):
    """Stack of per-shot images, normalised at each frequency."""
    w = np.ones(len(images)) if weights is None else weights
    return _norm(np.tensordot(w, images, axes=1))


# ---- One Ensemble --------------------------------------------------------------------------

def single_terms(gather, dist, freqs, vels):
    """What each receiver adds to the phase-shift image (velocities, receivers, nf), so that redrawing the
    receivers only needs another sum."""
    return np.exp(2j * np.pi * freqs[None, None] * dist[None, :, None] / vels[:, None, None]) * _unit(gather)


def single_image(terms, weights=None):
    """Phase-shift image of one record, normalised at each frequency."""
    w = np.ones(terms.shape[1]) if weights is None else weights
    return _norm(np.abs(np.einsum("n,vnf->vf", w, terms)))


# ---- CMPCC (Hayashi and Suzuki 2004) -------------------------------------------------------

def cmpcc_gathers(line, centre, bin_width, max_spacing, min_off, max_off, whiten=False):
    """Correlations of trace pairs whose midpoint is in the bin, summed per spacing, per shot.

    Returns gathers (shots, spacings, nf), spacings, pair counts (shots, spacings), signs.
    Each pair is oriented away from its shot, so its phase is k x spacing whichever side
    the shot is on. Pairs that straddle the shot are not used.

    As in the paper, the traces keep their amplitude, so within one spacing a strong pair counts
    more than a weak one. `whiten` removes it first, which makes every pair and frequency equal.
    Adding up spectra is the same as the paper's stacking in the time domain.
    """
    rx = line.rx
    i, j = np.triu_indices(len(rx), 1)
    d = rx[j] - rx[i]
    mid = (rx[i] + rx[j]) / 2
    ok = (np.abs(mid - centre) <= bin_width / 2 + 1e-6) & (d <= max_spacing + 1e-6)
    i, j, d = i[ok], j[ok], np.round(d[ok], 3)
    sp, which = np.unique(d, return_inverse=True)
    ns, nf = len(line.sx), len(line.freqs)
    g = np.zeros((ns, len(sp), nf), complex)
    n = np.zeros((ns, len(sp)), int)
    sign = np.zeros(ns, int)
    for s, sx in enumerate(line.sx):
        fwd, rev = rx[i] >= sx, rx[j] <= sx
        near = np.minimum(np.abs(rx[i] - sx), np.abs(rx[j] - sx))
        use = (fwd | rev) & line.live[s][i] & line.live[s][j] & (near >= min_off) & (near <= max_off)
        if not use.any():
            continue
        a, b = np.where(fwd, i, j)[use], np.where(fwd, j, i)[use]   # a nearer the shot
        u = _unit(line.spec[s]) if whiten else line.spec[s]
        np.add.at(g[s], which[use], u[b] * np.conj(u[a]))
        np.add.at(n[s], which[use], 1)
        sign[s] = 1 if fwd[use].mean() >= .5 else -1
    return g, sp, n, sign


def cmpcc_image(g, sp, n, freqs, vels, weights=None, max_waves=None, guide=None):
    """Image of the CMPCC gather: equal spacings are stacked first, then transformed.

    max_waves limits spacings to that many wavelengths at each frequency (after the idea of
    Ikeda et al. 2013); guide is a first pick giving the wavelength.
    """
    w = np.ones(len(g)) if weights is None else weights
    fold = np.tensordot(w, n, axes=1)
    keep = fold > 0
    stack = np.tensordot(w, g, axes=1)[keep]
    if max_waves:
        limit = np.maximum(max_waves * guide / freqs, np.sort(sp[keep])[min(4, keep.sum() - 1)])
        stack = np.where(sp[keep][:, None] <= limit[None], stack, 0)
    return _norm(phase_shift(stack, sp[keep], freqs, vels))


# ---- Picking and uncertainty ---------------------------------------------------------------

def pick(img, freqs, vels, jump=0.12, shortest=0.0, start=None):
    """Follow the ridge outwards from `start`, a (frequency index, velocity) pair, or from its
    clearest frequency if none is given; refine each peak with a parabola.

    Wavelengths under `shortest` (two receiver spacings) are aliased and never picked.
    """
    img = np.where(vels[:, None] / freqs[None] >= shortest, img, 0.0)
    if start is None:
        # clearest start: the narrowest peak in the middle half of the band
        width = (img > 0.8).sum(axis=0) * np.gradient(vels).mean()
        q = slice(len(freqs) // 4, max(3 * len(freqs) // 4, len(freqs) // 4 + 1))
        start = q.start + int(np.argmin(width[q]))
        k0 = int(np.argmax(img[:, start]))
    else:
        start, v0 = start
        near = np.flatnonzero(np.abs(vels - v0) <= jump * v0)
        k0 = int(near[np.argmax(img[near, start])])
    out = np.full(len(freqs), np.nan)

    def refine(k, f):
        if 0 < k < len(vels) - 1:
            a, b, c = img[k - 1:k + 2, f]
            den = a - 2 * b + c
            if den < 0:
                return vels[k] + np.clip(0.5 * (a - c) / den, -1, 1) * (vels[k + 1] - vels[k])
        return vels[k]

    out[start] = refine(k0, start)
    for rng in (range(start + 1, len(freqs)), range(start - 1, -1, -1)):
        last = out[start]
        for f in rng:
            near = np.flatnonzero(np.abs(vels - last) <= jump * last)
            k = near[np.argmax(img[near, f])]
            last = out[f] = refine(k, f)
    return out


def bootstrap(make_image, count, freqs, vels, n=40, seed=0, shortest=0.0):
    """Spread (standard deviation) of the picks when shots (One Ensemble: receivers) are
    redrawn with replacement."""
    rng = np.random.default_rng(seed)
    picks = []
    for _ in range(n):
        w = np.bincount(rng.integers(0, count, count), minlength=count).astype(float)
        picks.append(pick(make_image(w), freqs, vels, shortest=shortest))
    return np.std(picks, axis=0, ddof=1)
