"""Trace processing between the geometry and the dispersion images. The records themselves are never changed.

Order: mean and polarity (Shot.signal), average in a window, frequency filter, wavelet filter, F-K filter,
AGC, mute. All filters are symmetric in time, because both methods live on the phase.
"""
import numpy as np
import pywt
from scipy.fft import irfft, next_fast_len, rfft
from scipy.ndimage import uniform_filter1d

LEAST = 6       # channels needed on one side of the source for the F-K filter


def run(shot, prep, image):
    """Traces of one record as the images use them. prep: Preprocess, image: ImageSettings (for the mute)."""
    d = shot.signal()
    if shot.filtered:
        if prep.average:
            d = d - uniform_filter1d(d, _samples(prep.average_window, shot), axis=1, mode="nearest")
        if prep.kind != "off":
            d = frequency_filter(d, shot.dt, prep)
        if prep.wavelet:
            d = denoise(d, prep.family, prep.order, prep.level, prep.strength)
        if prep.fk and not fk_problem(shot):
            d = fk_filter(d, shot, prep.fk_slow, prep.fk_fast)
        if prep.agc:
            d = agc(d, _samples(prep.agc_window, shot))
    w = mute(shot, image)
    return d if w is None else d * w


def _samples(seconds, shot):
    return min(max(int(round(seconds / shot.dt)) | 1, 3), shot.data.shape[1])


# ---- filters -------------------------------------------------------------------------------

def response(f, prep):
    """Gain of the frequency filter: 1 in the pass band, falling to 0 over `slope` octaves outside it."""
    g = np.log2(np.maximum(np.abs(f), 1e-6))

    def rise(corner, width):            # 0 to 1 over `width` octaves, ending at the corner
        return 0.5 - 0.5 * np.cos(np.pi * np.clip((g - np.log2(corner) + width) / width, 0, 1))
    lo, hi, s = prep.f_low, prep.f_high, max(prep.slope, 1e-3)
    fall = 1 - rise(hi * 2 ** s, s)     # 1 up to hi, 0 from hi x 2^s
    if prep.kind == "low":
        return fall
    if prep.kind == "high":
        return rise(lo, s)
    if prep.kind == "band":
        return rise(lo, s) * fall
    if prep.kind == "reject":           # 0 between the corners, full outside them
        return np.maximum(1 - rise(lo, s), rise(hi * 2 ** s, s))
    return np.ones_like(g)


def frequency_filter(d, dt, prep):
    nt = d.shape[1]
    n = next_fast_len(2 * nt, real=True)
    return irfft(rfft(d, n, axis=1) * response(np.fft.rfftfreq(n, dt), prep), n, axis=1)[:, :nt]


