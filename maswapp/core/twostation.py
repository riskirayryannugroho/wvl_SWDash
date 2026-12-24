"""Two-station CWTCC analysis and surface-wave tomography (Ikeda and Tsuji, 2020).

For every pair of receivers the cross-coherences of all shots are stacked and turned into the
time-frequency domain with a complex Morlet wavelet. The time of the largest amplitude gives the
group velocity, which places a window on the surface wave. Inside that window the phase is
compared with the wavelet propagator, which gives the phase velocity up to whole cycles; a CMPCC
curve at the same midpoint settles the cycles. Tomography then turns the curves of all pairs into
one curve per place. Equation numbers are those of the paper.
"""
from dataclasses import dataclass, replace

import numpy as np

from . import methods as m
from .project import Curve, Position

W0 = 6.0            # centre of the Morlet wavelet, radians
GROUP = 0.5, 1.2    # group velocities looked for, as parts of the CMPCC phase velocity
LONGEST, SHORTEST = 2.0, 1 / 3      # equation 10: wavelengths of a pair, in units of its spacing
ERROR = 0.02        # equation 13: error of a phase velocity, as a part of the typical one


def band(p, top=np.inf):
    """ImageSettings whose frequency axis suits the wavelets: wider and finer than the image. `top` is
    the highest frequency that the records hold."""
    window = p.max_spacing / (GROUP[0] * p.vmin) + W0 / (np.pi * p.fmin)
    df = min(p.df, 1 / (4 * window))
    return replace(p, fmin=max(0.5 * p.fmin, df), fmax=max(p.fmax, min(1.5 * p.fmax, 0.98 * top)), df=df)


def pairs(rx, p):
    """Receiver pairs with a suitable spacing: indices i < j."""
    i, j = np.triu_indices(len(rx), 1)
    d = rx[j] - rx[i]
    ok = (d >= p.min_spacing - 1e-6) & (d <= p.max_spacing + 1e-6)
    return i[ok], j[ok]


def shots_used(sx, lo, hi, p):
    """Shots suitable for the pair at lo < hi. The nearest offset is at least the spacing of the
    pair, because the wave is not plane close to the source. Broadcasts."""
    near = np.maximum(lo - sx, sx - hi)
    return (near >= np.maximum(p.min_offset, hi - lo) - 1e-6) & (near <= p.max_offset + 1e-6)


class Wavelets:
    """The wavelet transform (equation 1) of spectra on the axis `xi`, at the frequencies `freqs`."""

    def __init__(self, freqs, xi, end):
        self.freqs, self.blocks = freqs, []
        for f in freqs:
            sigma = W0 / (2 * np.pi * f)
            t = np.arange(-2 * sigma, end + 2 * sigma, sigma / 4)
            g = np.exp(-0.5 * W0 ** 2 * (xi / f - 1) ** 2)
            on = g > 1e-4
            # W_u of equation 5, without the turning at f, on lags that cover every delay
            lag = np.arange(-end - 3 * sigma, end + 3 * sigma, sigma / 32)
            unit = np.exp(2j * np.pi * lag[:, None] * (xi[on] - f)) @ g[on]
            self.blocks.append((t, on, g[on] * np.exp(2j * np.pi * t[:, None] * xi[on]), lag, unit))

    def forward(self, k, spec):
        """spec (n, nxi) -> transform (nt, n) at frequency k."""
        _, on, e, _, _ = self.blocks[k]
        return e @ spec[:, on].T

    def compare(self, k, seen, delay):
        """Observed (nt, n) against predicted phase for the group times (n,). Returns the weights of
        equation 9, scaled to a sum of 1, and the phase of the observed over that of the prediction
        for a pair without phase difference, so that exp(-i k X) is what remains to be found."""
        t, _, _, lag, unit = self.blocks[k]
        u = np.interp(t[:, None] - delay, lag, unit)
        weight = np.abs(u)
        # equation 5: exp(-iX(k - f k')) W_u(t - delay); f k' X is the turning at f over the delay,
        # which cancels against the one left out of `unit`
        ratio = m._unit(seen) * np.conj(m._unit(u)) * np.exp(-2j * np.pi * self.freqs[k] * t)[:, None]
        return weight / weight.sum(axis=0), ratio


