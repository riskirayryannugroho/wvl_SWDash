"""Synthetic line with a known sideways change. Fundamental Rayleigh mode plus noise.

Each trace's phase is the integral of the local wavenumber along the path, so the ground may
change sideways. Reflections, body waves, higher modes and near-field effects are not modelled.
"""
import numpy as np
from disba import PhaseDispersion

LEFT = np.array([[4., 180.], [8., 280.], [0., 450.]])     # thickness m, Vs m/s
RIGHT = np.array([[7., 140.], [8., 240.], [0., 450.]])


def curve(model, freqs, poisson=0.35):
    vs = model[:, 1] / 1e3
    vp = vs * np.sqrt((2 - 2 * poisson) / (1 - 2 * poisson))
    rho = np.full(len(vs), 1.9)
    t = np.sort(1 / freqs)
    cp = PhaseDispersion(model[:, 0] / 1e3, vp, vs, rho)(t, mode=0)
    return np.interp(1 / freqs, cp.period, cp.velocity * 1e3)


def make(step=48., ramp=4., nr=96, dx=1., shots=None, dt=0.001, nt=1000, noise=0.3, seed=1):
    rng = np.random.default_rng(seed)
    rx = np.arange(nr) * dx
    sx = np.arange(-2.5, nr * dx + 3, 4.) if shots is None else np.asarray(shots, float)
    f = np.fft.rfftfreq(nt, dt)
    band = (f >= 4) & (f <= 90)
    fb = f[band]
    kl, kr = (2 * np.pi * fb / curve(m, fb) for m in (LEFT, RIGHT))
    grid = np.arange(-10, nr * dx + 10, 0.25)
    w = np.clip((grid - step) / ramp + .5, 0, 1)
    k = kl[None] * (1 - w[:, None]) + kr[None] * w[:, None]
    K = np.vstack([np.zeros(len(fb)), np.cumsum((k[1:] + k[:-1]) / 2 * 0.25, axis=0)])
    at = lambda x: np.array([np.interp(x, grid, K[:, q]) for q in range(len(fb))])
    data = np.zeros((len(sx), nr, nt))
    for s, x0 in enumerate(sx):
        r = np.abs(rx - x0)
        phase = np.abs(at(rx) - at(np.array([x0])))
        f0, gain = rng.uniform(18, 35), rng.uniform(.5, 2)          # a different source each time
        src = gain * (fb / f0) ** 2 * np.exp(1 - (fb / f0) ** 2) * np.exp(-2j * np.pi * fb * 0.03)
        spec = np.zeros((nr, len(f)), complex)
        spec[:, band] = (src[:, None] * np.exp(-1j * phase) / np.sqrt(np.maximum(r, 1))).T
        tr = np.fft.irfft(spec, nt, axis=1)
        far = np.sqrt((tr ** 2).mean(axis=1)).min()
        data[s] = tr + noise * far * rng.standard_normal(tr.shape)
    return data, dt, rx, sx
