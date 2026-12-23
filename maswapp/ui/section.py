"""Page 4: inversion, the 2D Vs section of both methods, and the profile at one position."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter, QPicture
from PySide6.QtWidgets import QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from ..core import inversion, section
from ..core.project import METHODS, TITLES
from . import style
from .common import Form, MapChoice, button, notice, number, side_panel, soft

ROWS = [
    ("smooth_layers", "Layers", "", 4, 40, 1, 0, "Fixed layers that get thicker with depth"),
    ("link_side", "Change allowed sideways", "%", 0, 500, 5, 0, "Typical Vs change from one profile to the next. Smaller is smoother; "
     "0 switches the link off. Use a large value or 0 where the ground changes abruptly."),
    ("link_down", "Change allowed with depth", "%", 1, 500, 5, 0, "Typical Vs change from one layer to the next. Smaller is smoother."),
    ("layers", "Layers", "", 2, 12, 1, 0, "Including the half-space below"),
    ("depth", "Depth (0 = half the zone)", "m", 0, 500, 1, 1, "Deeper than half the zone length is not supported by the data"),
    ("vs_min", "Lowest Vs", "m/s", 10, 5000, 10, 0, ""),
    ("vs_max", "Highest Vs", "m/s", 50, 6000, 50, 0, ""),
    ("max_drop", "Largest Vs drop with depth", "%", 0, 90, 5, 0, "From one layer to the next. Raise it where a soft layer lies under a stiff one."),
    ("min_error", "Smallest pick error", "%", 0.1, 50, 0.5, 1, "Picks are never trusted more than this"),
    ("runs", "Independent runs", "", 1, 50, 1, 0, "More runs explore more models and take longer"),
    ("iterations", "Steps per run", "", 10, 2000, 10, 0, "")]

LAYERED = ("layers", "depth", "vs_min", "vs_max", "max_drop", "min_error", "runs", "iterations")
SMOOTH = ("smooth_layers", "link_side", "link_down", "depth", "vs_min", "vs_max", "min_error")
STYLES = (("Layered", "evodcinv", LAYERED, "Each position is inverted on its own. Many layered models are tried, all that fit the "
           "picks within their error are kept, and their spread is the uncertainty shown."),
          ("Smooth, neighbours linked", "smooth", SMOOTH, "The whole line is inverted at once. Neighbouring layers and "
           "profiles are linked, so real steps look gradual. The uncertainty shown includes that link, so it is narrower "
           "than for the layered style."))
CHECKS = (("methods differ", style.BLUE, "o", "●"), ("uncertainty", style.ORANGE, "s", "■"),
          ("forward and reverse differ", style.AQUA, "t", "▼"))


class Cells(pg.GraphicsObject):
    """Coloured cells of a section. Columns may start at different ground levels."""

    def __init__(self):
        super().__init__()
        self.pic, self.rect = QPicture(), QRectF()

    def set(self, x, width, top, dz, vs, fade, levels, sign, colours):
        self.prepareGeometryChange()
        self.pic, lut = QPicture(), colours.getLookupTable(nPts=256)
        q = QPainter(self.pic)
        q.setPen(Qt.NoPen)
        lo, hi = levels
        for i in range(len(x)):
            for k in np.flatnonzero(np.isfinite(vs[:, i])):
                c = lut[int(np.clip((vs[k, i] - lo) / max(hi - lo, 1e-9) * 255, 0, 255))]
                # faded towards white rather than transparent, so that overlaps do not show
                q.setBrush(QColor(*(int(255 + (v - 255) * fade[k, i]) for v in c[:3])))
                # cells overlap by 2% so that no hairline shows between them
                q.drawRect(QRectF(x[i] - width / 2, top[i] + sign * k * dz, width * 1.002, sign * dz * 1.02).normalized())
        q.end()
        self.rect = QRectF(self.pic.boundingRect())
        if len(x):
            ends = [top.min(), top.max(), (top + sign * dz * len(vs)).min(), (top + sign * dz * len(vs)).max()]
            self.rect = QRectF(QPointF(x[0] - width / 2, min(ends)), QPointF(x[-1] + width / 2, max(ends)))
        self.update()

    def paint(self, p, *_):
        p.setRenderHint(QPainter.Antialiasing, False)
        p.drawPicture(0, 0, self.pic)

    def boundingRect(self):
        return self.rect


class SectionPage(QWidget):
    def __init__(self, state, invert, export):
        super().__init__()
        self.state = state
        self.form = Form(lambda: state.project.invert, ROWS)
        self.form.changed.connect(self._changed)
        self.all = button("Invert all positions", lambda: invert(None), main=True)
        self.one = button("Invert this position only", lambda: invert([state.position]))
        self.export = button("Export results…", export)
        settings = QGroupBox("Inversion")
        s = QVBoxLayout(settings)
        s.setContentsMargins(0, 0, 0, 0)
        self.style_ = QComboBox()
        self.style_.addItems([t[0] for t in STYLES])
        self.style_.currentIndexChanged.connect(self._style)
        self.about = soft("")
        s.addWidget(self.style_)
        s.addWidget(self.form)
        s.addWidget(self.about)
        view = QGroupBox("Section display")
        v = QVBoxLayout(view)
        v.setContentsMargins(0, 0, 0, 0)
        self.map = MapChoice("section", style.VS)
        self.map.changed.connect(lambda: self.draw())
        v.addWidget(self.map)
        self.blend = QCheckBox("Interpolate between profiles")
        self.blend.setToolTip("Display only. The profiles and the exported tables stay as calculated.")
        self.blend.setChecked(True)
        self.fade = QCheckBox("Fade where uncertain")
        self.fade.setChecked(True)
        self.auto = QCheckBox("Automatic colour range")
        self.auto.setChecked(True)
        self.lo, self.hi = number(100, 0, 6000, 10, "m/s", 0), number(500, 1, 6000, 10, "m/s", 0)
        r = QHBoxLayout()
        r.addWidget(self.lo)
        r.addWidget(self.hi)
        self.elev = QCheckBox("Draw below the ground elevation")
        for w in (self.blend, self.fade, self.auto):
            v.addWidget(w)
            w.toggled.connect(lambda: self.draw())
        v.addLayout(r)
        v.addWidget(self.elev)
        self.elev.toggled.connect(lambda: self.draw(rescale=True))
        for w in (self.lo, self.hi):
            w.valueChanged.connect(self._range)
        v.addWidget(soft("A cell fades fully once the accepted models spread by 30% or more. "
                         "Cells below half the longest wavelength used are left blank."))
        self.stale = notice()

        self.area = pg.GraphicsLayoutWidget()
        self.sec, self.cells, self.dots, self.marks = {}, {}, {}, []
        for row, m in enumerate(METHODS):
            a = self.area.addPlot(row=row, col=0)
            a.setTitle(TITLES[m], color=style.INK, size="10pt")
            self.sec[m], self.cells[m] = a, Cells()
            a.addItem(self.cells[m])
            self.dots[m] = pg.ScatterPlotItem(symbol="t", size=8, pen=pg.mkPen("w"), brush=style.INK)
            self.dots[m].setZValue(5)
            a.addItem(self.dots[m])
        self.check = self.area.addPlot(row=2, col=0)
        # the key sits in the title, where it cannot cover a line
        self.check.setTitle("Checks on the picks: " + ", ".join(
            f"<span style='color:{c}'>{mark}</span> {name}" for name, c, _, mark in CHECKS), color=style.INK, size="10pt")
        self.check.setLabel("left", "% of velocity")
        self.check.setLabel("bottom", "Position along the line (m)")
        self.check.showGrid(y=True, alpha=0.15)
        # a bar without its own image: levels are set in draw()
        self.bar = pg.ColorBarItem(values=(100, 500), colorMap=style.VS, label="Vs (m/s)", interactive=False, width=14)
        self.area.addItem(self.bar, row=0, col=1, rowspan=2)
        for a in (*self.sec.values(), self.check):
            a.setMenuEnabled(False)
            a.hideButtons()
            a.getAxis("left").setWidth(56)
            a.getAxis("left").enableAutoSIPrefix(False)
            a.getAxis("bottom").enableAutoSIPrefix(False)
            if a is not self.sec["zone"]:
                a.setXLink(self.sec["zone"])
            line = pg.InfiniteLine(0, pen=pg.mkPen(style.INK, width=1, style=Qt.DashLine))
            self.marks.append(line)
            a.addItem(line, ignoreBounds=True)
        self.sec["cmpcc"].setYLink(self.sec["zone"])
        self.area.ci.layout.setRowStretchFactor(0, 3)
        self.area.ci.layout.setRowStretchFactor(1, 3)
        self.area.ci.layout.setRowStretchFactor(2, 2)
        self.area.scene().sigMouseClicked.connect(self._click)
        self.area.scene().sigMouseMoved.connect(self._hover)
        self.read = soft("Point at the section to read a value. Click a column to see its profile.")

        self.prof = style.plot("Vs profile", "Vs (m/s)", "Depth (m)")
        self.prof.invertY(True)
        self.fit = style.plot("Fit to the curves", "Frequency (Hz)", "Phase velocity (m/s)")
        for w in (self.prof, self.fit):
            w.addLegend(offset=(-8, 8), labelTextColor=style.INK, brush=(255, 255, 255, 200))
        self.facts = soft("")
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.prof, 3)
        rl.addWidget(self.fit, 2)
        rl.addWidget(self.facts)
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.stale)
        ml.addWidget(self.area, 1)
        ml.addWidget(self.read)
        split = QSplitter()
        split.addWidget(mid)
        split.addWidget(right)
        split.setSizes([720, 340])
        left = QVBoxLayout()
        left.addWidget(self.all)
        left.addWidget(self.one)
        left.addWidget(self.export)
        left.addWidget(side_panel(settings, view), 1)
        lay = QHBoxLayout(self)
        lay.addLayout(left)
        lay.addWidget(split, 1)
        state.replaced.connect(self._reload)
        for sig in (state.images, state.profiles):
            sig.connect(lambda: self.draw(rescale=True))
        state.picks.connect(lambda _: self.draw())
        state.settings.connect(self._stale)
        state.geometry.connect(lambda: self.draw())
        state.selected.connect(lambda _: self._position())
        self._reload()

    def _reload(self):
        self.form.load()
        engines = [t[1] for t in STYLES]
        with QSignalBlocker(self.style_):
            self.style_.setCurrentIndex(engines.index(self.state.project.invert.engine))
        self._show_style()
        with QSignalBlocker(self.elev):
            self.elev.setChecked(any(s.rz.any() or s.sz for s in self.state.project.shots))
        self.draw(rescale=True)

    def _style(self, i):
        self.state.project.invert.engine = STYLES[i][1]
        self._show_style()
        self._changed()

    def _show_style(self):
        _, _, names, about = STYLES[self.style_.currentIndex()]
        self.form.show_only(names)
        self.about.setText(about)

    def _changed(self):
        self.state.dirty = True
        self._stale()

    def _range(self):
        with QSignalBlocker(self.auto):
            self.auto.setChecked(False)
        self.draw()

    def _stale(self):
        p = self.state.project
        bad, old = p.invert.problems(), len(section.stale(p))
        text = " ".join(bad)
        if not bad and p.images_stale:
            text = "The geometry or image settings changed after the images were made. Make the images again, then invert."
        elif not bad and old:
            text = f"{old} profiles are older than the picks or settings. Invert again to update them."
        self.stale.setText(text)
        self.stale.setVisible(bool(text))
        self.all.setEnabled(bool(p.positions) and not bad)
        self.one.setEnabled(bool(p.positions) and not bad and p.invert.engine != "smooth")
        self.export.setEnabled(bool(p.positions))

    def _ground(self, x):
        """Ground elevation from receivers and sources."""
        pts = {}
        for s in self.state.project.active():
            pts.update(zip(s.rx.tolist(), s.rz.tolist()))
        if not pts:
            return np.zeros(len(x))
        k = sorted(pts)
        return np.interp(x, k, [pts[a] for a in k])

    def draw(self, rescale=False):
        p = self.state.project
        self._stale()
        g = {m: section.grid(p, m) for m in METHODS}
        self.g = g
        have = [v[2][np.isfinite(v[2])] for v in g.values()]
        have = np.concatenate(have) if have else np.array([])
        if self.auto.isChecked() and len(have):
            lo, hi = np.percentile(have, [2, 98])
            for w, v in ((self.lo, 10 * np.floor(lo / 10)), (self.hi, 10 * np.ceil(hi / 10))):
                with QSignalBlocker(w):
                    w.setValue(int(v))
        levels = (self.lo.value(), max(self.hi.value(), self.lo.value() + 1))
        colours = self.map.map()
        self.bar.setColorMap(colours)
        self.bar.setLevels(levels)
        up = self.elev.isChecked()
        for m in METHODS:
            x, z, vs, spread = g[m]
            width = p.made_with.get("step", 1.0)
            top = self._ground(x) if up else np.zeros(len(x))
            cx, cv, cs, cw, cd = x, vs, spread, width, 0.5
            if self.blend.isChecked():
                cx, cz, cv, cs = section.between(p, m)
                if len(cx) > 1:
                    cw, cd = cx[1] - cx[0], cz[1] - cz[0]
            fade = 1 - 0.85 * np.clip(np.nan_to_num(cs) / 30, 0, 1) if self.fade.isChecked() else np.ones_like(cv)
            self.cells[m].set(cx, cw, self._ground(cx) if up else np.zeros(len(cx)), cd, cv, fade, levels, -1 if up else 1, colours)
            real = np.array([m in q.profiles for q in p.positions], bool)
            self.dots[m].setData(x[real], top[real])
            a = self.sec[m]
            a.invertY(not up)
            a.setLabel("left", "Elevation (m)" if up else "Depth (m)")
            if rescale and len(x) and len(z):
                deepest = z[np.isfinite(vs).any(axis=1)].max() + 0.25 if np.isfinite(vs).any() else z[-1]
                a.setXRange(x[0] - width / 2, x[-1] + width / 2, padding=0.01)
                a.setYRange(*((top.min() - deepest, top.max()) if up else (0, deepest)), padding=0.02)
        self.check.clearPlots()
        t = section.checks(p)
        x = np.array([q.x for q in p.positions])
        for k, (name, c, sym, _) in enumerate(CHECKS):
            ok = np.isfinite(t[:, k])
            if ok.any():
                self.check.plot(x[ok], t[ok, k], pen=pg.mkPen(c, width=2), symbol=sym, symbolSize=8, symbolBrush=c,
                                symbolPen=pg.mkPen("w"))
        if np.isfinite(t).any():
            self.check.setYRange(0, np.nanmax(t) * 1.1, padding=0)
        self._position()

    def _position(self):
        p = self.state.project
        for w in (self.prof, self.fit):
            w.clear()
        self.facts.setText("")
        for m in self.marks:
            m.setVisible(bool(p.positions))
        if not p.positions:
            return
        q = p.positions[self.state.position]
        for m in self.marks:
            m.setValue(q.x)
        self.prof.setTitle(f"Vs profile at {q.x:g} m", color=style.INK, size="10pt")
        facts, deepest = [], 0
        for m in METHODS:
            col, r, c = style.METHOD[m], q.profiles.get(m), q.curves.get(m)
            faint = QColor(col)
            faint.setAlpha(45)
            if c is not None:
                v_in, ok, error, _ = inversion.inputs(p, q, m)
                self.fit.addItem(pg.ErrorBarItem(x=p.freqs[ok], y=v_in[ok], height=2 * error[ok], beam=0, pen=pg.mkPen(faint, width=3)))
                self.fit.plot(p.freqs[ok], v_in[ok], pen=None, symbol="o", symbolSize=5, symbolBrush=col, symbolPen=None)
            if r is None:
                continue
            lo, mid, hi = np.percentile(r.vs, [16, 50, 84], axis=0)
            edge = np.repeat(np.append(r.z - 0.25, r.z[-1] + 0.25), 2)[1:-1]
            a, b = (pg.PlotCurveItem(np.repeat(v, 2), edge, pen=pg.mkPen(None)) for v in (lo, hi))
            # the band is drawn as one closed outline, since FillBetweenItem fills between y values only
            path = pg.arrayToQPath(np.concatenate([np.repeat(lo, 2), np.repeat(hi, 2)[::-1]]), np.concatenate([edge, edge[::-1]]))
            band = pg.QtWidgets.QGraphicsPathItem(path)
            band.setBrush(faint)
            band.setPen(pg.mkPen(None))
            self.prof.addItem(a)
            self.prof.addItem(b)
            self.prof.addItem(band)
            self.prof.plot(np.repeat(mid, 2), edge, pen=pg.mkPen(col, width=2), name=TITLES[m])
            self.prof.addItem(pg.InfiniteLine(r.zmax, angle=0, pen=pg.mkPen(col, width=1, style=Qt.DotLine)))
            if len(r.fit):
                self.fit.plot(p.freqs, r.fit[0], pen=pg.mkPen(col, width=2), connect="finite", name=TITLES[m])
            deepest = max(deepest, r.z[-1])
            v = section.mean_vs(r, 30.0)
            d, name = (30.0, "Vs30") if v else (np.floor(min(r.zmax, r.z[-1])), f"average Vs to {int(min(r.zmax, r.z[-1]))} m")
            v = v or (section.mean_vs(r, d) if d >= 1 else None)
            facts.append(f"<b>{TITLES[m]}</b>: misfit {r.misfit:.2f}, {'smooth' if r.engine == 'smooth' else f'{len(r.vs)} models'}, depth limit {r.zmax:.1f} m"
                         + (f", {name} = {v[0]:.0f} m/s ({v[1]:.0f} to {v[2]:.0f})" if v else "")
                         + (". <b>No model fits within the error</b>" if r.misfit > 1 else ""))
        if deepest:
            self.prof.setYRange(0, deepest, padding=0.01)
            facts.append("Bands hold the middle 68% of the accepted models. Dotted lines mark the depth limits.")
        self.facts.setText("<br>".join(facts))

    def _at(self, scene):
        for m, a in self.sec.items():
            if a.vb.sceneBoundingRect().contains(scene):
                return m, a.vb.mapSceneToView(scene)
        if self.check.vb.sceneBoundingRect().contains(scene):
            return "check", self.check.vb.mapSceneToView(scene)
        return None, None

    def _click(self, e):
        m, at = self._at(e.scenePos())
        x = np.array([q.x for q in self.state.project.positions])
        if m and len(x):
            self.state.select(int(np.abs(x - at.x()).argmin()))

    def _hover(self, scene):
        m, at = self._at(scene)
        if m not in METHODS:
            return
        x, z, vs, spread = self.g[m]
        if not len(x) or not len(z):
            return
        i = int(np.abs(x - at.x()).argmin())
        depth = self._ground(x[i:i + 1])[0] - at.y() if self.elev.isChecked() else at.y()
        k = int(np.floor(depth / 0.5))
        if 0 <= k < len(z) and np.isfinite(vs[k, i]):
            self.read.setText(f"{TITLES[m]} at {x[i]:g} m, depth {z[k]:.1f} m: Vs {vs[k, i]:.0f} m/s ± {spread[k, i]:.0f}%")

    def save_picture(self, path):
        from pyqtgraph.exporters import ImageExporter
        for m in self.marks:
            m.hide()
        try:
            e = ImageExporter(self.area.scene())
            e.parameters()["width"] = 2400
            e.export(path)
        finally:
            for m in self.marks:
                m.show()
