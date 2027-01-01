"""Page 3: the input shot gather beside the dispersion image made from it, with picking."""
import dataclasses

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core import imaging, inversion, line as lines, methods, preprocess, section
from ..core.geometry import receivers_used
from ..core.smooth import smooth_image
from ..core.project import CHOSEN, Ensemble, ImageSettings, TITLES
from . import gather, style
from .common import Form, MapChoice, Table, button, notice, side_panel, soft, to_number

IMAGE_ROWS = [
    ("fmin", "Lowest frequency", "Hz", 0.5, 2000, 1, 1, ""),
    ("fmax", "Highest frequency", "Hz", 1, 5000, 5, 1, ""),
    ("df", "Frequency step", "Hz", 0.05, 50, 0.5, 2, ""),
    ("vmin", "Lowest velocity", "m/s", 5, 5000, 10, 0, ""),
    ("vmax", "Highest velocity", "m/s", 20, 10000, 50, 0, ""),
    ("dv", "Velocity step", "m/s", 0.5, 100, 1, 1, ""),
    ("min_offset", "Smallest offset", "m", 0, 5000, 1, 1, "From the source to the nearest receiver of a zone or pair"),
    ("max_offset", "Largest offset", "m", 0, 5000, 5, 1, "From the source to the nearest receiver of a zone or pair"),
    ("step", "Distance between profiles", "m", 0.1, 1000, 1, 2, "Also the distance between the 1D Vs profiles"),
    ("min_shots", "Least number of shots", "", 1, 1000, 1, 0, "Positions with fewer shots are left out"),
    ("resamples", "Redraws for uncertainty", "", 0, 1000, 10, 0,
     "How often the shots are redrawn at random to measure the spread of the picks.\n"
     "One Ensemble has one shot, so it redraws the receivers instead.")]
ZONE_ROWS = [
    ("zone_length", "Zone length", "m", 0.5, 5000, 1, 2, "Longer zones reach deeper but blur sideways change. "
     "It also sets the longest wavelength used."),
    ("min_receivers", "Least receivers", "", 3, 1000, 1, 0, "Live receivers a shot needs inside the zone or section")]
CMP_ROWS = [
    ("bin_width", "Midpoint bin width", "m", 0.05, 1000, 0.5, 2, "Pairs whose midpoint is inside the bin are used"),
    ("max_spacing", "Largest pair spacing", "m", 0.5, 5000, 1, 2, "Shorter spacings give finer sideways detail. "
     "It also sets the longest wavelength used."),
    ("whiten", "Remove amplitude first", "", 0, 0, 0, None, "Off, as Hayashi and Suzuki (2004) do it: strong pairs count more than weak ones in the "
     "CMPCC sum.\nOn: every pair and frequency counts the same. Weak, noisy pairs then count as much as good ones.")]