def group_times(w, seen, start, first, last):
    """Arrival times of the group wave, {frequency index: (n,)}, from the transforms `seen` of
    neighbouring frequencies, between the times `first` and `last` of each frequency. From the largest amplitude at frequency `start` the nearest local
    maximum is followed both ways, which avoids jumps to another wave."""

    def peaks(k, before):
        t, a = w.blocks[k][0], np.abs(seen[k])
        each = np.arange(a.shape[1])
        top = np.zeros(a.shape, bool)
        top[1:-1] = (a[1:-1] >= a[:-2]) & (a[1:-1] > a[2:])
        top &= ((t >= first[k]) & (t <= last[k]))[:, None]
        score = np.where(top, a if before is None else -np.abs(t[:, None] - before), -np.inf)
        at = score.argmax(axis=0).clip(1, len(t) - 2)
        lo, mid, hi = a[at - 1, each], a[at, each], a[at + 1, each]
        den = lo - 2 * mid + hi
        shift = np.divide(0.5 * (lo - hi), den, out=np.zeros(len(each)), where=den < 0)
        got = t[at] + shift.clip(-1, 1) * (t[1] - t[0])
        return np.where(top.any(axis=0), got, 0.5 * (first[k] + last[k]) if before is None else before)

    out = {start: peaks(start, None)}
    for step in (1, -1):
        k = start + step
        while k in seen:
            out[k] = peaks(k, out[k - step])
            k += step
    return out


def best_cycles(weight, ratio, rounds=8):
    """Part of a cycle between the stations that minimises equation 6, in 0 to 1.

    The misfit repeats with every whole cycle, so one minimum gives all possible velocities. It is a
    weighted sum of distances, found by reweighted averages (Weiszfeld)."""
    z = m._unit((weight * ratio).sum(axis=0))
    for _ in range(rounds):
        z = m._unit((weight / np.maximum(np.abs(ratio - z), 1e-6) * ratio).sum(axis=0))
    return (-np.angle(z) / (2 * np.pi)) % 1


def misfit(weight, ratio, cycles):
    """Equation 6 for one curve (nt,) at trial numbers of cycles: 0 = same phase, 2 = opposite."""
    return weight @ np.abs(ratio[:, None] - np.exp(-2j * np.pi * cycles)[None])


def pair_curves(w, cc, x, reference, vmin, vmax):
    """Phase velocities (n, nf) of one pair from n stacked cross-coherences (n, nxi), the first
    being the real one and the others its resamples. `reference` is the CMPCC curve.
    Returns the velocities, NaN outside equation 10, and the misfit of the first on 64 phases."""
    f = w.freqs
    expected = f * x / reference                # cycles between the stations
    good = (expected > 1 / LONGEST) & (expected < 1 / SHORTEST)
    if not good.any():
        return np.full((len(cc), len(f)), np.nan), None
    # the pair may differ from the reference, so look a little further than equation 10
    ks = np.flatnonzero((expected > 0.7 / LONGEST) & (expected < 1.3 / SHORTEST))
    ks = np.arange(ks[0], ks[-1] + 1)
    seen = {k: w.forward(k, cc) for k in ks}
    # start where one wave dominates: the largest amplitude against the sum over time
    clear = {k: a.max() / max(a.sum(), 1e-30) for k in ks if good[k] for a in (np.abs(seen[k][:, 0]),)}
    start = max(clear, key=clear.get)
    delay = group_times(w, seen, start, x / (GROUP[1] * reference), x / (GROUP[0] * reference))
    trial = np.arange(64) / 64
    total, image = np.full((len(f), len(cc)), np.nan), np.full((64, len(f)), np.nan)
    for k in ks:
        weight, ratio = w.compare(k, seen[k], delay[k])
        total[k] = best_cycles(weight, ratio)
        image[:, k] = misfit(weight[:, 0], ratio[:, 0], trial)
    # the phase grows with frequency by the group time, so whole cycles follow from one frequency
    for order, back in ((ks[ks > start], -1), (ks[ks < start][::-1], 1)):
        for k in order:
            ahead = total[k + back] + 0.5 * (delay[k] + delay[k + back]) * (f[k] - f[k + back])
            total[k] += np.round(ahead - total[k])
    total += np.round(np.median(expected[good, None] - total[good], axis=0))
    with np.errstate(invalid="ignore", divide="ignore"):
        c = f[:, None] * x / total
        c[~((total > 1 / LONGEST) & (total < 1 / SHORTEST) & (c >= vmin) & (c <= vmax))] = np.nan
    return c.T, image


