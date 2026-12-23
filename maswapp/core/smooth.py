"""Smoothing for the dispersion image and the picked curve."""
import numpy as np
from scipy.ndimage import gaussian_filter


def smooth_image(img, freqs, vels):
    """Gaussian blur of 1 Hz by 1% of the velocity range, scaled back to a peak of 1 per frequency."""
    size = 0.01 * (vels[-1] - vels[0]) / (vels[1] - vels[0]), 1.0 / (freqs[1] - freqs[0])
    out = gaussian_filter(np.asarray(img, float), size, mode="nearest")
    top = out.max(axis=0, keepdims=True)
    return np.divide(out, top, out=np.zeros_like(out), where=top > 0)


def smooth_curve(freqs, c, error, octaves):
    """Smooth a picked curve along log frequency; NaN picks stay NaN.

    Penalised least squares (Whittaker) on slowness: picks with a small error keep their place,
    uncertain ones follow their neighbours. Features narrower than `octaves` are removed."""
    out, ok = np.array(c, float), np.isfinite(c)
    if octaves <= 0 or ok.sum() < 5:
        return out
    x = np.log2(freqs[ok])
    w = 1 / np.maximum(error[ok], 0.005 * c[ok]) ** 2
    w = np.clip(w / np.median(w), 1e-3, 10)
    h = np.diff(x)
    n = ok.sum()
    d = np.zeros((n - 2, n))
    for i in range(n - 2):          # second derivative on uneven steps
        a, b = h[i], h[i + 1]
        d[i, i:i + 3] = 2 / (a * (a + b)), -2 / (a * b), 2 / (b * (a + b))
        d[i] *= np.sqrt((a + b) / 2)
    dens = np.gradient(x)           # so that the result does not depend on how dense the picks are
    lam = (octaves / (2 * np.pi)) ** 4
    out[ok] = 1 / np.linalg.solve(np.diag(w * dens) + lam * d.T @ d, w * dens / c[ok])
    return out