def denoise(d, family, order, level, strength):
    """Soft threshold on the finest `level` steps of a stationary wavelet transform.
    The noise of each trace is measured on its finest step; 1 is the usual universal threshold."""
    wave = pywt.Wavelet(f"{family}{order}")
    nt, block = d.shape[1], 2 ** level
    pad = min(wave.dec_len * block, nt - 1)
    total = -(-(nt + 2 * pad) // block) * block
    e = np.pad(d, ((0, 0), (pad, total - nt - pad)), mode="symmetric")
    parts = pywt.swt(e, wave, level, axis=1)            # coarsest first
    sigma = np.median(np.abs(parts[-1][1]), axis=1, keepdims=True) / 0.6745
    limit = strength * sigma * np.sqrt(2 * np.log(nt))
    parts = [(a, np.sign(b) * np.maximum(np.abs(b) - limit, 0)) for a, b in parts]
    return pywt.iswt(parts, wave, axis=1)[:, pad:pad + nt]


def fk_problem(shot):
    """Why the F-K filter cannot be used on this record, or an empty text."""
    if not shot.located:
        return "has no complete geometry"
    x = np.sort(shot.rx)
    gap = np.median(np.diff(x)) if len(x) > 1 else 0
    if gap <= 0:
        return "has receivers at the same position"
    if np.abs((x - x[0]) / gap - np.round((x - x[0]) / gap)).max() > 0.1:
        return "has uneven receiver spacing"
    if max((x > shot.sx).sum(), (x < shot.sx).sum()) < LEAST:
        return f"has fewer than {LEAST} channels on each side of the source"
    return ""


def fk_filter(d, shot, slow, fast):
    """Keep waves that travel away from the source between two velocities. Each side of the source is
    filtered on its own; a side with too few channels stays as it is. Dead channels count as silence.
    The edges fade over the smallest wavenumber the spread can resolve, so low frequencies survive."""
    out, nt = d.copy(), d.shape[1]
    gap = float(np.median(np.diff(np.sort(shot.rx))))
    size = np.sqrt((d ** 2).mean(axis=1))
    size[size == 0] = 1.0
    n = next_fast_len(2 * nt, real=True)
    f = np.fft.rfftfreq(n, shot.dt)
    for side in (1, -1):
        at = np.flatnonzero((shot.rx - shot.sx) * side > 0)
        if len(at) < LEAST:
            continue
        off = np.abs(shot.rx[at] - shot.sx)
        slot = np.round((off - off.min()) / gap).astype(int)
        nx = next_fast_len(2 * (slot.max() + 1))
        g = np.zeros((nx, nt))
        # equal strength, so that the loud near traces do not leak into the far ones
        g[slot] = np.where(shot.dead[at], 0.0, 1.0)[:, None] * d[at] / size[at, None]
        spec = np.fft.ifft(rfft(g, n, axis=1), axis=0)              # ifft: outgoing waves get k > 0
        k = np.fft.fftfreq(nx, gap)[:, None]
        fade = 1 / (gap * (slot.max() + 1))
        keep = np.clip((k - f / fast) / fade + 1, 0, 1) * np.clip((f / slow - k) / fade + 1, 0, 1)
        g = irfft(np.fft.fft(spec * keep, axis=0), n, axis=1)[:, :nt]
        live = ~shot.dead[at]
        out[at[live]] = (g[slot] * size[at, None])[live]
    return out


def agc(d, n):
    """Divide by the mean absolute amplitude in a window of n samples."""
    level = uniform_filter1d(np.abs(d), n, axis=1, mode="nearest")
    floor = 1e-3 * np.abs(d).max(axis=1, keepdims=True)
    return np.divide(d, np.maximum(level, floor), out=np.zeros_like(d), where=floor > 0)


# ---- mute ----------------------------------------------------------------------------------

def cone(shot, image, x=None):
    """First and last time kept by the velocity mute at positions x (default: the receivers)."""
    off = np.abs((shot.rx if x is None else x) - shot.sx)
    return off / image.mute_fast - image.mute_pad, off / image.mute_slow + image.mute_pad


def mute(shot, image):
    """Weights 0 to 1 with faded edges, or None when nothing is muted. Lines drawn by hand replace the velocities."""
    if not shot.located or (shot.top is None and not image.mute):
        return None
    if shot.top is None:
        t0, t1 = cone(shot, image)
    else:
        t0, t1 = (np.interp(shot.rx, *line.T) for line in (shot.top, shot.bottom))
        # a line at the end of the record means that nothing is cut there
        t0[t0 <= shot.times[0]], t1[t1 >= shot.times[-1]] = -np.inf, np.inf
    edge = max(image.mute_pad / 2, shot.dt)
    t = shot.times[None]
    return np.clip((t - t0[:, None]) / edge, 0, 1) * np.clip((t1[:, None] - t) / edge, 0, 1)


def draw_by_hand(shot, image, points=5):
    """Start the hand-drawn mute of one record from the velocity mute."""
    first, last, lo, hi = shot.times[0], shot.times[-1], shot.rx.min(), shot.rx.max()
    even = np.linspace(lo, hi, points)
    # corners where the lines leave the record, so that clipping keeps their shape
    reach = max(first + image.mute_pad, 0) * image.mute_fast, max(last - image.mute_pad, 0) * image.mute_slow
    for name, far, k in (("top", reach[0], 0), ("bottom", reach[1], 1)):
        own = np.array([shot.sx, shot.sx - far, shot.sx + far])
        x = np.unique(np.concatenate([even, own[(own > lo) & (own < hi)]]))
        setattr(shot, name, np.column_stack([x, np.clip(cone(shot, image, x)[k], first, last)]))


# ---- information ---------------------------------------------------------------------------

def spectrum(d, dt):
    """Mean amplitude spectrum of traces (n, nt)."""
    n = next_fast_len(max(d.shape[1], 512), real=True)
    return np.fft.rfftfreq(n, dt), np.abs(rfft(d, n, axis=1)).mean(axis=0)


def notes(project):
    """What the user should know about the present settings, in plain words."""
    p, q, out = project.prep, project.image, []
    if p.kind != "off" and not p.problems():
        f = np.arange(q.fmin, q.fmax + q.df / 2, q.df)
        lost = f[response(f, p) < 0.5]
        if len(lost):
            out.append(f"The frequency filter removes {len(lost)} of the {len(f)} image frequencies ({lost[0]:g} to {lost[-1]:g} Hz). "
                       "Do not trust picks there.")
    if p.fk:
        if p.fk_slow > q.vmin or p.fk_fast < q.vmax:
            out.append(f"The F-K filter keeps {p.fk_slow:g} to {p.fk_fast:g} m/s, less than the image shows "
                       f"({q.vmin:g} to {q.vmax:g} m/s). A ridge along its edge can come from the filter.")
        bad = [(s.name, fk_problem(s)) for s in project.shots if s.use and s.filtered and fk_problem(s)]
        if bad:
            out.append(f"The F-K filter skips {len(bad)} records. {bad[0][0]} {bad[0][1]}.")
    return out