@dataclass
class Group:
    """What the pairs of one midpoint give."""
    lo: np.ndarray          # stations of each pair, m
    hi: np.ndarray
    curves: np.ndarray      # (pairs, 1 + resamples, frequencies) m/s
    image: np.ndarray       # (velocities, frequencies) sum over the pairs, 1 = the phases agree
    fold: np.ndarray        # (frequencies,) pairs in the sum


def draws(shots, resamples, seed=0):
    """How often each shot counts: all once, then redrawn with replacement. (1 + n, shots)"""
    rng = np.random.default_rng(seed)
    n = resamples if resamples > 1 else 0
    return np.array([np.ones(shots)] + [np.bincount(rng.integers(0, shots, shots), minlength=shots) for _ in range(n)], float)


def wavelets(freqs, wide, p):
    return Wavelets(freqs, wide.freqs, p.max_spacing / (GROUP[0] * p.vmin))


def midpoint_group(line, wide, w, ij, p, vels):
    """All pairs with one midpoint. `line` has the image frequencies, `wide` those of band(), and
    `w` comes from wavelets()."""
    rx, f = line.rx, line.freqs
    x = (rx[ij[0][0]] + rx[ij[1][0]]) / 2
    g, sp, n, _ = m.cmpcc_gathers(line, x, p.bin_width, p.max_spacing, p.min_offset, p.max_offset, p.whiten)
    if (n.sum(axis=1) > 0).sum() < p.min_shots or (n.sum(axis=0) > 0).sum() < 4:
        return None
    gap = np.median(np.diff(rx))
    reference = m.pick(m.cmpcc_image(g, sp, n, f, vels), f, vels, shortest=2 * gap)
    count = draws(len(line.sx), p.resamples)
    lo, hi, curves = [], [], []
    image, fold = np.zeros((len(vels), len(f))), np.zeros(len(f))
    for i, j in zip(*ij):
        a, b, d = rx[i], rx[j], rx[j] - rx[i]
        use = shots_used(line.sx, a, b, p) & line.live[:, i] & line.live[:, j]
        if use.sum() < p.min_shots:
            continue
        near, far = m._unit(wide.spec[use, i]), m._unit(wide.spec[use, j])
        cc = far * np.conj(near)                    # equation 4, positive time = away from the shot
        cc = np.where((line.sx[use] < a)[:, None], cc, np.conj(cc))
        c, mis = pair_curves(w, count[:, use] @ cc, d, reference, vels[0], vels[-1])
        if mis is None:
            continue
        c[count[:, use].sum(axis=1) == 0] = np.nan
        lo.append(a), hi.append(b), curves.append(c)
        on = np.isfinite(c[0])
        cycles = (f[on] * d / vels[:, None]) % 1 * 64
        k = cycles.astype(int) % 64
        part, col = cycles - np.floor(cycles), np.flatnonzero(on)
        image[:, on] += 1 - 0.5 * (mis[k, col] * (1 - part) + mis[(k + 1) % 64, col] * part)
        fold += on
    return Group(np.array(lo), np.array(hi), np.array(curves), image, fold) if lo else None