TWO_ROWS = [
    ("min_spacing", "Smallest pair spacing", "m", 0.05, 5000, 1, 2, "A pair serves wavelengths from a third of its spacing to twice "
     "its spacing.\nShort pairs give the high frequencies and the finest sideways detail."),
    ("tomo_smooth", "Sideways smoothing", "m", 0, 5000, 1, 1, "The tomography removes detail along the line that is narrower than "
     "this.\nToo little lets noise through, too much blurs sideways change.")]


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
    def __init__(self, on_stroke):
        self.box = PickBox()
        self.w = style.plot("Dispersion image", "Frequency (Hz)", "Phase velocity (m/s)", self.box)
        self.box.stroke.connect(on_stroke)
        self.img = pg.ImageItem()
        self.img.setColorMap(style.IMAGE)
        self.limits = [pg.PlotCurveItem(pen=pg.mkPen(style.INK, width=1.5, style=Qt.DashLine), shadowPen=pg.mkPen("w", width=3)) for _ in range(2)]
        # white under black, so that they show on dark and on light colours
        self.errs = [pg.ErrorBarItem(x=np.zeros(1), y=np.zeros(1), height=np.zeros(1), beam=0, pen=pg.mkPen(c, width=w))
                     for c, w in (("w", 3), (style.INK, 1))]
        self.fwd = pg.PlotCurveItem(pen=pg.mkPen("#6a4ce2", width=2), shadowPen=pg.mkPen("w", width=5), connect="finite")
        self.rev = pg.PlotCurveItem(pen=pg.mkPen("#6a4ce2", width=2, style=Qt.DashLine), shadowPen=pg.mkPen("w", width=5), connect="finite")
        self.smooth = pg.PlotCurveItem(pen=pg.mkPen(style.ORANGE, width=3), shadowPen=pg.mkPen("w", width=6), connect="finite")
        self.used = pg.ScatterPlotItem(size=8, pen=pg.mkPen("w", width=1), brush=style.ORANGE)
        self.unused = pg.ScatterPlotItem(size=7, pen=pg.mkPen(style.ORANGE, width=1.5), brush="w")
        self.items = (self.img, *self.limits, *self.errs, self.fwd, self.rev, self.unused, self.used, self.smooth)
        for i in self.items:
            self.w.addItem(i)
            i.setVisible(False)

    def clear(self, text):
        for i in self.items:
            i.setVisible(False)
        self.w.setTitle(text, color=style.INK, size="10pt")

    def show(self, project, pos, show_sides, rescale):
        f, v, c = project.freqs, project.vels, pos.curve
        for i in self.items:
            i.setVisible(True)
        df, dv = f[1] - f[0], v[1] - v[0]
        self.img.setImage(shown(project, c).astype(np.float32), levels=(0, 1))
        self.img.setRect(f[0] - df / 2, v[0] - dv / 2, df * len(f), dv * len(v))
        gap, longest = project.limits(c)
        for item, lam in zip(self.limits, (2 * gap, longest)):
            y = f * lam
            item.setData(f, np.where((y >= v[0]) & (y <= v[-1]), y, np.nan), connect="finite")
        v_in, ok, error, _ = inversion.inputs(project, pos)
        smoothed = project.invert.curve_smoothing > 0
        self.smooth.setVisible(smoothed)
        self.smooth.setData(f, v_in, connect="finite")
        # with smoothing the raw picks step back, but stay visible
        self.used.setSize(6 if smoothed else 8)
        have = np.isfinite(c.pick)
        self.used.setData(f[ok], c.pick[ok])
        self.unused.setData(f[have & ~ok], c.pick[have & ~ok])
        for item in self.errs:
            item.setData(x=f[ok], y=c.pick[ok], height=2 * error[ok])
        for item, y in ((self.fwd, c.forward), (self.rev, c.reverse)):
            item.setVisible(show_sides and y is not None)
            if y is not None:
                item.setData(f, y, connect="finite")
        count = f"{c.count} shots" if project.method == "zone" else f"{c.count} receivers of {c.record}" if project.method == "single" else \
            f"{c.count} {'receiver ' if project.method == 'cwtcc' else ''}pairs from {c.shots} shots"
        self.w.setTitle(f"{TITLES[project.method]} at {pos.x:g} m: {count}{', edited by hand' if c.edited else ''}",
                        color=style.INK, size="10pt")
        if rescale:
            self.w.setRange(xRange=(f[0], f[-1]), yRange=(v[0], v[-1]), padding=0.01)


