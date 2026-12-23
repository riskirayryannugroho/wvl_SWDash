"""Page 2: shot gathers, dead and reversed traces, mute."""
import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QListWidget, QRadioButton, QVBoxLayout, QWidget)

from ..core import geometry
from ..core.line import suspect_traces
from . import gather, style
from .common import Form, button, number, side_panel, soft


class RecordsPage(QWidget):
    def __init__(self, state):
        super().__init__()
        self.state = state
        self.list = QListWidget()
        self.list.setFixedWidth(190)
        self.list.currentRowChanged.connect(lambda r: r >= 0 and state.select_shot(r))
        self.plot = style.plot("", "Position along the line (m)", "Time (s)")
        self.plot.invertY(True)
        self.plot.scene().sigMouseClicked.connect(self._click)

        self.mode = QButtonGroup(self)
        edit = QGroupBox("Click a trace to")
        e = QVBoxLayout(edit)
        e.setContentsMargins(0, 0, 0, 0)
        for k, t in enumerate(("mark it dead or live", "reverse its polarity")):
            b = QRadioButton(t)
            self.mode.addButton(b, k)
            e.addWidget(b)
        self.mode.button(0).setChecked(True)
        e.addWidget(button("Find bad traces in all records", self._find,
                           tip="Marks traces that look unlike their neighbours. Review the result."))
        e.addWidget(button("Clear dead marks in this record", self._clear))
        e.addWidget(button("Stack repeat records", self._stack,
                           tip="Adds up records with the same source and spread. The originals stay, switched off."))
        self.said = soft("")
        e.addWidget(self.said)

        show = QGroupBox("Display")
        d = QFormLayout(show)
        d.setContentsMargins(0, 0, 0, 0)
        self.kind = QComboBox()
        self.kind.addItems(["Wiggle", "Density"])
        self.gain = number(1.5, 0.1, 50, 0.5, decimals=1)
        self.tmax = number(0.8, 0.02, 60, 0.1, "s")
        self.filter = QCheckBox("Band-pass")
        self.lo, self.hi = number(5, 0.5, 5000, 1, "Hz", 1), number(60, 1, 5000, 5, "Hz", 1)
        for a, w in (("Style", self.kind), ("Gain", self.gain), ("Show up to", self.tmax)):
            d.addRow(a, w)
        d.addRow(self.filter)
        d.addRow("From", self.lo)
        d.addRow("To", self.hi)
        d.addRow(soft("Each trace is scaled to its own peak. The band-pass changes the display only: "
                      "the processing treats every frequency on its own."))
        self.kind.currentIndexChanged.connect(self.draw)
        for w in (self.gain, self.tmax, self.lo, self.hi):
            w.valueChanged.connect(self.draw)
        self.filter.toggled.connect(self.draw)

        mute = QGroupBox("Mute")
        m = QVBoxLayout(mute)
        m.setContentsMargins(0, 0, 0, 0)
        self.mute = Form(lambda: state.project.image, [
            ("mute", "Keep only the surface-wave cone", "", 0, 0, 0, None, "Used in every record"),
            ("mute_fast", "Fastest", "m/s", 10, 9000, 50, 0, "Earlier arrivals are removed"),
            ("mute_slow", "Slowest", "m/s", 5, 5000, 10, 0, "Later arrivals are removed"),
            ("mute_pad", "Extra time", "s", 0, 5, 0.01, 3, "Kept on both sides of the cone")])
        self.mute.changed.connect(state.settings.emit)
        m.addWidget(self.mute)

        lay = QHBoxLayout(self)
        lay.addWidget(self.list)
        lay.addWidget(self.plot, 1)
        lay.addWidget(side_panel(edit, mute, show))
        state.replaced.connect(self._reload)
        state.geometry.connect(self._fill_list)
        state.geometry.connect(self.draw)
        state.settings.connect(self._settings)
        state.shot.connect(self._show)

    def _reload(self):
        self.said.setText("")
        self.mute.load()
        shots = self.state.project.shots
        if shots:
            with QSignalBlocker(self.tmax):
                self.tmax.setValue(min(shots[0].times[-1], 1.0))
        self._fill_list()
        self.draw()

    def _settings(self):
        self.mute.load()
        self.draw()

    def _fill_list(self):
        with QSignalBlocker(self.list):
            self.list.clear()
            for s in self.state.project.shots:
                n = int(s.dead.sum())
                self.list.addItem(s.name + (f"  ({n} dead)" if n else "") + ("" if s.use else "  (off)"))
            self.list.setCurrentRow(self.state.current_shot)

    def _show(self, i):
        with QSignalBlocker(self.list):
            self.list.setCurrentRow(i)
        self.draw()

    def _shot(self):
        shots = self.state.project.shots
        return shots[self.state.current_shot] if shots else None

    def draw(self, *_):
        s = self._shot()
        if s is None or not self.isVisible():
            self.plot.clear()
            return
        band = (self.lo.value(), self.hi.value()) if self.filter.isChecked() else None
        gather.draw(self.plot, s, self.state.project.image, self.tmax.value(), self.gain.value(), band,
                    density=self.kind.currentIndex() == 1)
        where = f"source at {s.sx:g} m" if np.isfinite(s.sx) else "source has no position"
        self.plot.setTitle(f"{s.name}: {where}, {int((~s.dead).sum())} live of {len(s.dead)} channels", color=style.INK, size="10pt")

    def showEvent(self, e):
        super().showEvent(e)
        self.draw()

    def _click(self, e):
        s = self._shot()
        if s is None or e.button() != Qt.LeftButton:
            return
        at = self.plot.getViewBox().mapSceneToView(e.scenePos()).x()
        x, _ = gather.positions(s)
        k = int(np.abs(x - at).argmin())
        if abs(x[k] - at) > np.median(np.diff(np.sort(x))):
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