def tomography(lo, hi, c, edges, smooth, rounds=3):
    """Phase velocity in each cell from the velocities c (pairs, n) of one frequency, n separate
    problems (equations 11 to 13). Cells that no pair crosses are NaN.

    `smooth` (m) sets the weight of the roughness: detail narrower than it is removed. Pairs that
    disagree with the others count less in each further round, which the paper does not do: on field
    data single pairs follow another wave, and least squares would bend the line towards them."""
    width = np.diff(edges)
    path = (np.minimum(hi[:, None], edges[1:]) - np.maximum(lo[:, None], edges[:-1])).clip(0)
    count = len(width)
    rough = np.zeros((max(count - 2, 0), count))
    for i in range(count - 2):
        rough[i, i:i + 3] = 1, -2, 1
    rough = rough.T @ rough * (smooth / (2 * np.pi * width.mean())) ** 4
    out = np.full((count, c.shape[1]), np.nan)
    for r in range(c.shape[1]):
        ok = np.isfinite(c[:, r])
        if ok.sum() < 3:
            continue
        g, v, far = path[ok], c[ok, r], (hi - lo)[ok]
        time = far / v
        error = far / v ** 2 * ERROR * np.median(v)         # equation 13
        trust = np.ones(len(v))
        for _ in range(rounds):
            weight = trust / error ** 2
            a = g.T @ (weight[:, None] * g)
            size = np.trace(a) / count
            slow = np.linalg.solve(a + size * (rough + 1e-9 * np.eye(count)), g.T @ (weight * time))
            miss = np.abs(time - g @ slow) / error
            trust = 1 / (1 + (miss / (3 * max(np.median(miss), 1.0))) ** 2) ** 2
        seen = g.sum(axis=0) > 0
        with np.errstate(divide="ignore"):
            out[seen, r] = np.where(slow[seen] > 0, 1 / slow[seen], np.nan)
    return out


def groups(rx, p):
    """Pairs collected by midpoint: a list of (i, j) index arrays."""
    i, j = pairs(rx, p)
    if not len(i):
        return []
    _, which = np.unique(np.round(rx[i] + rx[j], 3), return_inverse=True)
    order = np.argsort(which, kind="stable")
    cut = np.flatnonzero(np.diff(which[order])) + 1
    return list(zip(np.split(i[order], cut), np.split(j[order], cut)))


def crossing(line, x, p):
    """Receiver pairs across each of the places x that have enough shots, without any calculation."""
    i, j = pairs(line.rx, p)
    lo, hi = line.rx[i], line.rx[j]
    n = (shots_used(line.sx[:, None], lo, hi, p) & line.live[:, i] & line.live[:, j]).sum(axis=0)
    ok = n >= p.min_shots
    return ((lo[ok] <= x[:, None]) & (hi[ok] >= x[:, None])).sum(axis=1)


def cells(rx, spacing):
    """Edges of the tomography cells: one receiver spacing each."""
    return np.linspace(rx[0], rx[-1], max(int(round((rx[-1] - rx[0]) / spacing)), 1) + 1)


def maps_input(rx, got, p, spacing):
    """Arguments of tomography() for each frequency."""
    lo, hi, curves = (np.concatenate([getattr(g, k) for g in got]) for k in ("lo", "hi", "curves"))
    return [(lo, hi, curves[:, :, k], cells(rx, spacing), p.tomo_smooth) for k in range(curves.shape[2])]


def assemble(line, got, maps, xs, p, vels, spacing):
    """One Position at each of xs that has enough picks. `maps` holds what tomography() gave for
    each frequency: (cells, 1 + resamples) velocities."""
    f, edges, maps = line.freqs, cells(line.rx, spacing), np.array(maps)
    lo, hi = (np.concatenate([getattr(g, k) for g in got]) for k in ("lo", "hi"))
    centres = (edges[1:] + edges[:-1]) / 2
    mids = np.array([(g.lo[0] + g.hi[0]) / 2 for g in got])
    out = []
    for x in xs:
        at = np.array([[np.interp(x, centres, s) for s in cell.T] for cell in 1 / maps])      # slowness (nf, n)
        c = 1 / at
        c[(c < vels[0]) | (c > vels[-1])] = np.nan
        if np.isfinite(c[:, 0]).sum() < 4:
            continue
        cross = (lo <= x) & (hi >= x)
        use = shots_used(line.sx[:, None], lo[cross], hi[cross], p).any(axis=1)
        near = np.abs(mids - x) <= max(p.step, spacing) / 2 + 1e-6
        if not near.any():
            near = np.abs(mids - x) <= np.abs(mids - x).min() + 1e-6
        fold = sum(g.fold for g, on in zip(got, near) if on)
        image = sum(g.image for g, on in zip(got, near) if on) / np.maximum(fold, 1)
        with np.errstate(invalid="ignore"):
            sd = np.zeros(len(f)) if c.shape[1] < 3 else np.array([np.nanstd(r[1:], ddof=1) if np.isfinite(r[1:]).sum() > 2 else 0.0 for r in c])
        out.append(Position(float(x), Curve(m._norm(image), c[:, 0], c[:, 0].copy(), sd, int(cross.sum()), int(use.sum()))))
    return out
