"""Page 1: source and receiver positions, line map, coverage and checks."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QListWidget, QListWidgetItem, QSplitter, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from ..core import geometry
from ..core.project import TITLES
from . import style
from .common import Table, button, number, soft, to_number

SHOT_COLS = ["Use", "Record", "Channels", "Source (m)", "Source elev. (m)", "First receiver (m)", "Last receiver (m)"]
RX_COLS = ["Channel", "Receiver (m)", "Elevation (m)", "Dead", "Reversed"]


def _text(v):
    return "" if v is None or not np.isfinite(v) else f"{v:.10g}"


class GeometryPage(QWidget):
    def __init__(self, state, import_records, demo):
        super().__init__()
        self.state = state
        self.shots = self._table(SHOT_COLS)
        self.rx = self._table(RX_COLS)
        self.shots.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.shots.itemChanged.connect(self._shot_edit)
        self.shots.currentCellChanged.connect(lambda r, *_: r >= 0 and state.select_shot(r))
        self.shots.pasted.connect(self._paste_shots)
        self.rx.itemChanged.connect(self._rx_edit)
        self.rx.pasted.connect(self._paste_rx)

        tabs = QTabWidget()
        tabs.addTab(self.shots, "Records and sources")
        tabs.addTab(self.rx, "Receivers of the selected record")
        self.selected_only = QCheckBox("Only the selected records")
        self.empty = QWidget()
        e = QVBoxLayout(self.empty)
        head = QLabel("Start with your shot records")
        head.setStyleSheet("font-size: 16pt; font-weight: 600;")
        e.addStretch(1)
        e.addWidget(head)
        e.addWidget(soft("Import SEG-2, SEG-Y or SU files. Positions in the file headers are used when they are there, "
                         "and you can type or fill them in here when they are not."))
        r = QHBoxLayout()
        r.addWidget(button("Import records…", import_records, main=True))
        r.addWidget(button("Open the demo line", demo, tip="A made-up line with a known step at 48 m"))
        r.addStretch(1)
        e.addLayout(r)
        e.addStretch(2)

        left = QWidget()
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(tabs, 1)
        lay.addWidget(self._fill_box())

        self.map = style.plot("Line map", "Position along the line (m)", "Record")
        self.map.invertY(True)
        self.map.scene().sigMouseClicked.connect(self._map_click)
        self.cover = style.plot("", "Position along the line (m)")
        self.cover.setXLink(self.map)
        self.cover.setMouseEnabled(y=False)
        self.cover.showGrid(y=True, alpha=0.15)
        self.cover.getAxis("left").setWidth(58)
        self.map.getAxis("left").setWidth(58)
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        self.issues.itemClicked.connect(self._issue)
        right = QSplitter(Qt.Vertical)
        for w, f in ((self.map, 4), (self.cover, 2)):
            right.addWidget(w)
            right.setStretchFactor(right.count() - 1, f)
        box = QGroupBox("Geometry checks")
        b = QVBoxLayout(box)
        b.setContentsMargins(0, 0, 0, 0)
        b.addWidget(self.issues)
        right.addWidget(box)
        right.setSizes([400, 240, 160])

        self.body = QSplitter()
        self.body.addWidget(left)
        self.body.addWidget(right)
        self.body.setSizes([620, 680])
        lay = QVBoxLayout(self)
        lay.addWidget(self.empty)
        lay.addWidget(self.body)

        self.timer = QTimer(self, singleShot=True, interval=350)
        self.timer.timeout.connect(self._check)
        state.replaced.connect(self.refresh)
        state.geometry.connect(self.refresh)
        state.settings.connect(self._coverage)
        state.method.connect(self._coverage)
        state.shot.connect(self._show_shot)
        self.refresh()

    def _table(self, cols):
        t = Table(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.verticalHeader().hide()
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        return t

    def _fill_box(self):
        box = QGroupBox("Fill positions evenly")
        g = QGridLayout(box)
        g.setContentsMargins(0, 4, 0, 0)
        self.s_first, self.s_step = number(0, unit="m"), number(2, unit="m")
        self.s_rep = number(1, 1, 100, decimals=0)
        self.r_first, self.r_gap = number(0, unit="m"), number(1, unit="m")
        self.r_move, self.r_every = number(0, unit="m"), number(1, 1, 1000, decimals=0)
        rows = (("Sources", ("First", self.s_first), ("Step", self.s_step), ("Records per position", self.s_rep), None,
                 self._fill_sources),
                ("Receivers", ("First", self.r_first), ("Spacing", self.r_gap), ("Spread moves by", self.r_move),
                 ("after records", self.r_every), self._fill_receivers))
        for r, (name, *cells, slot) in enumerate(rows):
            g.addWidget(QLabel(f"<b>{name}</b>"), 2 * r + 1, 0)
            for c, cell in enumerate(cells):
                if cell:
                    g.addWidget(soft(cell[0]), 2 * r, c + 1)
                    g.addWidget(cell[1], 2 * r + 1, c + 1)
            g.addWidget(button("Fill", slot), 2 * r + 1, 5)
        row = QHBoxLayout()
        row.addWidget(self.selected_only)
        row.addStretch(1)
        row.addWidget(button("Reverse spread", self._reverse, tip="Swap the channel order of the selected records"))
        g.addLayout(row, 4, 0, 1, 6)
        g.addWidget(soft("You can also paste a column from a spreadsheet into the tables."), 5, 0, 1, 6)
        return box

    # ---- showing ----
    def refresh(self):
        p = self.state.project
        self.empty.setVisible(not p.shots)
        self.body.setVisible(bool(p.shots))
        with QSignalBlocker(self.shots):
            self.shots.setRowCount(len(p.shots))
            for i, s in enumerate(p.shots):
                use = QTableWidgetItem()
                use.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                use.setCheckState(Qt.Checked if s.use else Qt.Unchecked)
                self.shots.setItem(i, 0, use)
                for c, v in enumerate((s.name, str(len(s.data)), _text(s.sx), _text(s.sz), _text(s.rx[0]), _text(s.rx[-1])), 1):
                    it = QTableWidgetItem(v)
                    if c not in (3, 4):
                        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                        it.setForeground(pg.mkColor(style.SOFT))
                    self.shots.setItem(i, c, it)
        self._show_shot(self.state.current_shot)
        self._draw_map()
        self._coverage()
        self.timer.start()

    def _show_shot(self, i):
        shots = self.state.project.shots
        with QSignalBlocker(self.rx), QSignalBlocker(self.shots):
            if i >= len(shots):
                self.rx.setRowCount(0)
                return
            if self.shots.currentRow() != i:
                self.shots.setCurrentCell(i, 1)
            s = shots[i]
            self.rx.setRowCount(len(s.rx))
            for k in range(len(s.rx)):
                a = QTableWidgetItem(str(k + 1))
                a.setFlags(a.flags() & ~Qt.ItemIsEditable)
                self.rx.setItem(k, 0, a)
                self.rx.setItem(k, 1, QTableWidgetItem(_text(s.rx[k])))
                self.rx.setItem(k, 2, QTableWidgetItem(_text(s.rz[k])))
                for c, v in ((3, s.dead[k]), (4, s.flip[k])):
                    it = QTableWidgetItem()
                    it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                    it.setCheckState(Qt.Checked if v else Qt.Unchecked)
                    self.rx.setItem(k, c, it)
        self._draw_map()

    def _draw_map(self):
        self.map.clear()
        p, cur = self.state.project, self.state.current_shot
        x, y, dx, dy, sx, sy = [], [], [], [], [], []
        for i, s in enumerate(p.shots):
            if not s.use:
                continue
            ok = np.isfinite(s.rx)
            live = ok & ~s.dead
            x += s.rx[live].tolist()
            y += [i + 1] * int(live.sum())
            dx += s.rx[ok & s.dead].tolist()
            dy += [i + 1] * int((ok & s.dead).sum())
            if np.isfinite(s.sx):
                sx.append(s.sx)
                sy.append(i + 1)
        if cur < len(p.shots):
            self.map.addItem(pg.LinearRegionItem((cur + 0.5, cur + 1.5), orientation="horizontal", movable=False,
                                                 brush=(37, 125, 224, 28), pen=pg.mkPen(None)))
        self.map.addItem(pg.ScatterPlotItem(x, y, size=4, pen=None, brush="#9b9b9b"))
        self.map.addItem(pg.ScatterPlotItem(dx, dy, size=8, symbol="x", pen=pg.mkPen(style.RED, width=1.5)))
        self.map.addItem(pg.ScatterPlotItem(sx, sy, size=11, symbol="star", pen=None, brush=style.ORANGE))
        self.map.setTitle("Line map: <span style='color:#f47230'>★</span> source, "
                          "<span style='color:#9b9b9b'>●</span> receiver, <span style='color:#dc3c3d'>×</span> dead channel",
                          color=style.INK, size="10pt")
        self.map.autoRange()

    def _coverage(self):
        p, w = self.state.project, self.cover
        x, count = geometry.coverage(p)
        zone = p.method == "zone"
        w.clear()
        w.setTitle(f"{TITLES[p.method]} coverage with the present settings", color=style.INK, size="10pt")
        w.setLabel("left", {"zone": "Shots per zone", "cmpcc": "Pairs per midpoint", "cwtcc": "Receiver pairs across",
                            "single": "Receivers used"}[p.method])
        if len(x):
            w.addItem(pg.BarGraphItem(x=x, height=count, width=0.85 * self._width(x, p), pen=pg.mkPen(None), brush=style.BLUE))
            w.setYRange(0, max(count.max(), 1) * 1.05, padding=0)
            if zone:
                w.addItem(pg.InfiniteLine(p.image.min_shots, angle=0, pen=pg.mkPen(style.RED, style=Qt.DashLine), label="least",
                                          labelOpts=dict(position=0.03, color=style.RED)))

    @staticmethod
    def _width(x, p):
        gaps = np.diff(np.unique(np.round(x, 2)))
        return p.image.step if p.method != "single" or not len(gaps) else gaps.min()

    def _check(self):
        self.issues.clear()
        found = geometry.check(self.state.project)
        for i, text in found:
            it = QListWidgetItem(f"{self.state.project.shots[i].name}: {text}")
            it.setData(Qt.UserRole, i)
            self.issues.addItem(it)
        if not found and self.state.project.shots:
            self.issues.addItem("No problem found. Arrivals agree with the positions.")

    # ---- editing ----
    def _shot_edit(self, item):
        s, c = self.state.project.shots[item.row()], item.column()
        if c == 0:
            s.use = item.checkState() == Qt.Checked
        elif c in (3, 4):
            self._put(s, c, item.text())
        self._later()

    def _later(self):
        # the refresh replaces the table items, so it must wait until Qt is done with this one
        QTimer.singleShot(0, self.state.geometry.emit)

    @staticmethod
    def _put(s, c, text):
        v = to_number(text)
        if c == 3 and (v is not None or not text.strip()):
            s.sx = np.nan if v is None else v
        elif c == 4 and v is not None:
            s.sz = v

    def _rx_edit(self, item):
        s, k, c = self.state.project.shots[self.state.current_shot], item.row(), item.column()
        if c == 3:
            s.dead[k] = item.checkState() == Qt.Checked
        elif c == 4:
            s.flip[k] = item.checkState() == Qt.Checked
        else:
            self._put_rx(s, k, c, item.text())
        self._later()

    @staticmethod
    def _put_rx(s, k, c, text):
        v = to_number(text)
        if v is not None and c in (1, 2):
            (s.rx if c == 1 else s.rz)[k] = v

    def _paste_shots(self, row, col, rows):
        shots = self.state.project.shots
        for i, cells in enumerate(rows[:len(shots) - row]):
            for j, t in enumerate(cells):
                self._put(shots[row + i], col + j, t)
        self.state.geometry.emit()

    def _paste_rx(self, row, col, rows):
        s = self.state.project.shots[self.state.current_shot]
        for i, cells in enumerate(rows[:len(s.rx) - row]):
            for j, t in enumerate(cells):
                self._put_rx(s, row + i, col + j, t)
        self.state.geometry.emit()

    def _chosen(self, always=False):
        shots = self.state.project.shots
        if always or self.selected_only.isChecked():
            return [shots[i] for i in sorted({q.row() for q in self.shots.selectedIndexes()})]
        return shots

    def _fill_sources(self):
        geometry.fill_sources(self._chosen(), self.s_first.value(), self.s_step.value(), self.s_rep.value())
        self.state.geometry.emit()

    def _fill_receivers(self):
        if self.r_gap.value():
            geometry.fill_receivers(self._chosen(), self.r_first.value(), self.r_gap.value(), self.r_move.value(),
                                    self.r_every.value())
            self.state.geometry.emit()

    def _reverse(self):
        for s in self._chosen(always=True):
            s.rx, s.rz = s.rx[::-1].copy(), s.rz[::-1].copy()
        self.state.geometry.emit()

    def _map_click(self, e):
        self.state.select_shot(round(self.map.getViewBox().mapSceneToView(e.scenePos()).y()) - 1)

    def _issue(self, item):
        if item.data(Qt.UserRole) is not None:
            self.state.select_shot(item.data(Qt.UserRole))
