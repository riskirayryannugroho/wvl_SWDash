"""Shared pieces: the state every page looks at, background tasks, and settings forms."""
import traceback

from PySide6.QtCore import QObject, QSettings, QSignalBlocker, QSize, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap, QTransform
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSpinBox, QTableWidget, QVBoxLayout, QWidget)

from ..core.geometry import suggest
from ..core.project import Project
from . import style


class State(QObject):
    """The open project. Pages change the project, then say what they changed."""
    replaced = Signal()         # another project, or records added or removed
    geometry = Signal()         # positions, edits or which records are used
    settings = Signal()         # image settings
    method = Signal()           # another method was chosen
    images = Signal()           # new images and picks
    picks = Signal(int)         # picks of one position
    profiles = Signal()         # new inversion results
    step = Signal(object)       # (position, its state) while the inversion runs, None when it ends
    selected = Signal(int)      # position shown on the dispersion and section pages
    shot = Signal(int)          # record shown

    def __init__(self):
        super().__init__()
        self.project = Project()
        self.dirty = False
        self.own_settings = False       # True once the user set zones, so they are not overwritten
        self.position = 0
        self.current_shot = 0
        self.geometry.connect(self._geometry)
        self.method.connect(self._mark)
        for s in (self.settings, self.images, self.picks, self.profiles):
            s.connect(self._mark)

    def _mark(self, *_):
        self.dirty = True

    def _geometry(self):
        self.dirty = True
        if not self.own_settings and not any(r.positions for r in self.project.results.values()):
            suggest(self.project)
            self.settings.emit()

    def open(self, project, own_settings):
        self.project, self.own_settings = project, own_settings
        self.position = self.current_shot = 0
        self.replaced.emit()
        self.dirty = False

    def select(self, i):
        if self.project.positions:
            self.position = min(max(i, 0), len(self.project.positions) - 1)
            self.selected.emit(self.position)

    def choose(self, method):
        """Switch to another method. Each keeps its own images, picks and profiles."""
        p = self.project
        if method == p.method:
            return
        here = p.positions[self.position].x if p.positions else None
        p.method = method
        xs = [q.x for q in p.positions]
        self.position = min(range(len(xs)), key=lambda i: abs(xs[i] - here)) if xs and here is not None else 0
        self.method.emit()

    def select_shot(self, i):
        if self.project.shots:
            self.current_shot = min(max(i, 0), len(self.project.shots) - 1)
            self.shot.emit(self.current_shot)


class Task(QThread):
    """Runs fn(progress, cancelled) away from the interface."""
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn, self.stop = fn, False

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit, lambda: self.stop))
        except ValueError as e:
            self.failed.emit(str(e))
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(f"Unexpected error: {type(e).__name__}: {e}")


def button(text, slot, main=False, tip=""):
    b = QPushButton(text)
    b.setProperty("main", main)
    b.setToolTip(tip)
    b.clicked.connect(lambda _=False: slot())
    return b


def soft(text):
    w = QLabel(text)
    w.setProperty("soft", True)
    w.setWordWrap(True)
    return w


def notice():
    w = QLabel()
    w.setProperty("notice", True)
    w.setWordWrap(True)
    w.hide()
    return w


def number(value=0.0, low=-1e6, high=1e6, step=1.0, unit="", decimals=2):
    w = QSpinBox() if decimals == 0 else QDoubleSpinBox()
    if decimals:
        w.setDecimals(decimals)
    w.setRange(int(low) if decimals == 0 else low, int(high) if decimals == 0 else high)
    w.setSingleStep(step if decimals else int(step))
    w.setSuffix(f" {unit}" if unit else "")
    w.setKeyboardTracking(False)
    w.setValue(value)
    w.setMinimumWidth(96)
    return w


