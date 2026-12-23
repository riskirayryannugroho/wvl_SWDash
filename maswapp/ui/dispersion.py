"""Page 3: Common Zone and CMPCC images side by side, with picking."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core import inversion, methods, section
from ..core.smooth import smooth_image
from ..core.project import METHODS, TITLES
from . import style
from .common import Form, MapChoice, button, notice, side_panel, soft

IMAGE_ROWS = [
    ("fmin", "Lowest frequency", "Hz", 0.5, 2000, 1, 1, ""),
    ("fmax", "Highest frequency", "Hz", 1, 5000, 5, 1, ""),
    ("df", "Frequency step", "Hz", 0.05, 50, 0.5, 2, ""),
    ("vmin", "Lowest velocity", "m/s", 5, 5000, 10, 0, ""),
    ("vmax", "Highest velocity", "m/s", 20, 10000, 50, 0, ""),
    ("dv", "Velocity step", "m/s", 0.5, 100, 1, 1, ""),
    ("min_offset", "Smallest offset", "m", 0, 5000, 1, 1, "From the source to the nearest receiver of a zone or pair"),
    ("max_offset", "Largest offset", "m", 0, 5000, 5, 1, "From the source to the nearest receiver of a zone or pair"),
    ("step", "Distance between profiles", "m", 0.1, 1000, 1, 2, "Both methods are calculated at the same positions"),
    ("min_shots", "Least number of shots", "", 1, 1000, 1, 0, "Positions with fewer shots are left out"),
    ("resamples", "Redraws for uncertainty", "", 0, 1000, 10, 0,
     "How often the shots are redrawn at random to measure the spread of the picks")]
ZONE_ROWS = [
    ("zone_length", "Zone length", "m", 0.5, 5000, 1, 2, "Longer zones reach deeper but blur sideways change. "
     "It also sets the longest wavelength used by both methods."),
    ("min_receivers", "Least receivers", "", 3, 1000, 1, 0, "Live receivers a shot needs inside the zone")]
CMP_ROWS = [
    ("bin_width", "Midpoint bin width", "m", 0.05, 1000, 0.5, 2, "Pairs whose midpoint is inside the bin are used"),
    ("max_spacing", "Largest pair spacing", "m", 0.5, 5000, 1, 2, "Shorter spacings give finer sideways detail")]


SMOOTHING = (("Off", 0.0), ("Light", 0.5), ("Strong", 1.0))        # octaves of frequency


def shown(project, c):
    """The image on screen, which snapping and tracking follow too."""
    return smooth_image(c.image, project.freqs, project.vels) if project.smooth_image else c.image


class PickBox(pg.ViewBox):
    """While editing, the left button picks instead of moving the view."""
    stroke = Signal(object, object, bool)       # from, to (data coordinates), finished
    editing = True

    def mouseDragEvent(self, ev, axis=None):
        if self.editing and ev.button() == Qt.LeftButton:
            ev.accept()
            self.stroke.emit(self.mapToView(ev.lastPos()), self.mapToView(ev.pos()), ev.isFinish())
        else:
            super().mouseDragEvent(ev, axis)

    def mouseClickEvent(self, ev):
        if self.editing and ev.button() == Qt.LeftButton:
            ev.accept()
            p = self.mapToView(ev.pos())
            self.stroke.emit(p, p, True)


class ImagePlot:
    def __init__(self, method, on_stroke):
        self.method, self.box = method, PickBox()
        self.w = style.plot(TITLES[method], "Frequency (Hz)", "Phase velocity (m/s)", self.box)
        self.box.stroke.connect(lambda a, b, end: on_stroke(method, a, b, end))
        self.img = pg.ImageItem()
        self.img.setColorMap(style.IMAGE)
        self.limits = [pg.PlotCurveItem(pen=pg.mkPen(style.SOFT, width=1.5, style=Qt.DashLine)) for _ in range(2)]
        self.err = pg.ErrorBarItem(x=np.zeros(1), y=np.zeros(1), height=np.zeros(1), beam=0, pen=pg.mkPen("#191919", width=1))
        self.other = pg.PlotCurveItem(pen=pg.mkPen(style.AQUA, width=2), connect="finite")
        self.fwd = pg.PlotCurveItem(pen=pg.mkPen("#6a4ce2", width=2), connect="finite")
        self.rev = pg.PlotCurveItem(pen=pg.mkPen("#6a4ce2", width=2, style=Qt.DashLine), connect="finite")
        self.smooth = pg.PlotCurveItem(pen=pg.mkPen(style.ORANGE, width=3), shadowPen=pg.mkPen("w", width=6), connect="finite")
        self.used = pg.ScatterPlotItem(size=8, pen=pg.mkPen("w", width=1), brush=style.ORANGE)
        self.unused = pg.ScatterPlotItem(size=7, pen=pg.mkPen(style.ORANGE, width=1.5), brush="w")
        for i in (self.img, *self.limits, self.err, self.other, self.fwd, self.rev, self.unused, self.used, self.smooth):
            self.w.addItem(i)

    def show(self, project, pos, show_other, show_sides, rescale):
        f, v, c = project.freqs, project.vels, pos.curves.get(self.method)
        items = (self.img, *self.limits, self.err, self.other, self.fwd, self.rev, self.unused, self.used, self.smooth)
        for i in items:
            i.setVisible(c is not None)
        if c is None:
            self.w.setTitle(f"{TITLES[self.method]}: too few shots here", color=style.INK, size="10pt")
            return
        df, dv = f[1] - f[0], v[1] - v[0]
        self.img.setImage(shown(project, c).astype(np.float32), levels=(0, 1))
        self.img.setRect(f[0] - df / 2, v[0] - dv / 2, df * len(f), dv * len(v))
        for item, lam in zip(self.limits, (2 * project.spacing, project.made_with["zone_length"])):
            y = f * lam
            item.setData(f, np.where((y >= v[0]) & (y <= v[-1]), y, np.nan), connect="finite")
        v_in, ok, error, _ = inversion.inputs(project, pos, self.method)
        smoothed = project.invert.curve_smoothing > 0
        self.smooth.setVisible(smoothed)
        self.smooth.setData(f, v_in, connect="finite")
        # with smoothing the raw picks step back, but stay visible
        self.used.setSize(6 if smoothed else 8)
        have = np.isfinite(c.pick)
        self.used.setData(f[ok], c.pick[ok])
        self.unused.setData(f[have & ~ok], c.pick[have & ~ok])
        self.err.setData(x=f[ok], y=c.pick[ok], height=2 * error[ok])
        o = pos.curves.get("cmpcc" if self.method == "zone" else "zone")
        self.other.setVisible(show_other and o is not None)
        if o is not None:
            self.other.setData(f, o.pick, connect="finite")
        for item, y in ((self.fwd, c.forward), (self.rev, c.reverse)):
            item.setVisible(show_sides and y is not None)
            if y is not None:
                item.setData(f, y, connect="finite")
        count = f"{c.count} shots" if self.method == "zone" else f"{c.count} pairs from {c.shots} shots"
        self.w.setTitle(f"{TITLES[self.method]} at {pos.x:g} m: {count}{', edited by hand' if c.edited else ''}",
                        color=style.INK, size="10pt")
        if rescale:
            self.w.setRange(xRange=(f[0], f[-1]), yRange=(v[0], v[-1]), padding=0.01)


class DispersionPage(QWidget):
    def __init__(self, state, make_images):
        super().__init__()
        self.state = state
        get = lambda: state.project.image
        self.forms = [Form(get, r) for r in (ZONE_ROWS, CMP_ROWS, IMAGE_ROWS)]
        boxes = []
        for title, f in zip(("Common Zone", "CMPCC", "Both methods"), self.forms):
            b = QGroupBox(title)
            lay = QVBoxLayout(b)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(f)
            f.changed.connect(self._own)
            boxes.append(b)
        self.go = button("Make images", make_images, main=True)
        self.stale = notice()
        look = QGroupBox("Colours")
        lay = QVBoxLayout(look)
        lay.setContentsMargins(0, 0, 0, 0)
        self.map = MapChoice("dispersion", style.IMAGE)
        self.map.changed.connect(self._colours)
        lay.addWidget(self.map)
        boxes.insert(0, look)

        self.plots = {m: ImagePlot(m, self._stroke) for m in METHODS}
        a, b = (self.plots[m].w for m in METHODS)
        b.setXLink(a)
        b.setYLink(a)
        row = QHBoxLayout()
        row.addWidget(a)
        row.addWidget(b)

        self.tools = QButtonGroup(self)
        bar = QHBoxLayout()
        for k, (t, tip) in enumerate((("Pick", "Drag along the ridge to move the picks"),
                                      ("Erase", "Drag over picks to remove them"),
                                      ("Track from here", "Click a point on the ridge; it is followed both ways"),
                                      ("Move view", "Drag to pan, wheel to zoom"))):
            r = QRadioButton(t)
            r.setToolTip(tip)
            self.tools.addButton(r, k)
            bar.addWidget(r)
        self.tools.button(0).setChecked(True)
        self.tools.idClicked.connect(self._tool)
        bar.addStretch(1)
        bar.addWidget(button("Restore automatic picks", self._restore, tip="For both methods at this position"))
        options = QHBoxLayout()
        self.snap = QCheckBox("Snap to the ridge")
        self.snap.setChecked(True)
        self.show_other = QCheckBox("Show the other method")
        self.show_sides = QCheckBox("Show forward and reverse")
        self.show_sides.setToolTip("Common Zone only: solid = shots on the low side, dashed = shots on the high side")
        self.smoothing = QComboBox()
        self.smoothing.addItems([n for n, _ in SMOOTHING])
        self.smoothing.setToolTip("Smooths each curve along frequency before the inversion. Picks with a small error keep\n"
                                  "their place, uncertain ones follow their neighbours. The picks themselves are not changed.")
        self.smoothing.currentIndexChanged.connect(self._smooth)
        self.blur = QCheckBox("Smooth image")
        self.blur.setToolTip("Also used by snapping and tracking. The automatic picks come from the original image.")
        self.blur.toggled.connect(self._blur)
        options.addWidget(self.blur)
        options.addWidget(QLabel("Smooth curve"))
        options.addWidget(self.smoothing)
        for w in (self.snap, self.show_other, self.show_sides):
            options.addWidget(w)
        self.show_other.toggled.connect(lambda: self.draw())
        self.show_sides.toggled.connect(lambda: self.draw())
        options.addStretch(1)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Position (m)", "Shots", "Pairs", "Methods differ (%)", "Uncertainty (%)",
                                              "Forward/reverse differ (%)", "Edited"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setFixedHeight(190)
        self.table.currentCellChanged.connect(lambda r, *_: r >= 0 and state.select(r))

        main = QVBoxLayout()
        main.addWidget(self.stale)
        main.addLayout(bar)
        main.addLayout(options)
        main.addLayout(row, 1)
        main.addWidget(soft("Filled points are the picks used; with smoothing on, the orange line through them goes into the "
                            "inversion. Hollow points are outside the wavelength limits (dashed lines): two receiver "
                            "spacings and one zone length."))
        main.addWidget(self.table)
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(self.go)
        left.addWidget(side_panel(*boxes), 1)
        lay.addLayout(left)
        lay.addLayout(main, 1)
        state.replaced.connect(self._reload)
        state.settings.connect(self._settings)
        state.geometry.connect(self._stale)
        state.images.connect(self._reload)
        state.picks.connect(self._picks)
        state.selected.connect(self._selected)
        self._colours()
        self._reload()

    def _colours(self):
        for q in self.plots.values():
            q.img.setColorMap(self.map.map())

    def _blur(self, on):
        self.state.project.smooth_image = on
        self.state.dirty = True
        self.draw()

    def _smooth(self, i):
        self.state.project.invert.curve_smoothing = SMOOTHING[i][1]
        self.state.picks.emit(self.state.position)

    def _own(self):
        self.state.own_settings = True
        self.state.settings.emit()

    def _settings(self):
        for f in self.forms:
            f.load()
        self._stale()

    def _stale(self):
        p = self.state.project
        bad = p.image.problems()
        if bad:
            self.stale.setText(" ".join(bad))
        elif p.images_stale:
            self.stale.setText("The geometry or settings changed after these images were made. Make the images again to use them.")
        self.stale.setVisible(bool(bad) or p.images_stale)
        self.go.setEnabled(bool(p.shots) and not bad)

    def _reload(self):
        with QSignalBlocker(self.smoothing), QSignalBlocker(self.blur):
            self.blur.setChecked(self.state.project.smooth_image)
            now = self.state.project.invert.curve_smoothing
            self.smoothing.setCurrentIndex(int(np.argmin([abs(v - now) for _, v in SMOOTHING])))
        self._settings()
        self._fill_table()
        self.draw(rescale=True)

    def _fill_table(self):
        p = self.state.project
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(p.positions))
            for i, (pos, t) in enumerate(zip(p.positions, section.checks(p))):
                z, c = pos.curves.get("zone"), pos.curves.get("cmpcc")
                cells = [f"{pos.x:g}", str(z.count) if z else "", str(c.count) if c else "",
                         *("" if np.isnan(v) else f"{v:.1f}" for v in t),
                         "yes" if any(k.edited for k in pos.curves.values()) else ""]
                for k, v in enumerate(cells):
                    it = QTableWidgetItem(v)
                    it.setTextAlignment(Qt.AlignCenter)
                    # warn where the methods differ by more than their own uncertainty explains
                    if k == 3 and np.isfinite(t[0]) and t[0] > 5 and t[0] > t[1]:
                        it.setText(v + "  ⚠")
                        it.setToolTip("The methods differ by more than their uncertainty")
                    self.table.setItem(i, k, it)
            if p.positions:
                self.table.setCurrentCell(self.state.position, 0)

    def _selected(self, i):
        with QSignalBlocker(self.table):
            self.table.setCurrentCell(i, 0)
        self.draw()

    def _picks(self, _):
        self._fill_table()
        self.draw()

    def draw(self, rescale=False):
        p = self.state.project
        for q in self.plots.values():
            q.w.setEnabled(bool(p.positions))
            if p.positions:
                q.show(p, p.positions[self.state.position], self.show_other.isChecked(), self.show_sides.isChecked(), rescale)
            else:
                for i in (q.img, *q.limits, q.err, q.other, q.fwd, q.rev, q.unused, q.used, q.smooth):
                    i.setVisible(False)
                q.w.setTitle(TITLES[q.method], color=style.INK, size="10pt")

    # ---- picking ----
    def _tool(self, k):
        for q in self.plots.values():
            q.box.editing = k != 3

    def _stroke(self, method, a, b, end):
        p = self.state.project
        if not p.positions or method not in p.positions[self.state.position].curves:
            return
        c, f, v, tool = p.positions[self.state.position].curves[method], p.freqs, p.vels, self.tools.checkedId()
        if tool == 2:
            if end:
                k = int(np.abs(f - b.x()).argmin())
                if v[0] <= b.y() <= v[-1]:
                    c.pick = methods.pick(shown(p, c), f, v, shortest=2 * p.spacing, start=(k, b.y()))
                    self.state.picks.emit(self.state.position)
            return
        image = shown(p, c)
        half = (f[1] - f[0]) / 2
        lo, hi = min(a.x(), b.x()) - half, max(a.x(), b.x()) + half
        for k in np.flatnonzero((f >= lo) & (f <= hi)):
            w = 1.0 if a.x() == b.x() else np.clip((f[k] - a.x()) / (b.x() - a.x()), 0, 1)
            y = a.y() + w * (b.y() - a.y())
            if tool == 1:
                # erase only what the stroke touches: within 4% of the velocity range
                if np.isfinite(c.pick[k]) and abs(c.pick[k] - y) < 0.04 * (v[-1] - v[0]):
                    c.pick[k] = np.nan
            elif v[0] <= y <= v[-1]:
                near = np.flatnonzero(np.abs(v - y) <= max(0.05 * y, v[1] - v[0]))
                c.pick[k] = v[near[image[near, k].argmax()]] if self.snap.isChecked() and len(near) else y
        if end:
            self.state.picks.emit(self.state.position)
        else:
            self.draw()

    def _restore(self):
        p = self.state.project
        if p.positions:
            for c in p.positions[self.state.position].curves.values():
                c.pick = c.auto.copy()
            self.state.picks.emit(self.state.position)