class DispersionPage(QWidget):
    def __init__(self, state, make_images):
        super().__init__()
        self.state = state
        get = lambda: state.project.image
        self.forms = [Form(get, r) for r in (ZONE_ROWS, CMP_ROWS, TWO_ROWS, IMAGE_ROWS)]
        boxes = []
        self.boxes = boxes
        for title, f in zip(("Moving Zone", "Pairs", "Two-station", "Image"), self.forms):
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
        self.map = MapChoice("dispersion", style.IMAGE, "Viridis")
        self.map.changed.connect(self._colours)
        lay.addWidget(self.map)
        boxes.insert(0, look)

        self.own = boxes[1:4]
        self.input = QComboBox()
        self.input.setToolTip("The records that this position is made from")
        self.input.currentIndexChanged.connect(lambda _: self._gather())
        self.traces = style.plot("", "Position along the line (m)", "Time (s)")
        self.traces.invertY(True)
        self.image = ImagePlot(self._stroke)
        pick = QHBoxLayout()
        pick.addWidget(QLabel("Input"))
        pick.addWidget(self.input, 1)
        pick.addWidget(button("◀", lambda: self._next(-1), tip="Previous record"))
        pick.addWidget(button("▶", lambda: self._next(1), tip="Next record"))
        self.line = None, None      # fingerprint and spectra, kept for the midpoint gather
        row = QHBoxLayout()
        gather_side = QVBoxLayout()
        gather_side.addLayout(pick)
        gather_side.addWidget(self.traces, 1)
        self.where = soft("")
        gather_side.addWidget(self.where)
        row.addLayout(gather_side, 1)
        row.addWidget(self.image.w, 1)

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
        bar.addWidget(button("Restore automatic picks", self._restore, tip="At this position"))
        options = QHBoxLayout()
        self.snap = QCheckBox("Snap to the ridge")
        self.snap.setChecked(True)
        self.show_sides = QCheckBox("Show forward and reverse")
        self.show_sides.setToolTip("Solid = shots on the low side, dashed = shots on the high side")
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
        for w in (self.snap, self.show_sides):
            options.addWidget(w)
        self.show_sides.toggled.connect(lambda: self.draw())
        options.addStretch(1)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Position (m)", "Shots", "Pairs", "Uncertainty (%)",
                                              "Forward/reverse differ (%)", "Edited"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setHighlightSections(False)     # bold titles would not fit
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
                            "spacings, and the zone or section length, or the largest pair spacing."))
        self.tomo = soft("The image shows the pairs centred here. The automatic picks come from tomography with every pair that "
                         "crosses this place, so they can leave the bright ridge where the ground changes sideways.")
        main.addWidget(self.tomo)
        self.ensembles = self._ensemble_panel()
        below = QHBoxLayout()
        below.addWidget(self.ensembles, 1)
        below.addWidget(self.table, 1)
        main.addLayout(below)
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(self.go)
        left.addWidget(side_panel(*boxes), 1)
        lay.addLayout(left)
        lay.addLayout(main, 1)
        state.replaced.connect(self._reload)
        state.settings.connect(self._settings)
        state.geometry.connect(self._moved)
        state.images.connect(self._reload)
        state.method.connect(self._reload)
        state.picks.connect(self._picks)
        state.selected.connect(self._selected)
        self._colours()
        self._reload()

    def _colours(self):
        self.image.img.setColorMap(self.map.map())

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
        self.go.setEnabled(bool(p.shots) and not bad and (p.method != "single" or bool(p.chosen())))

    def _reload(self):
        with QSignalBlocker(self.smoothing), QSignalBlocker(self.blur):
            self.blur.setChecked(self.state.project.smooth_image)
            now = self.state.project.invert.curve_smoothing
            self.smoothing.setCurrentIndex(int(np.argmin([abs(v - now) for _, v in SMOOTHING])))
        zone, single = self.state.project.method == "zone", self.state.project.method == "single"
        self.own[0].setVisible(zone or single)
        self.own[0].setTitle("Ensemble" if single else "Moving Zone")
        self.own[1].setVisible(not zone and not single)
        for form, names in ((self.forms[0], ("zone_length",)), (self.forms[3], CHOSEN)):
            for name in names:
                form.layout().setRowVisible(form.w[name], not single)
        self.ensembles.setVisible(single)
        self.own[2].setVisible(self.state.project.method == "cwtcc")
        self.tomo.setVisible(self.state.project.method == "cwtcc")
        self.show_sides.setVisible(zone or single)
        self.table.setColumnHidden(2, zone)
        self.table.setColumnHidden(4, not zone and not single)
        for k, name in ((1, "Record" if single else "Shots"), (2, "Receivers" if single else "Pairs"),
                        (4, "Sides differ (%)" if single else "Forward/reverse differ (%)")):
            self.table.horizontalHeaderItem(k).setText(name)
        self._list()
        self._settings()
        self._fill_table()
        self._inputs()
        self.draw(rescale=True)

    def _fill_table(self):
        p = self.state.project
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(p.positions))
            for i, (pos, t) in enumerate(zip(p.positions, section.checks(p))):
                c = pos.curve
                cells = [f"{pos.x:g}", c.record or str(c.shots), str(c.count), *("" if np.isnan(v) else f"{v:.1f}" for v in t),
                         "yes" if c.edited else ""]
                for k, v in enumerate(cells):
                    it = QTableWidgetItem(v)
                    it.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(i, k, it)
            if p.positions:
                self.table.setCurrentCell(self.state.position, 0)

    def _selected(self, i):
        with QSignalBlocker(self.table):
            self.table.setCurrentCell(i, 0)
        self._inputs()
        self.draw()

    def _picks(self, _):
        self._fill_table()
        self.draw()

    def draw(self, rescale=False):
        p = self.state.project
        self.image.w.setEnabled(bool(p.positions))
        if p.positions:
            self.image.show(p, p.positions[self.state.position], self.show_sides.isChecked(), rescale)
        else:
            self.image.clear(f"{TITLES[p.method]}: no images yet. " + (
                "Press Make images." if p.method != "single" or p.chosen() else "Add an ensemble first, below the gather."))

    # ---- input ----
    def _inputs(self):
        """List the records behind this position; stay on the same record if it is among them."""
        p, was = self.state.project, self.input.currentData()
        if p.method == "single":
            self._find_row()
            return
        with QSignalBlocker(self.input):
            self.input.clear()
            if p.positions:
                x, made = p.positions[self.state.position].x, ImageSettings(**p.made_with)
                near = {}
                for i, s in enumerate(p.shots):
                    if s.use and s.located and receivers_used(s, x, p.method, made)[0].any():
                        self.input.addItem(f"{s.name}, source at {s.sx:g} m", i)
                        near[self.input.count() - 1] = abs(s.sx - x)
                if p.method != "zone":
                    self.input.addItem("All records, correlated and stacked (CMP gather)", -1)
                k = self.input.findData(was) if was is not None else -1
                self.input.setCurrentIndex(k if k >= 0 else min(near, key=near.get, default=0))
        self._gather()

    def _next(self, step):
        self.input.setCurrentIndex(min(max(self.input.currentIndex() + step, 0), self.input.count() - 1))

    def _gather(self):
        p, i = self.state.project, self.input.currentData()
        self.traces.clear()
        if p.method == "single":
            self._ensemble(i)
            return
        if i is None or not p.positions:
            self.traces.setTitle("Input shot gather", color=style.INK, size="10pt")
            self.where.setText("")
            return
        x, made = p.positions[self.state.position].x, ImageSettings(**p.made_with)
        if i < 0:
            self._midpoint(x, made)
            return
        self.where.setText(f"<span style='color:{style.BLUE}'><b>Blue</b></span>: the 1D profile of this position will be at {x:g} m "
                           "(dashed line, and the trace nearest to it).")
        s = p.shots[i]
        used, pairs = receivers_used(s, x, p.method, made)
        far = np.abs(s.rx - s.sx)[used].max()
        gather.draw(self.traces, s, preprocess.run(s, p.prep, made), made, min(s.times[-1], 1.3 * far / made.vmin + 0.05), used=used, at=x)
        half = {"zone": made.zone_length, "cmpcc": made.bin_width, "cwtcc": made.step}[p.method] / 2
        band = pg.LinearRegionItem((x - half, x + half), movable=False, brush=(37, 125, 224, 26), pen=pg.mkPen(None))
        band.setZValue(-5)
        self.traces.addItem(band, ignoreBounds=True)
        what = f"{int(used.sum())} receivers in the zone" if p.method == "zone" else \
            f"{pairs} pairs {'around the midpoint' if p.method == 'cmpcc' else 'across this position'}"
        self.traces.setTitle(f"Input: {s.name}, {what}", color=style.INK, size="10pt")

    def _midpoint(self, x, made):
        p = self.state.project
        now = p.current_images_key(), tuple(p.made_with.values())
        if self.line[0] != now:
            self.line = now, lines.build(dataclasses.replace(p, image=made))
        sp, t, d = imaging.cmp_gather(self.line[1], x, made)
        gap = float(np.median(np.diff(sp))) if len(sp) > 1 else 1.0
        self.where.setText(f"The 1D profile will be at the midpoint, {x:g} m. Choose a record above to see it on the line.")
        self.traces.setLabel("bottom", "Spacing of the pair (m)")
        gather.wiggles(self.traces, sp, t, gather.scaled(d) * 0.75, gap, style.INK)
        self.traces.setTitle(f"Input: correlations stacked by spacing, midpoint {x:g} m", color=style.INK, size="10pt")
        self.traces.setYRange(t[0], t[-1], padding=0.01)
        self.traces.setXRange(sp[0] - gap, sp[-1] + gap, padding=0.01)

    # ---- One Ensemble: which records, and which section of each ----
    def _ensemble_panel(self):
        self.row, self.draft = -1, None     # selected row of the list, and the ensemble on show
        self.list = Table(0, 4)
        self.list.setHorizontalHeaderLabels(["Ensemble", "From (m)", "To (m)", "Profile at (m)"])
        self.list.horizontalHeaderItem(3).setToolTip("Empty the cell to go back to the middle of the receivers used")
        self.list.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.list.verticalHeader().hide()
        self.list.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.list.currentCellChanged.connect(lambda r, _, old, __: r != old and self._row(r))
        self.list.itemChanged.connect(self._typed)
        self.list.pasted.connect(self._pasted)
        keys = QHBoxLayout()
        keys.addWidget(button("Add this section", self._add, main=True, tip="One curve and one Vs profile from the shaded traces"))
        keys.addWidget(button("Add every record", self._add_all, tip="One profile per record, from all traces on the longest side of the shot"))
        keys.addWidget(button("Remove", self._remove, tip="Take the selected ensemble off the list. The record stays."))
        keys.addStretch(1)
        out = QWidget()
        lay = QVBoxLayout(out)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(keys)
        lay.addWidget(self.list)
        out.setFixedHeight(190)
        return out

    def _list(self):
        """Fill the list and the records to choose from. Ensembles of records that were removed are dropped."""
        p = self.state.project
        if p.method != "single":
            return
        here = {id(s): i for i, s in enumerate(p.shots)}
        p.ensembles = [e for e in p.ensembles if id(e.shot) in here]
        self.row = min(self.row, len(p.ensembles) - 1)
        with QSignalBlocker(self.list), QSignalBlocker(self.input):
            was = self.draft.shot if self.draft else None
            self.input.clear()
            for i, s in enumerate(p.shots):
                if s.use and s.located:
                    self.input.addItem(f"{s.name}, source at {s.sx:g} m", i)
            k = self.input.findData(here.get(id(was), -1))
            self.input.setCurrentIndex(max(k, 0) if self.input.count() else -1)
            self.list.setRowCount(len(p.ensembles))
            usable = {id(e) for e in p.chosen()}
            for r, e in enumerate(p.ensembles):
                cells = [e.shot.name + ("" if id(e) in usable else " (not in use)"), *(f"{v:.10g}" for v in (*e.span(), e.x))]
                for c, text in enumerate(cells):
                    it = QTableWidgetItem("" if text == "nan" else text)
                    it.setTextAlignment(Qt.AlignCenter)
                    if c == 0:
                        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                    self.list.setItem(r, c, it)
            self.list.setCurrentCell(self.row, 0)

    def _moved(self):
        """Positions, dead traces or the records in use changed."""
        self._list()
        if self.state.project.method == "single":
            self._gather()
        self._stale()

    def _changed(self):
        self._list()
        self._gather()
        self.state.settings.emit()
        if not self.state.project.positions:
            self.draw()

    def _find_row(self):
        """Select the ensemble behind the position on show, if it is still on the list."""
        p = self.state.project
        if p.positions:
            c = p.positions[self.state.position].curve
            self.row = next((r for r, e in enumerate(p.ensembles) if (e.shot.name, *e.span()) == (c.record, c.lo, c.hi)), self.row)
        self._list()
        self._row(self.row)

    def _row(self, r):
        """Show the ensemble of one row, and its result if there is one."""
        p, self.row = self.state.project, r
        if 0 <= r < len(p.ensembles):
            e = p.ensembles[r]
            with QSignalBlocker(self.input):
                k = self.input.findData(next(i for i, s in enumerate(p.shots) if s is e.shot))
                self.input.setCurrentIndex(k)
            i = next((i for i, q in enumerate(p.positions) if (q.curve.record, q.curve.lo, q.curve.hi) == (e.shot.name, *e.span())), None)
            if i is not None and i != self.state.position:
                self.state.select(i)        # comes back here with the same row
                return
        self._gather()

    def _ensemble(self, i):
        """The gather with the section to use, which can be dragged."""
        p = self.state.project
        if i is None:
            self.traces.setTitle("Input shot gather", color=style.INK, size="10pt")
            self.where.setText("No record with a complete geometry is in use." if p.shots else "")
            return
        s = p.shots[i]
        if 0 <= self.row < len(p.ensembles) and p.ensembles[self.row].shot is s:
            e = p.ensembles[self.row]
        else:                               # a record that is only looked at: its section is not on the list yet
            if self.row >= 0:
                self.row = -1
                with QSignalBlocker(self.list):
                    self.list.setCurrentCell(-1, -1)
                    self.list.clearSelection()
            e = self.draft if self.draft and self.draft.shot is s and not any(self.draft is q for q in p.ensembles) else Ensemble(s)
        self.draft, used = e, e.traces()
        far = np.abs(s.rx - s.sx)[used].max(initial=1.0)
        gather.draw(self.traces, s, preprocess.run(s, p.prep, p.image), p.image, min(s.times[-1], 1.3 * far / p.image.vmin + 0.05), used=used, at=e.x)
        lo, hi = (v if np.isfinite(v) else w for v, w in zip(e.span(), (s.rx.min(), s.rx.max())))
        band = pg.LinearRegionItem((lo, hi), brush=(37, 125, 224, 26), hoverBrush=(37, 125, 224, 50),
                                   pen=pg.mkPen(style.BLUE, width=2), hoverPen=pg.mkPen(style.ORANGE, width=3))
        band.setZValue(5)
        self.traces.addItem(band, ignoreBounds=True)
        band.sigRegionChanged.connect(lambda b: self._tell(Ensemble(s, *b.getRegion(), e.at)))
        band.sigRegionChangeFinished.connect(lambda b: self._dragged(e, *b.getRegion()))
        self.band = band
        self._tell(e)

    def _tell(self, e):
        """What the section on show would give."""
        s, used = e.shot, e.traces()
        self.traces.setTitle(f"Input: {s.name}, {int(used.sum())} receivers in the section", color=style.INK, size="10pt")
        bad = e.problem(self.state.project.image.min_receivers)
        if bad:
            self.where.setText(f"<b>{bad}</b>")
            return
        off, gap = (s.rx - s.sx)[used], np.median(np.diff(np.sort(s.rx[used])))
        text = (f"Drag the edges of the shaded section. <span style='color:{style.BLUE}'><b>Blue</b></span>: the 1D profile will be at {e.x:g} m. "
                f"Deepest possible result about {e.reach / 2:.1f} m.")
        near = np.abs(off).min()
        if off.min() < 0 < off.max():
            text += " The source is inside the section: both sides are added up as if the ground were the same."
        elif near < 3 * gap - 1e-6:
            text += f" The nearest receiver is {near:g} m from the source; 3 to 5 receiver spacings are advised."
        self.where.setText(text)

    def _dragged(self, e, lo, hi):
        # back on the longest side means the default, so that it follows a later change of the geometry
        same = np.array_equal(Ensemble(e.shot, lo, hi).traces(), Ensemble(e.shot).traces())
        e.lo, e.hi = (None, None) if same else (lo, hi)
        if any(e is q for q in self.state.project.ensembles):
            QTimer.singleShot(0, self._changed)     # the redraw replaces the band, so Qt must be done with it
        else:
            QTimer.singleShot(0, self._gather)

    def _add(self):
        p, e = self.state.project, self.draft
        if e is not None and self.input.currentData() is not None:
            p.ensembles.append(Ensemble(e.shot, e.lo, e.hi, e.at))
            self.row = len(p.ensembles) - 1
            self._changed()

    def _add_all(self):
        p = self.state.project
        have = {id(e.shot) for e in p.ensembles if e.lo is None and e.hi is None}
        new = [Ensemble(s) for s in p.active() if id(s) not in have]
        if new:
            p.ensembles += new
            self.row = len(p.ensembles) - len(new)
            self._changed()

    def _remove(self):
        p, rows = self.state.project, {q.row() for q in self.list.selectedIndexes()}
        if rows:
            p.ensembles = [e for r, e in enumerate(p.ensembles) if r not in rows]
            self.row = min(min(rows), len(p.ensembles) - 1)
            self._changed()

    def _put(self, r, c, text):
        v = to_number(text)
        if c in (1, 2, 3) and (v is not None or not text.strip()):
            e = self.state.project.ensembles[r]
            if c < 3 and v is not None and e.lo is None and e.hi is None:
                e.lo, e.hi = e.span()               # one end is typed, so the other stays where it is
            setattr(e, (None, "lo", "hi", "at")[c], v)

    def _typed(self, item):
        self._put(item.row(), item.column(), item.text())
        self.row = item.row()
        QTimer.singleShot(0, self._changed)         # the refresh replaces the item being edited

    def _pasted(self, row, col, rows):
        for i, cells in enumerate(rows[:len(self.state.project.ensembles) - row]):
            for j, text in enumerate(cells):
                self._put(row + i, col + j, text)
        self._changed()

    # ---- picking ----
    def _tool(self, k):
        self.image.box.editing = k != 3

    def _stroke(self, a, b, end):
        p = self.state.project
        if not p.positions:
            return
        c, f, v, tool = p.positions[self.state.position].curve, p.freqs, p.vels, self.tools.checkedId()
        if tool == 2:
            if end:
                k = int(np.abs(f - b.x()).argmin())
                if v[0] <= b.y() <= v[-1]:
                    c.pick = methods.pick(shown(p, c), f, v, shortest=2 * p.limits(c)[0], start=(k, b.y()))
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
            c = p.positions[self.state.position].curve
            c.pick = c.auto.copy()
            self.state.picks.emit(self.state.position)