class Form(QWidget):
    """Spin boxes tied to the attributes of a settings object."""
    changed = Signal()

    def __init__(self, get, rows):
        """rows: (attribute, label, unit, low, high, step, decimals, tip); decimals None = tick box,
        a list of (value, text) = a choice."""
        super().__init__()
        self.get, self.w = get, {}
        lay = QFormLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setLabelAlignment(Qt.AlignLeft)
        for name, label, unit, low, high, step, dec, tip in rows:
            if dec is None:
                w = QCheckBox(label)
                w.toggled.connect(lambda v, n=name: self._set(n, v))
                lay.addRow(w)
            elif isinstance(dec, list):
                w = QComboBox()
                for value, text in dec:
                    w.addItem(text, value)
                w.currentIndexChanged.connect(lambda _, n=name, w=w: self._set(n, w.currentData()))
                lay.addRow(label, w)
            else:
                w = number(0, low, high, step, unit, dec)
                w.valueChanged.connect(lambda v, n=name: self._set(n, v))
                lay.addRow(label, w)
                lay.labelForField(w).setToolTip(tip)
            w.setToolTip(tip)
            self.w[name] = w
        self.load()

    def _set(self, name, value):
        setattr(self.get(), name, value)
        self.changed.emit()

    def load(self):
        for name, w in self.w.items():
            with QSignalBlocker(w):
                v = getattr(self.get(), name)
                if isinstance(w, QComboBox):
                    w.setCurrentIndex(w.findData(v))
                elif isinstance(w, QCheckBox):
                    w.setChecked(v)
                else:
                    w.setValue(v)


class MapChoice(QWidget):
    """Colour map list with a reverse box. The choice is kept on this computer."""
    changed = Signal()

    def __init__(self, where, blue, first):
        super().__init__()
        self.where, self.blue = where, blue
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.box, self.flip = QComboBox(), QCheckBox("Reverse")
        for name in style.MAPS:
            lut = style.colour_map(name, blue).getLookupTable(nPts=60, alpha=False).astype("uint8")
            strip = QImage(lut.repeat(3, axis=0).reshape(60, 9).tobytes(), 3, 60, 9, QImage.Format_RGB888)
            strip = strip.transformed(QTransform().rotate(-90))
            self.box.addItem(QIcon(QPixmap.fromImage(strip).scaled(60, 14)), name)
        self.box.setIconSize(QSize(60, 14))
        kept = QSettings("WVL", "SWDash")
        self.box.setCurrentText(str(kept.value(f"{where}/map", first)))
        self.flip.setChecked(kept.value(f"{where}/flip", "no") == "yes")
        lay.addWidget(self.box, 1)
        lay.addWidget(self.flip)
        self.box.currentIndexChanged.connect(self._set)
        self.flip.toggled.connect(self._set)

    def _set(self, *_):
        kept = QSettings("WVL", "SWDash")
        kept.setValue(f"{self.where}/map", self.box.currentText())
        kept.setValue(f"{self.where}/flip", "yes" if self.flip.isChecked() else "no")
        self.changed.emit()

    def map(self):
        return style.colour_map(self.box.currentText(), self.blue, self.flip.isChecked())


def side_panel(*widgets, width=290):
    inner = QWidget()
    lay = QVBoxLayout(inner)
    for w in widgets:
        lay.addWidget(w)
    lay.addStretch(1)
    area = QScrollArea()
    area.setWidget(inner)
    area.setWidgetResizable(True)
    area.setFixedWidth(width)
    area.setFrameShape(QScrollArea.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return area


class Table(QTableWidget):
    """Table that accepts a block of cells pasted from a spreadsheet."""
    pasted = Signal(int, int, list)     # first row, first column, rows of texts

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_V and e.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            text = QApplication.clipboard().text().rstrip("\n\r")
            if text and self.currentRow() >= 0:
                rows = [line.split("\t") for line in text.splitlines()]
                self.pasted.emit(self.currentRow(), self.currentColumn(), rows)
            return
        super().keyPressEvent(e)


def to_number(text):
    """A typed or pasted number; accepts a decimal comma. None if it is not a finite number."""
    try:
        v = float(text.strip().replace(",", "."))
        return v if abs(v) < 1e9 else None
    except ValueError:
        return None
