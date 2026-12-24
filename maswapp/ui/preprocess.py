"""Page 2: preprocessing. Traces, records, filters and mute, with the record and its spectrum before and after."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget,
                               QMessageBox, QRadioButton, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from ..core import geometry, preprocess
from ..core.line import suspect_traces
from ..core.project import Preprocess
from . import gather, style
from .common import Form, button, notice, number, side_panel, soft

KINDS = [("off", "Off"), ("low", "Low pass"), ("high", "High pass"), ("band", "Band pass"), ("reject", "Band reject")]
WAVES = [("sym", "Symlet"), ("db", "Daubechies"), ("coif", "Coiflet")]


def group(title, *widgets):
    box = QGroupBox(title)
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        lay.addWidget(w)
    return box


class PreprocessPage(QWidget):
    def __init__(self, state):
        super().__init__()
        self.state = state
        self.traces = (np.empty((0, 0)),) * 2     # shown record before and after processing
        self.channel = 0                          # trace clicked for its spectrum
        self.list = QListWidget()
        self.list.setFixedWidth(180)
        self.list.currentRowChanged.connect(lambda r: r >= 0 and state.select_shot(r))
        self.plot = style.plot("", "Position along the line (m)", "Time (s)")
        self.plot.invertY(True)
        self.plot.scene().sigMouseClicked.connect(self._click)
        self.said = soft("")
        self.warn = notice()

        middle = QSplitter(Qt.Vertical)
        middle.addWidget(self.plot)
        middle.addWidget(self._spectrum())
        middle.setSizes([600, 230])
        centre = QVBoxLayout()
        centre.addLayout(self._display())
        centre.addWidget(middle, 1)
        centre.addWidget(self.warn)
        side = QTabWidget()
        side.setFixedWidth(312)
        for title, part in (("Traces", self._trace_tools()), ("Filters", self._filter_tools()), ("Mute", self._mute_tools())):
            side.addTab(part, title)
        right = QVBoxLayout()
        right.addWidget(side, 1)
        right.addWidget(self.said)
        lay = QHBoxLayout(self)
        lay.addWidget(self.list)
        lay.addLayout(centre, 1)
        lay.addLayout(right)

        self.later = QTimer(self, singleShot=True, interval=150)
        self.later.timeout.connect(self._draw_spectrum)
        self.plot.getViewBox().sigRangeChanged.connect(lambda *_: self.of.currentIndex() == 2 and self.later.start())
        state.replaced.connect(self._reload)
        state.geometry.connect(self._fill_list)
        state.geometry.connect(self._load_record)
        state.geometry.connect(self.draw)
        state.settings.connect(self._settings)
        state.shot.connect(self._show)

    # ---- layout ----
    def _display(self):
        self.view = QComboBox()
        self.view.addItems(["Processed", "Original"])
        self.kind = QComboBox()
        self.kind.addItems(["Wiggle", "Density"])
        self.scale = QComboBox()
        self.scale.addItems(["Each trace", "Whole record"])
        self.gain = number(1.5, 0.1, 50, 0.5, decimals=1)
        self.tmax = number(0.8, 0.02, 60, 0.1, "s")
        row = QHBoxLayout()
        for text, w in (("Show", self.view), ("Style", self.kind), ("Scaled to", self.scale), ("Gain", self.gain), ("Up to", self.tmax)):
            row.addWidget(QLabel(text))
            row.addWidget(w)
            (w.currentIndexChanged if isinstance(w, QComboBox) else w.valueChanged).connect(self.draw)
        row.addStretch(1)
        return row

    def _spectrum(self):
        self.spec = style.plot("", "Frequency (Hz)", "Amplitude")
        self.spec.addLegend(offset=(-8, 8), labelTextColor=style.INK, brush=(255, 255, 255, 200))
        self.spec.setMouseEnabled(x=True, y=False)
        curve = lambda c, w, name, line=Qt.SolidLine: self.spec.plot([], [], pen=pg.mkPen(c, width=w, style=line), name=name)
        self.before = curve("#9a9a9a", 1.5, "Original")
        self.after = curve(style.BLUE, 2, "Processed")
        self.shape = curve(style.ORANGE, 1.5, "Frequency filter", Qt.DashLine)
        self.band = pg.LinearRegionItem((0, 1), movable=False, brush=(37, 125, 224, 18), pen=pg.mkPen(None))
        self.band.setZValue(-5)
        self.spec.addItem(self.band, ignoreBounds=True)
        self.corners = {}
        for name in ("f_low", "f_high"):
            c = self.corners[name] = pg.InfiniteLine(0, movable=True, pen=pg.mkPen(style.ORANGE, width=2),
                                                     hoverPen=pg.mkPen(style.ORANGE, width=4))
            c.sigPositionChangeFinished.connect(lambda line, n=name: self._corner(n, line.value()))
            self.spec.addItem(c, ignoreBounds=True)
        self.of = QComboBox()
        self.of.addItems(["All live traces", "The clicked trace", "The part in view"])
        self.of.currentIndexChanged.connect(self._draw_spectrum)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("<b>Spectrum</b> of"))
        row.addWidget(self.of)
        row.addWidget(soft("Shaded: the band of the dispersion images. Drag the orange lines to set the filter."), 1)
        v.addLayout(row)
        v.addWidget(self.spec, 1)
        return box

    def _trace_tools(self):
        self.mode = QButtonGroup(self)
        modes = []
        for k, t in enumerate(("mark it dead or live", "reverse its polarity", "see its spectrum")):
            modes.append(QRadioButton(t))
            self.mode.addButton(modes[-1], k)
        modes[0].setChecked(True)
        click = group("Click a trace to", *modes,
                      button("Find bad traces in all records", self._find,
                             tip="Marks traces that look unlike their neighbours. Review the result."),
                      button("Clear dead marks in this record", self._clear))

        self.other = QComboBox()
        self.other.setToolTip("Records with the same receivers and sampling. The chosen one is drawn in blue.")
        self.other.setMinimumContentsLength(12)
        self.other.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.other.currentIndexChanged.connect(self.draw)
        self.lag = number(0, -5000, 5000, 1, "ms", 2)
        self.lag.valueChanged.connect(self.draw)
        self.alike = soft("")
        form = QWidget()
        f = QFormLayout(form)
        f.setContentsMargins(0, 0, 0, 0)
        f.addRow("Compare with", self.other)
        f.addRow("Shift it by", self.lag)
        pair = QWidget()
        h = QHBoxLayout(pair)
        h.setContentsMargins(0, 0, 0, 0)
        self.plus = button("Stack", lambda: self._join(1), tip="Adds the two records. They need the same source position.")
        self.minus = button("Subtract", lambda: self._join(-1), tip="For two shots of opposite polarity at the same source position")
        h.addWidget(self.plus)
        h.addWidget(self.minus)
        two = group("Two records", form, self.alike, pair)

        line = group("All records",
                     button("Stack repeat records", self._stack,
                            tip="Adds up records with the same source and spread. The originals stay, switched off."),
                     button("Combine spreads of one source", self._combine,
                            tip="Joins records with the same source position and different receivers. Only sound when the source and "
                                "the trigger repeat well: a time difference between the hits becomes a false phase."),
                     button("Sort by source position", lambda: self._sort(lambda s: (np.nan_to_num(s.sx, nan=1e12), s.name))),
                     button("Sort by name", lambda: self._sort(lambda s: s.name)),
                     button("Remove this record…", self._remove))

        self.shift = number(0, -10000, 10000, 1, "ms", 3)
        self.rate = number(1, 0.001, 1000, 0.1, "ms", 4)
        times = QWidget()
        t = QFormLayout(times)
        t.setContentsMargins(0, 0, 0, 0)
        t.addRow("Trigger correction", self.shift)
        t.addRow("Sample interval", self.rate)
        self.shift.setToolTip("Added to every time. Positive for a trigger that started late.")
        self.rate.setToolTip("Change it only when the file header is wrong")
        both = QWidget()
        h = QHBoxLayout(both)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(button("This record", lambda: self._time(False)))
        h.addWidget(button("All records", lambda: self._time(True)))
        return side_panel(click, two, line, group("Set the timing of", times, both), width=304)

    def _filter_tools(self):
        prep = lambda: self.state.project.prep
        self.forms = [Form(prep, rows) for rows in (
            [("average", "Remove the average in a window", "", 0, 0, 0, None, "Removes slow drift"),
             ("average_window", "Window", "s", 0.002, 10, 0.05, 3, "Longer than the longest period you need")],
            [("kind", "Filter", "", 0, 0, 0, KINDS, ""),
             ("f_low", "Lower frequency", "Hz", 0.1, 5000, 1, 1, "Used by high pass, band pass and band reject"),
             ("f_high", "Upper frequency", "Hz", 0.1, 5000, 1, 1, "Used by low pass, band pass and band reject"),
             ("slope", "Roll-off", "octaves", 0.02, 3, 0.1, 2, "Width of the fade outside the corners")],
            [("wavelet", "Remove noise with wavelets", "", 0, 0, 0, None, ""),
             ("family", "Wavelet", "", 0, 0, 0, WAVES, ""),
             ("order", "Order", "", 2, 10, 1, 0, "Higher is smoother and longer"),
             ("level", "Levels", "", 1, 8, 1, 0, "How far down in frequency noise is removed. Each level halves the frequency."),
             ("strength", "Strength", "", 0, 3, 0.1, 2, "Threshold; 1 is the usual universal threshold")],
            [("fk", "Keep a range of velocities", "", 0, 0, 0, None, "Removes waves outside the range and waves that travel towards the source"),
             ("fk_slow", "Slowest", "m/s", 5, 5000, 10, 0, "Keep it below the slowest phase velocity"),
             ("fk_fast", "Fastest", "m/s", 10, 9000, 50, 0, "Keep it above the fastest phase velocity")],
            [("agc", "Even out amplitudes in time (AGC)", "", 0, 0, 0, None,
              "Also lifts noise, so it seldom improves the images. In CMPCC it also changes how much each pair counts."),
             ("agc_window", "Window", "s", 0.002, 10, 0.05, 3, "")])]
        for f in self.forms:
            f.changed.connect(self.state.settings.emit)
        self.filtered = QCheckBox("Filter this record")
        self.filtered.setToolTip("Untick to leave this record as recorded")
        self.filtered.toggled.connect(self._filtered)
        titles = ("1  Average", "2  Frequency", "3  Wavelet", "4  F-K", "5  Gain")
        return side_panel(soft("Used on every record, in this order. The records keep their original data."),
                          *(group(t, f) for t, f in zip(titles, self.forms)), self.filtered,
                          button("Turn all filters off", self._off), width=304)

    def _mute_tools(self):
        self.mute = Form(lambda: self.state.project.image, [
            ("mute", "Keep only the surface-wave cone", "", 0, 0, 0, None, "Used in every record"),
            ("mute_fast", "Fastest", "m/s", 10, 9000, 50, 0, "Earlier arrivals are removed"),
            ("mute_slow", "Slowest", "m/s", 5, 5000, 10, 0, "Later arrivals are removed"),
            ("mute_pad", "Extra time", "s", 0, 5, 0.01, 3, "Kept on both sides of the cone. Half of it is the faded edge.")])
        self.mute.changed.connect(self.state.settings.emit)
        self.hand = QCheckBox("Draw the mute of this record")
        self.hand.toggled.connect(self._hand)
        return side_panel(group("Every record, by velocity", self.mute),
                          group("This record, by hand", self.hand,
                                soft("Drag the points of the two green lines; click a line to add a point. What lies between the "
                                     "lines is kept. They replace the velocity mute in this record.")), width=304)

    # ---- keeping in step ----
    def _shot(self):
        shots = self.state.project.shots
        return shots[self.state.current_shot] if shots else None

    def _reload(self):
        self.said.setText("")
        self._load_forms()
        shots = self.state.project.shots
        if shots:
            with QSignalBlocker(self.tmax):
                self.tmax.setValue(min(shots[0].times[-1], 1.0))
        self._fill_list()
        self._load_record()
        self.draw()

    def _load_forms(self):
        for f in (self.mute, *self.forms):
            f.load()

    def _settings(self):
        self._load_forms()
        self.draw()

    def _fill_list(self):
        with QSignalBlocker(self.list):
            self.list.clear()
            for s in self.state.project.shots:
                n = int(s.dead.sum())
                self.list.addItem(s.name + (f"  ({n} dead)" if n else "") + ("" if s.use else "  (off)"))
            self.list.setCurrentRow(self.state.current_shot)

    def _load_record(self):
        """Fields that belong to the shown record."""
        s = self._shot()
        with QSignalBlocker(self.other):
            kept = self.other.currentText()
            self.other.clear()
            self.other.addItem("None", None)
            same = [o for o in self.state.project.shots if s is not None and geometry.comparable(s, o)]
            for o in sorted(same, key=lambda o: abs(o.sx - s.sx)):
                self.other.addItem(f"{o.name}{' (same source)' if abs(o.sx - s.sx) < 1e-3 else ''}", o)
            self.other.setCurrentIndex(max(self.other.findText(kept), 0))
        if s is None:
            return
        for w, v in ((self.shift, 1e3 * s.shift), (self.rate, 1e3 * s.dt)):
            w.setValue(v)
        for w, v in ((self.filtered, s.filtered), (self.hand, s.top is not None)):
            with QSignalBlocker(w):
                w.setChecked(v)
        self.hand.setEnabled(s.located)

    def _show(self, i):
        with QSignalBlocker(self.list):
            self.list.setCurrentRow(i)
        self._load_record()
        self.draw()

    def showEvent(self, e):
        super().showEvent(e)
        self.draw()

    # ---- drawing ----
    def draw(self, *_):
        s, p = self._shot(), self.state.project
        if not self.isVisible():
            return
        if s is None:
            self.plot.clear()
            self.warn.hide()
            for c in (self.before, self.after, self.shape):
                c.setData([], [])
            return
        bad = p.prep.problems()
        raw = s.signal()
        done = raw if bad else preprocess.run(s, p.prep, p.image)
        self.traces = raw, done
        original = self.view.currentIndex() == 1
        o = self.other.currentData()
        over = None if o is None else geometry.moved(o, s, self.lag.value() / 1e3)
        # two records are compared as recorded, which is also what stacking uses
        gather.draw(self.plot, s, raw if original or o is not None else done, None if original else p.image, self.tmax.value(),
                    self.gain.value(), self.kind.currentIndex() == 1, whole=self.scale.currentIndex() == 1, over=over)
        if s.top is not None and s.located and not original:
            self._handles(s)
        where = f"source at {s.sx:g} m" if np.isfinite(s.sx) else "source has no position"
        self.plot.setTitle(f"{s.name}: {where}, {int((~s.dead).sum())} live of {len(s.dead)} channels", color=style.INK, size="10pt")
        self.alike.setText("" if o is None else f"Correlation {geometry.similarity(s, o, self.lag.value() / 1e3):.3f}. Shown as recorded.")
        for b in (self.plus, self.minus):
            b.setEnabled(o is not None and abs(o.sx - s.sx) < 1e-3)
        text = bad or preprocess.notes(p)
        self.warn.setText("\n".join(text))
        self.warn.setVisible(bool(text))
        self._draw_spectrum()

    def _handles(self, s):
        for name in ("top", "bottom"):
            roi = pg.PolyLineROI(getattr(s, name).tolist(), closed=False, movable=False, pen=pg.mkPen(style.AQUA, width=2),
                                 handlePen=pg.mkPen(style.AQUA, width=3), hoverPen=pg.mkPen(style.AQUA, width=4))
            roi.sigRegionChangeFinished.connect(lambda r, n=name: self._dragged(s, n, r))
            self.plot.addItem(roi, ignoreBounds=True)

    def _dragged(self, s, name, roi):
        at = np.array([(q.x() + roi.pos().x(), q.y() + roi.pos().y()) for _, q in roi.getLocalHandlePositions()])
        if len(at) < 2:
            return
        setattr(s, name, at[np.argsort(at[:, 0], kind="stable")])
        # after the mouse event, because drawing replaces the line that sent it
        QTimer.singleShot(0, self.state.geometry.emit)

    def _draw_spectrum(self, *_):
        s, p = self._shot(), self.state.project
        if s is None or not self.isVisible() or len(self.traces[0]) != len(s.data):
            return
        rows, cols = ~s.dead, slice(None)
        if self.of.currentIndex() == 1:
            rows = np.arange(len(s.dead)) == min(self.channel, len(s.dead) - 1)
        elif self.of.currentIndex() == 2:
            (x0, x1), (t0, t1) = self.plot.viewRange()
            x = gather.positions(s)[0]
            rows = rows & (x >= x0) & (x <= x1)
            a, b = np.searchsorted(s.times, (min(t0, t1), max(t0, t1)))
            cols = slice(a, b)
        parts = [d[rows][:, cols] for d in self.traces]
        if parts[0].size == 0:
            for c in (self.before, self.after):
                c.setData([], [])
            return
        for d, c in zip(parts, (self.before, self.after)):      # each to its own peak: AGC changes the scale
            f, a = preprocess.spectrum(d, s.dt)
            c.setData(f, a / max(a.max(), 1e-30))
        q, on = p.prep, p.prep.kind
        self.shape.setData(f[1:], preprocess.response(f[1:], q) if on != "off" and not q.problems() else np.full(len(f) - 1, np.nan))
        for name, c in self.corners.items():
            c.setVisible(on in ("band", "reject", "high" if name == "f_low" else "low"))
            with QSignalBlocker(c):
                c.setValue(getattr(q, name))
        self.band.setRegion((p.image.fmin, p.image.fmax))
        self.spec.setXRange(0, min(f[-1], max(2.5 * p.image.fmax, 1.2 * q.f_high if on != "off" else 0)), padding=0)
        self.spec.setYRange(0, 1.05, padding=0)

    # ---- actions ----
    def _corner(self, name, value):
        setattr(self.state.project.prep, name, round(max(float(value), 0.1), 1))
        QTimer.singleShot(0, self.state.settings.emit)

    def _click(self, e):
        s = self._shot()
        if s is None or e.button() != Qt.LeftButton:
            return
        at = self.plot.getViewBox().mapSceneToView(e.scenePos()).x()
        x, _ = gather.positions(s)
        k = int(np.abs(x - at).argmin())
        if abs(x[k] - at) > np.median(np.diff(np.sort(x))):
            return
        if self.mode.checkedId() == 2:
            self.channel = k
            self.of.setCurrentIndex(1)
            self._draw_spectrum()
            self.said.setText(f"Spectrum of channel {k + 1} at {x[k]:g} m.")
            return
        mark = s.dead if self.mode.checkedId() == 0 else s.flip
        mark[k] = ~mark[k]
        self.state.geometry.emit()

    def _find(self):
        n = 0
        for s in self.state.project.shots:
            if s.use:
                new = suspect_traces(s.data) & ~s.dead
                s.dead |= new
                n += int(new.sum())
        self.state.geometry.emit()
        self.said.setText(f"{n} traces marked dead." if n else "No further bad traces found.")

    def _clear(self):
        if self._shot():
            self._shot().dead[:] = False
            self.state.geometry.emit()

    def _stack(self):
        n = geometry.stack_repeats(self.state.project)
        if n:
            self.state.geometry.emit()
        self.said.setText(f"{n} stacks made; their originals are switched off." if n else "No repeat records found.")

    def _combine(self):
        n = geometry.combine_spreads(self.state.project)
        if n:
            self.state.geometry.emit()
        self.said.setText(f"{n} records made; their originals are switched off." if n
                          else "No two records share a source position with different receivers.")

    def _join(self, sign):
        s, o = self._shot(), self.other.currentData()
        new = geometry.add(self.state.project, s, o, self.lag.value() / 1e3, sign)
        self.state.current_shot = next(i for i, q in enumerate(self.state.project.shots) if q is new)
        with QSignalBlocker(self.other):
            self.other.setCurrentIndex(0)
        with QSignalBlocker(self.lag):
            self.lag.setValue(0)
        self.state.geometry.emit()
        self.said.setText(f"{new.name} made; the two originals are switched off.")

    def _sort(self, key):
        shots, now = self.state.project.shots, self._shot()
        if now is None:
            return
        shots.sort(key=key)
        self.state.current_shot = next(i for i, q in enumerate(shots) if q is now)
        self.state.geometry.emit()

    def _remove(self):
        s, shots = self._shot(), self.state.project.shots
        if s is None or QMessageBox.question(self, "SWDash", f"Remove {s.name} from the project? The file on disk stays.") != QMessageBox.Yes:
            return
        del shots[self.state.current_shot]
        self.state.current_shot = max(min(self.state.current_shot, len(shots) - 1), 0)
        self.state.geometry.emit()

    def _time(self, everywhere):
        if self._shot() is None:
            return
        shift, dt = self.shift.value() / 1e3, self.rate.value() / 1e3
        for s in self.state.project.shots if everywhere else [self._shot()]:
            s.shift = shift
            if abs(1e3 * s.dt - self.rate.value()) > 6e-5:      # a rounded display must not change the record
                s.dt = dt
        self.state.geometry.emit()
        self.said.setText("Timing set in every record." if everywhere else "Timing set in this record.")

    def _filtered(self, on):
        if self._shot():
            self._shot().filtered = on
            self.state.geometry.emit()

    def _off(self):
        self.state.project.prep = Preprocess()
        self.state.settings.emit()

    def _hand(self, on):
        s = self._shot()
        if s is None:
            return
        if on:
            preprocess.draw_by_hand(s, self.state.project.image)
        else:
            s.top = s.bottom = None
        self.state.geometry.emit()
