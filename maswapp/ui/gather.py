"""Drawing of a shot gather, used by the shot gather and dispersion pages."""
import numpy as np
import pyqtgraph as pg
from scipy.signal import butter, sosfiltfilt

from ..core.line import mute_window
from . import style


def positions(s):
    """Receiver positions, or channel numbers while the geometry is missing."""
    ok = np.isfinite(s.rx).all() and len(np.unique(s.rx)) == len(s.rx)
    return (s.rx, True) if ok else (np.arange(1.0, len(s.data) + 1), False)


def wiggles(plot, x, t, d, width, colour):
    """Traces d (n, nt), scaled to a peak of 1, drawn downwards at x as one item."""
    xs = x[:, None] + d * width
    join = np.ones(xs.shape, np.int32)
    join[:, -1] = 0
    plot.addItem(pg.PlotCurveItem(xs.ravel(), np.tile(t, len(xs)), connect=join.ravel(), pen=pg.mkPen(colour, width=1)))


def scaled(d):
    top = np.abs(d).max(axis=1, keepdims=True)
    return np.divide(d, top, out=np.zeros_like(d), where=top > 0)


def draw(plot, s, p, tmax, gain=1.5, band=None, density=False, used=None):
    """One record. p: ImageSettings, for the mute. used: channels to stress, the others are drawn faint."""
    plot.clear()
    x, placed = positions(s)
    plot.setLabel("bottom", "Position along the line (m)" if placed else "Channel (no positions yet)")
    d = s.signal()
    if band and band[0] < band[1] < 0.49 / s.dt and d.shape[1] > 30:
        d = sosfiltfilt(butter(3, band, "band", fs=1 / s.dt, output="sos"), d, axis=1)
    if p.mute and s.located:
        d = d * mute_window(s, p)
    keep = s.times <= tmax
    d, t = d[:, keep], s.times[keep]
    if len(t) < 2:
        return
    d = scaled(d)
    gap = float(np.median(np.diff(np.sort(x)))) if len(x) > 1 else 1.0
    if density:
        grid = np.arange(x.min(), x.max() + gap / 2, gap)
        near = np.abs(grid[:, None] - x[None]).argmin(axis=1)
        im = pg.ImageItem(np.clip(d[near] * ~s.dead[near, None] * gain, -1, 1).T.astype(np.float32), levels=(-1, 1))
        im.setColorMap(pg.ColorMap([0, .5, 1], ["#dc3c3d", "#ffffff", "#257de0"]))
        im.setRect(grid[0] - gap / 2, t[0], gap * len(grid), t[-1] - t[0])
        plot.addItem(im)
    else:
        d = np.clip(d * gain * 0.5, -1, 1)
        stress = np.ones(len(x), bool) if used is None else used
        for mask, c in ((~s.dead & ~stress, "#cfcfcf"), (s.dead, "#e4a3a3"), (~s.dead & stress & ~s.flip, style.INK),
                        (~s.dead & stress & s.flip, style.ORANGE)):
            if mask.any():
                wiggles(plot, x[mask], t, d[mask], gap, c)
    lo, hi = x.min(), x.max()
    if placed and np.isfinite(s.sx):
        lo, hi = min(lo, s.sx), max(hi, s.sx)
        plot.addItem(pg.ScatterPlotItem([s.sx], [0], size=14, symbol="star", pen=None, brush=style.ORANGE))
        if p.mute:
            g = np.linspace(lo, hi, 300)
            off = np.abs(g - s.sx)
            for y in (off / p.mute_fast - p.mute_pad, off / p.mute_slow + p.mute_pad):
                plot.addItem(pg.PlotCurveItem(g, y, pen=pg.mkPen(style.AQUA, width=2)))
    plot.setYRange(t[0], t[-1], padding=0.01)
    plot.setXRange(lo - gap, hi + gap, padding=0.01)
