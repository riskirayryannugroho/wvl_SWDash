"""Drawing of a shot gather, used by the preprocessing and dispersion pages."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt

from ..core.preprocess import cone
from . import style


def positions(s):
    """Receiver positions, or channel numbers while the geometry is missing."""
    ok = np.isfinite(s.rx).all() and len(np.unique(s.rx)) == len(s.rx)
    return (s.rx, True) if ok else (np.arange(1.0, len(s.data) + 1), False)


def wiggles(plot, x, t, d, width, colour, line=1):
    """Traces d (n, nt), scaled to a peak of 1, drawn downwards at x as one item."""
    xs = x[:, None] + d * width
    join = np.ones(xs.shape, np.int32)
    join[:, -1] = 0
    plot.addItem(pg.PlotCurveItem(xs.ravel(), np.tile(t, len(xs)), connect=join.ravel(), pen=pg.mkPen(colour, width=line)))


def scaled(d, whole=False):
    """Peak of 1 for every trace, or for the whole record."""
    top = np.abs(d).max(axis=1, keepdims=True)
    if whole:
        top = np.full_like(top, top.max(initial=0))
    return np.divide(d, top, out=np.zeros_like(d), where=top > 0)


def draw(plot, s, d, p, tmax, gain=1.5, density=False, used=None, whole=False, over=None, at=None):
    """One record. d: its traces to show. p: ImageSettings, for the mute lines, or None to leave them out.
    used: channels to stress, the others are drawn faint. over: traces of a second record, drawn on top in blue.
    at: position of the 1D profile made from this record: a blue dashed line, and the nearest live trace in blue."""
    plot.clear()
    x, placed = positions(s)
    plot.setLabel("bottom", "Position along the line (m)" if placed else "Channel (no positions yet)")
    keep = s.times <= tmax
    d, t = d[:, keep], s.times[keep]
    if len(t) < 2:
        return
    d = scaled(d * ~s.dead[:, None] if whole else d, whole)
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
    if at is not None and placed:
        plot.addItem(pg.InfiniteLine(at, angle=90, pen=pg.mkPen(style.BLUE, width=1.5, style=Qt.DashLine)))
        away = np.where(s.dead, np.inf, np.abs(x - at))
        k = int(away.argmin())
        if away[k] <= 1.01 * gap and not density:
            wiggles(plot, x[k:k + 1], t, d[k:k + 1], gap, style.BLUE, 2.5)
    if over is not None:
        wiggles(plot, x, t, np.clip(scaled(over[:, keep], whole) * gain * 0.5, -1, 1), gap, style.BLUE)
    lo, hi = x.min(), x.max()
    if placed and np.isfinite(s.sx):
        lo, hi = min(lo, s.sx), max(hi, s.sx)
        plot.addItem(pg.ScatterPlotItem([s.sx], [0], size=14, symbol="star", pen=None, brush=style.ORANGE))
        if p is not None and s.top is not None:
            for line in (s.top, s.bottom):
                plot.addItem(pg.PlotCurveItem(*line.T, pen=pg.mkPen(style.AQUA, width=2)))
        elif p is not None and p.mute:
            g = np.linspace(lo, hi, 300)
            for y in cone(s, p, g):
                plot.addItem(pg.PlotCurveItem(g, y, pen=pg.mkPen(style.AQUA, width=2)))
    plot.setYRange(t[0], t[-1], padding=0.01)
    plot.setXRange(lo - gap, hi + gap, padding=0.01)
