"""Page 4: inversion, the 2D Vs section, and the 1D profiles, which are switched on and off by clicking."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QPointF, QRectF, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPicture
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core import inversion, section
from ..core.project import TITLES, Profile
from . import style
from .common import Form, MapChoice, button, notice, number, side_panel, soft

ROWS = [
    ("layers", "Layers", "", 2, 12, 1, 0, "Including the half-space below"),
    ("depth", "Depth (0 = automatic)", "m", 0, 500, 1, 1, "0 = half the zone or section length, or half the largest pair spacing. Deeper is not supported by the data"),
    ("vs_min", "Lowest Vs", "m/s", 10, 5000, 10, 0, ""),
    ("vs_max", "Highest Vs", "m/s", 50, 6000, 50, 0, ""),
    ("max_drop", "Largest Vs drop with depth", "%", 0, 90, 5, 0, "From one layer to the next. Raise it where a soft layer lies under a stiff one."),
    ("min_error", "Smallest pick error", "%", 0.1, 50, 0.5, 1, "Picks are never trusted more than this"),
    ("runs", "Independent runs", "", 1, 50, 1, 0, "More runs explore more models and take longer"),
    ("iterations", "Steps per run", "", 10, 2000, 10, 0, "")]


TABLE = 220         # least height of the table under the section, pixels
HINT = "Click a column to show or hide its 1D profile."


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
        s.addWidget(self.form)
        s.addWidget(soft("Many Vs models are tried, then all kinds that fit the curve within its error "
                         "are sampled evenly. Their spread is the uncertainty shown."))
        view = QGroupBox("Section display")
        v = QVBoxLayout(view)
        v.setContentsMargins(0, 0, 0, 0)
        self.map = MapChoice("section", style.VS, "Jet (rainbow)")
        self.map.changed.connect(lambda: self.draw())
        v.addWidget(self.map)
        self.blend = QCheckBox("Interpolate between profiles")
        self.blend.setToolTip("Display only. The profiles and the exported tables stay as calculated.")
        self.blend.setChecked(True)
        self.smooth = QCheckBox("Smooth section")
        self.smooth.setToolTip("A blur of the drawing. Display only, like the interpolation.")
        tip = "Standard deviation of the blur. Detail narrower than about twice this fades. 0 = none in this direction."
        self.along, self.down = number(2, 0, 1000, 0.5, "m", 1), number(0.3, 0, 100, 0.1, "m", 1)
        self.own_blur = False       # True once the user set the sideways value, so it no longer follows the profile distance
        self.along.valueChanged.connect(lambda: setattr(self, "own_blur", True))     # before the redraw below
        blur = QFormLayout()
        blur.setContentsMargins(20, 0, 0, 0)
        for text, w in (("Sideways", self.along), ("In depth", self.down)):
            blur.addRow(text, w)
            w.setToolTip(tip)
            w.setEnabled(False)
            self.smooth.toggled.connect(w.setEnabled)
            w.valueChanged.connect(lambda: self.draw())
        self.fade = QCheckBox("Fade where uncertain")
        self.fade.setChecked(True)
        self.auto = QCheckBox("Automatic colour range")
        self.auto.setChecked(True)
        self.lo, self.hi = number(100, 0, 6000, 10, "m/s", 0), number(500, 1, 6000, 10, "m/s", 0)
        r = QHBoxLayout()
        r.addWidget(self.lo)
        r.addWidget(self.hi)
        self.elev = QCheckBox("Draw below the ground elevation")
        self.fill = QCheckBox("Stretch to fill the window")
        self.scale = number(1, 0.1, 100, 0.5, "×", 1)
        self.scale.setToolTip("1 = true scale: a metre of depth is as long as a metre along the line.\n2 = depths are drawn twice as large.")
        shape = QFormLayout()
        shape.setContentsMargins(0, 0, 0, 0)
        shape.addRow("Vertical scale", self.scale)
        v.addLayout(shape)
        v.addWidget(self.fill)
        self.fill.toggled.connect(self.scale.setDisabled)
        self.fill.toggled.connect(lambda: self.draw(rescale=True))
        self.scale.valueChanged.connect(lambda: self.draw(rescale=True))
        for w in (self.blend, self.smooth, self.fade, self.auto):
            v.addWidget(w)
            if w is self.smooth:
                v.addLayout(blur)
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
        self.sec = self.area.addPlot(row=0, col=0)
        self.cells, self.dots = Cells(), pg.ScatterPlotItem(symbol="t", size=13, pen=pg.mkPen("w"))
        self.dots.setZValue(5)
        self.sec.addItem(self.cells)
        self.sec.addItem(self.dots)
        self.sec.setLabel("bottom", "Position along the line (m)")
        self.sec.setMenuEnabled(False)
        self.sec.hideButtons()
        for side in ("left", "bottom"):
            self.sec.getAxis(side).enableAutoSIPrefix(False)
        # a bar without its own image: levels are set in draw()
        self.bar = pg.ColorBarItem(values=(100, 500), colorMap=style.VS, label="Vs (m/s)", interactive=False, width=14)
        self.area.addItem(self.bar, row=0, col=1)
        self.area.scene().sigMouseClicked.connect(self._click)
        self.area.scene().sigMouseMoved.connect(self._hover)
        self.read = soft(HINT)
        self.extent = 1.0, 1.0  # metres shown across and down
        self.live = None        # (position, Step or finished Profile) while the inversion runs
        self.on = {}            # position -> colour slot, in the order they were switched on
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Position (m)", "Show profile", "In section", "Misfit", "Depth limit (m)", "Average Vs (m/s)"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(TABLE)
        self.table.itemChanged.connect(self._ticked)
        self.table.currentCellChanged.connect(lambda r, *_: r >= 0 and state.select(r))

        self.prof = style.plot("1D Vs profiles", "Vs (m/s)", "Depth (m)")
        self.prof.invertY(True)
        self.fit = style.plot("Fit to the curves", "Frequency (Hz)", "Phase velocity (m/s)")
        for w in (self.prof, self.fit):
            w.addLegend(offset=(-8, 8), labelTextColor=style.INK, brush=(255, 255, 255, 200))
        self.facts = soft("")
        self.before, self.after = QCheckBox("Before inversion"), QCheckBox("After inversion")
        self.before.setToolTip("Dashed: read straight off the picks. Each phase velocity is put at a third of its wavelength.\n"
                               "A rough guide to compare with. The inversion does not start from it.")
        self.after.setToolTip("Solid: the median of the models that fit, with their spread")
        ticks = QHBoxLayout()
        ticks.addWidget(QLabel("1D Vs"))
        for w in (self.before, self.after):
            w.setChecked(True)
            w.toggled.connect(lambda: self._profiles())
            ticks.addWidget(w)
        ticks.addStretch(1)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addLayout(ticks)
        rl.addWidget(self.prof, 3)
        rl.addWidget(self.fit, 2)
        rl.addWidget(self.facts)
        rl.addWidget(button("Hide all profiles", self._hide))
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.stale)
        ml.addWidget(self.area)
        ml.addWidget(self.read)
        ml.addWidget(self.table, 1)
        self.mid = mid
        mid.installEventFilter(self)
        self.sec.vb.sigResized.connect(lambda _: self._shape())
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
        state.images.connect(self._fresh)
        state.method.connect(self._fresh)
        state.profiles.connect(self._inverted)
        state.step.connect(self._step)
        state.picks.connect(lambda _: self.draw())
        state.settings.connect(self._stale)
        state.geometry.connect(lambda: self.draw())
        state.selected.connect(self._selected)
        self._reload()

    def eventFilter(self, what, e):
        if what is self.mid and e.type() == QEvent.Resize:
            self._shape()
        return super().eventFilter(what, e)

    def _shape(self):
        """Give the section the height its scale needs, and the rest of the page to the table."""
        room = self.mid.height() - TABLE - self.read.height() - (self.stale.height() if self.stale.isVisible() else 0) - 24
        high, box, (across, deep) = room, self.sec.vb, self.extent
        if not self.fill.isChecked():
            around = self.area.height() - box.height()          # title and axis
            high = min(room, around + max(box.width() * deep / across * self.scale.value(), 60))
        if abs(high - self.area.height()) > 1:
            self.area.setFixedHeight(max(int(high), 140))

    def _reload(self):
        self.form.load()
        with QSignalBlocker(self.elev):
            self.elev.setChecked(any(s.rz.any() or s.sz for s in self.state.project.shots))
        self._fresh()

    def _fresh(self):
        """Other results: start with the profile at the current position."""
        self.on = {}
        self._inverted()

    def _inverted(self):
        ps = self.state.project.positions
        self.on = {i: c for i, c in self.on.items() if i < len(ps)}
        if not self.on and ps:
            self.on = {self.state.position: 0}
        self.draw(rescale=True)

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
        self.one.setEnabled(bool(p.positions) and not bad)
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
        x, z, vs, spread = self.g = section.grid(p)
        have = vs[np.isfinite(vs)]
        if self.auto.isChecked() and len(have):
            lo, hi = np.percentile(have, [2, 98])
            for w, v in ((self.lo, 10 * np.floor(lo / 10)), (self.hi, 10 * np.ceil(hi / 10))):
                with QSignalBlocker(w):
                    w.setValue(int(v))
        levels = (self.lo.value(), max(self.hi.value(), self.lo.value() + 1))
        colours, up, a = self.map.map(), self.elev.isChecked(), self.sec
        self.bar.setColorMap(colours)
        self.bar.setLevels(levels)
        width = p.made_with.get("step", 1.0)
        if not self.own_blur:
            with QSignalBlocker(self.along):
                self.along.setValue(width / 2)
        top = self._ground(x) if up else np.zeros(len(x))
        cx, cv, cs, cw, cd = x, vs, spread, width, 0.5
        if self.blend.isChecked():
            cx, cz, cv, cs = section.between(p)
            if len(cx) > 1:
                cw, cd = cx[1] - cx[0], cz[1] - cz[0]
        else:
            cz = z
        if self.smooth.isChecked() and len(cz):
            cv, cs = (section.smooth(cx, cz, a, self.along.value(), self.down.value()) for a in (cv, cs))
        fade = 1 - 0.85 * np.clip(np.nan_to_num(cs) / 30, 0, 1) if self.fade.isChecked() else np.ones_like(cv)
        self.cells.set(cx, cw, self._ground(cx) if up else np.zeros(len(cx)), cd, cv, fade, levels, -1 if up else 1, colours)
        how = [t for w, t in ((self.blend, "interpolated"), (self.smooth, "smoothed")) if w.isChecked()]
        a.setTitle(f"{TITLES[p.method]}: 2D Vs section" + (f" ({', '.join(how)})" if how else "") if len(have) else
                   f"{TITLES[p.method]}: not inverted yet" if len(x) else TITLES[p.method], color=style.INK, size="10pt")
        a.invertY(not up)
        a.setLabel("left", "Elevation (m)" if up else "Depth (m)")
        if rescale and len(x):
            deepest = z[np.isfinite(vs).any(axis=1)].max() + 0.25 if len(have) else p.invert.depth or p.length / 2
            a.setXRange(x[0] - width / 2, x[-1] + width / 2, padding=0.01)
            low, high = (top.min() - deepest, top.max()) if up else (0, deepest)
            a.setYRange(low, high, padding=0.03)
            self.extent = 1.02 * (x[-1] - x[0] + width), 1.06 * (high - low)
            a.setAspectLocked(not self.fill.isChecked(), 1 / self.scale.value())
            self._shape()
        self._fill_table()
        self._profiles()

    # ---- 1D profiles ----
    def _toggle(self, i):
        if i in self.on:
            del self.on[i]
        else:
            if len(self.on) == len(style.SERIES):       # every colour is taken: the oldest goes
                del self.on[next(iter(self.on))]
            self.on[i] = next(c for c in range(len(style.SERIES)) if c not in self.on.values())
        self._fill_table()
        self._profiles()

    def _hide(self):
        self.on = {}
        self._fill_table()
        self._profiles()

    def _selected(self, i):
        with QSignalBlocker(self.table):
            self.table.setCurrentCell(i, 0)

    def _ticked(self, item):
        i, on = item.row(), item.checkState() == Qt.Checked
        # the refresh replaces the table items, so it must wait until Qt is done with this one
        if item.column() == 1 and on != (i in self.on):
            QTimer.singleShot(0, lambda: self._toggle(i))
        elif item.column() == 2:
            ps = self.state.project.positions
            for q in ps:                    # two profiles cannot fill the same place
                if on and q is not ps[i] and abs(q.x - ps[i].x) < 0.01:
                    q.use = False
            ps[i].use = on
            self.state.dirty = True
            QTimer.singleShot(0, self.draw)

    def _fill_table(self):
        ps = self.state.project.positions
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(ps))
            for i, q in enumerate(ps):
                r = q.profile
                texts = [f"{q.x:g}", "", ""]
                if r:
                    name, v = self._average(r)
                    texts += [f"{r.misfit:.2f}", f"{r.zmax:.1f}", f"{v[0]:.0f} ({name})" if v else ""]
                else:
                    texts += ["", "", ""]
                for k, t in enumerate(texts):
                    it = QTableWidgetItem(t)
                    it.setTextAlignment(Qt.AlignCenter)
                    if k in (1, 2):
                        can = k == 1 or r
                        it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled if can else Qt.NoItemFlags)
                        it.setCheckState(Qt.Checked if can and (i in self.on if k == 1 else q.use) else Qt.Unchecked)
                    self.table.setItem(i, k, it)
            if ps:
                self.table.setCurrentCell(self.state.position, 0)

    @staticmethod
    def _average(r):
        """Vs30, or the average Vs to the depth limit where 30 m is not reached."""
        v = section.mean_vs(r, 30.0)
        if v:
            return "Vs30", v
        d = np.floor(min(r.zmax, r.z[-1]))
        return f"to {d:.0f} m", section.mean_vs(r, d) if d >= 1 else None

    def _markers(self, on):
        """A triangle per position: coloured while its 1D profile is on, hollow until it is inverted."""
        ps = self.state.project.positions
        x = np.array([q.x for q in ps])
        self.dots.setData(x, self._ground(x) if self.elev.isChecked() else np.zeros(len(x)),
                          brush=[pg.mkBrush(style.SERIES[on[i]] if i in on else "#9b9b9b" if q.profile else "w") for i, q in enumerate(ps)],
                          pen=[pg.mkPen("w" if i in on or q.profile else "#9b9b9b") for i, q in enumerate(ps)])

    def _picked(self, i, col, points):
        """The 1D Vs before inversion, dashed. Returns its range of Vs."""
        q = self.state.project.positions[i]
        z, v = inversion.from_picks(self.state.project, q)
        if not len(z):
            return []
        self.prof.plot(v, z, pen=pg.mkPen(col, width=1.5, style=Qt.DashLine), name=f"{q.x:g} m, before",
                       **dict(symbol="o", symbolSize=4, symbolBrush="w", symbolPen=col) if points else {})
        return [v.min(), v.max()]

    def _to_fit(self, i, faint, col):
        p = self.state.project
        v, ok, error, _ = inversion.inputs(p, p.positions[i])
        self.fit.addItem(pg.ErrorBarItem(x=p.freqs[ok], y=v[ok], height=2 * error[ok], beam=0, pen=pg.mkPen(faint, width=3)))
        self.fit.plot(p.freqs[ok], v[ok], pen=None, symbol="o", symbolSize=5, symbolBrush=col, symbolPen=None)

    def _band(self, lo, hi, edge, faint):
        # one closed outline, since FillBetweenItem fills between y values only
        band = pg.QtWidgets.QGraphicsPathItem(pg.arrayToQPath(
            np.concatenate([np.repeat(lo, 2), np.repeat(hi, 2)[::-1]]), np.concatenate([edge, edge[::-1]])))
        band.setBrush(faint)
        band.setPen(pg.mkPen(None))
        self.prof.addItem(band)

    @staticmethod
    def _edges(z):
        """Depths of the corners of a stepped profile with cells centred at z."""
        return np.repeat(np.append(z - 0.25, z[-1] + 0.25), 2)[1:-1]

    def _profiles(self):
        p = self.state.project
        for w in (self.prof, self.fit):
            w.clear()
        self.prof.setTitle("1D Vs profiles", color=style.INK, size="10pt")
        self._markers(self.on)
        # with several profiles on, bands and picks would bury each other
        few, facts, deepest, span = len(self.on) <= 2, [], 0, []
        before, after = self.before.isChecked(), self.after.isChecked()
        for i, slot in self.on.items():
            q, r, col = p.positions[i], p.positions[i].profile, style.SERIES[slot]
            faint = QColor(col)
            faint.setAlpha(45)
            deepest = max(deepest, r.z[-1] if r else p.invert.depth or p.limits(q.curve)[1] / 2)
            if few:
                self._to_fit(i, faint, col)
            if before:
                span += self._picked(i, col, few)
            if not r:
                facts.append(f"<b>{q.x:g} m</b>: not inverted yet")
            if not r or not after:
                continue
            lo, mid, hi = np.percentile(r.vs, [16, 50, 84], axis=0)
            edge = self._edges(r.z)
            if few:
                self._band(lo, hi, edge, faint)
                self.prof.addItem(pg.InfiniteLine(r.zmax, angle=0, pen=pg.mkPen(col, width=1, style=Qt.DotLine)))
                name, v = self._average(r)
                facts.append(f"<b>{q.x:g} m</b>: misfit {r.misfit:.2f}, depth limit {r.zmax:.1f} m"
                             + (f", average Vs {name.replace('Vs30', 'to 30 m')} = {v[0]:.0f} m/s ({v[1]:.0f} to {v[2]:.0f})" if v else "")
                             + (". <b>No model fits within the error</b>" if r.misfit > 1 else ""))
            self.prof.plot(np.repeat(mid, 2), edge, pen=pg.mkPen(col, width=2), name=f"{q.x:g} m")
            if len(r.fit):
                self.fit.plot(p.freqs, r.fit[0], pen=pg.mkPen(col, width=2), connect="finite", name=f"{q.x:g} m")
            # set by hand below: the bands do not count in the automatic range
            span += [lo.min(), hi.max()] if few else [mid.min(), mid.max()]
        if deepest:
            self.prof.setYRange(0, deepest, padding=0.01)
            if span:
                self.prof.setXRange(min(span), max(span), padding=0.05)
            if before:
                facts.append("Dashed: Vs before inversion, read off the picks at a third of the wavelength. A rough guide only.")
            if after and any(p.positions[i].profile for i in self.on):
                facts.append("Bands hold the middle 68% of the accepted models. Dotted lines mark the depth limits." if few
                             else "Bands and picks are drawn for up to two profiles.")
        elif p.positions:
            facts.append("Click the section to show a profile.")
        self.facts.setText("<br>".join(facts))

    # ---- while the inversion runs ----
    def _step(self, news):
        """Draw one position as it is being inverted: the chosen one first, then whichever comes next."""
        if news is None:
            if self.live:
                self.live = None
                self._profiles()
            return
        i, now = news
        if self.live and self.live[0] != i and i != self.state.position and not isinstance(self.live[1], Profile):
            return                          # stay with one position until it is finished
        if not self.live or self.live[0] != i:
            self.span = [np.inf, -np.inf]
        self.live = i, now
        p, col = self.state.project, style.BLUE
        q, done = p.positions[i], isinstance(now, Profile)
        faint = QColor(col)
        faint.setAlpha(45)
        for w in (self.prof, self.fit):
            w.clear()
        self._markers({i: 0})
        self.prof.setTitle(f"Inverting {q.x:g} m", color=style.INK, size="10pt")
        seen = self._picked(i, col, True) if self.before.isChecked() else []
        rows = np.percentile(now.vs, [16, 50, 84], axis=0) if done else now.vs
        edge, mid = self._edges(now.z), rows[len(rows) // 2]
        if len(rows) == 3:
            self._band(rows[0], rows[2], edge, faint)
        self.prof.plot(np.repeat(mid, 2), edge, pen=pg.mkPen(col, width=2),
                       name="median of the models that fit" if len(rows) == 3 else "best model so far")
        self._to_fit(i, faint, col)
        self.fit.plot(p.freqs, now.fit[0] if done else now.fit, pen=pg.mkPen(col, width=2), connect="finite")
        # the range only grows, so that the graph does not jump about
        self.span = [min(self.span[0], rows.min(), *seen), max(self.span[1], rows.max(), *seen)]
        self.prof.setXRange(*self.span, padding=0.05)
        self.prof.setYRange(0, now.z[-1], padding=0.01)
        self.facts.setText(f"<b>{q.x:g} m</b>: " + (f"finished, misfit {now.misfit:.2f}" if done else now.said))

    def _column(self, scene):
        """Nearest position to a point on the section, and that point."""
        x = np.array([q.x for q in self.state.project.positions])
        if not len(x) or not self.sec.vb.sceneBoundingRect().contains(scene):
            return None, None
        at = self.sec.vb.mapSceneToView(scene)
        return int(np.abs(x - at.x()).argmin()), at

    def _click(self, e):
        i, _ = self._column(e.scenePos())
        if i is not None and e.button() == Qt.LeftButton:
            self.state.select(i)
            self._toggle(i)

    def _hover(self, scene):
        i, at = self._column(scene)
        x, z, vs, spread = self.g
        if i is None or not len(z):
            return
        depth = self._ground(x[i:i + 1])[0] - at.y() if self.elev.isChecked() else at.y()
        k = int(np.floor(depth / 0.5))
        if 0 <= k < len(z) and np.isfinite(vs[k, i]):
            self.read.setText(f"Profile at {x[i]:g} m, depth {z[k]:.1f} m: Vs {vs[k, i]:.0f} m/s ± {spread[k, i]:.0f}%. {HINT}")

    def save_picture(self, path):
        from pyqtgraph.exporters import ImageExporter
        e = ImageExporter(self.area.scene())
        e.parameters()["width"] = 2400
        e.export(path)
