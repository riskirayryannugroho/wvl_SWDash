"""One survey line as spectra on a common frequency axis, ready for every method."""
from dataclasses import dataclass

import numpy as np

from . import preprocess


@dataclass
class Line:
    freqs: np.ndarray      # (nf,) Hz
    rx: np.ndarray         # (nr,) all receiver stations of the line, m, increasing
    sx: np.ndarray         # (ns,) shot positions, m
    spec: np.ndarray       # (ns, nr, nf) complex spectra, delay = exp(-iwt)
    live: np.ndarray       # (ns, nr) bool; False where the shot has no usable trace


def spectra(shot, prep, image, freqs):
    """Spectra (channels, nf) of one preprocessed record, and which channels are usable."""
    if freqs[-1] >= 0.5 / shot.dt:
        raise ValueError(f"{shot.name} is sampled too coarsely for {freqs[-1]:g} Hz")
    d = preprocess.run(shot, prep, image)
    wave = np.exp(-2j * np.pi * shot.times[:, None] * freqs[None])
    return d @ wave * shot.dt, ~shot.dead & (np.abs(d).max(axis=1) > 0)


def build(project):
    """Spectra of all active shots. Roll-along works because each shot fills only its own stations."""
    p, shots = project.image, project.active()
    freqs = np.arange(p.fmin, p.fmax + p.df / 2, p.df)
    rx = project.stations()
    spec = np.zeros((len(shots), len(rx), len(freqs)), complex)
    live = np.zeros((len(shots), len(rx)), bool)
    for k, s in enumerate(shots):
        at = np.searchsorted(rx, np.round(s.rx, 3))
        if len(np.unique(at)) < len(at):
            raise ValueError(f"{s.name}: two receivers share one position")
        spec[k, at], live[k, at] = spectra(s, project.prep, p, freqs)
    return Line(freqs, rx, np.array([s.sx for s in shots]), spec, live)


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
