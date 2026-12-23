"""One survey line as spectra on a common frequency axis, ready for both methods."""
from dataclasses import dataclass

import numpy as np


@dataclass
class Line:
    freqs: np.ndarray      # (nf,) Hz
    rx: np.ndarray         # (nr,) all receiver stations of the line, m, increasing
    sx: np.ndarray         # (ns,) shot positions, m
    spec: np.ndarray       # (ns, nr, nf) complex spectra, delay = exp(-iwt)
    live: np.ndarray       # (ns, nr) bool; False where the shot has no usable trace


def build(project):
    """Spectra of all active shots. Roll-along works because each shot fills only its own stations."""
    p, shots = project.image, project.active()
    freqs = np.arange(p.fmin, p.fmax + p.df / 2, p.df)
    rx = project.stations()
    spec = np.zeros((len(shots), len(rx), len(freqs)), complex)
    live = np.zeros((len(shots), len(rx)), bool)
    for k, s in enumerate(shots):
        if freqs[-1] >= 0.5 / s.dt:
            raise ValueError(f"{s.name} is sampled too coarsely for {freqs[-1]:g} Hz")
        at = np.searchsorted(rx, np.round(s.rx, 3))
        if len(np.unique(at)) < len(at):
            raise ValueError(f"{s.name}: two receivers share one position")
        d = s.signal()
        ok = ~s.dead & (np.abs(d).max(axis=1) > 0)
        if p.mute:
            d = d * mute_window(s, p)
        wave = np.exp(-2j * np.pi * s.times[:, None] * freqs[None])
        spec[k, at] = d @ wave * s.dt
        live[k, at] = ok
    return Line(freqs, rx, np.array([s.sx for s in shots]), spec, live)


def mute_window(shot, p):
    """1 inside the surface-wave cone between two velocities, 0 outside, with tapered edges."""
    off = np.abs(shot.rx - shot.sx)[:, None]
    t = shot.times[None]
    edge = max(p.mute_pad / 2, shot.dt)
    t0, t1 = off / p.mute_fast - p.mute_pad, off / p.mute_slow + p.mute_pad
    return np.clip((t - t0) / edge, 0, 1) * np.clip((t1 - t) / edge, 0, 1)


def suspect_traces(data, limit=2.0, reach=3):
    """Channels of one record (channels, samples) that look unlike their neighbours: bool.

    Each trace is correlated with its nearest neighbours, allowing for travel time. Dead,
    spiking or disconnected channels match none of them; `limit` is the ratio of the
    neighbours' mutual agreement to the trace's own that marks it.
    """
    d = np.asarray(data, float)
    d = d - d.mean(axis=1, keepdims=True)
    nr, nt = d.shape
    amp = np.sqrt((d ** 2).sum(axis=1, keepdims=True))
    if nr < 2 * reach + 2:
        return amp[:, 0] == 0
    spec = np.fft.rfft(np.divide(d, amp, out=np.zeros_like(d), where=amp > 0), 2 * nt, axis=1)
    best = np.zeros((nr, 2 * reach + 1))
    for k in range(1, reach + 1):
        cc = np.abs(np.fft.irfft(spec[k:] * np.conj(spec[:-k]), 2 * nt, axis=1)).max(axis=1)
        best[k:, reach - k] = cc
        best[:-k, reach + k] = cc
    own = np.sort(best, axis=1)[:, -2]                 # second-best match
    around = np.stack([np.roll(own, k) for k in (-3, -2, 2, 3)]).max(axis=0)
    return (amp[:, 0] == 0) | (own * limit < around)
