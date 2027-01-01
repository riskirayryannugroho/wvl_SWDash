"""Main window: the four pages, files, and background work."""
import os

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QProgressBar,
                               QTabWidget, QWidget)

from .. import __version__
from ..core import section, tasks
from ..core.demo import demo_project
from ..core.importers import EXTENSIONS, read_files
from ..core.project import Project, TITLES
from .common import State, Task, button
from .dispersion import DispersionPage
from .geometry import GeometryPage
from .preprocess import PreprocessPage
from .section import SectionPage

FILTER = "SWDash project (*.swd)"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.state, self.task = State(), None
        self.tabs = QTabWidget()
        self.geometry_page = GeometryPage(self.state, self.import_records, self.demo)
        self.preprocess_page = PreprocessPage(self.state)
        self.dispersion_page = DispersionPage(self.state, self.make_images)
        self.section_page = SectionPage(self.state, self.invert, self.export)
        for i, (w, t) in enumerate(((self.geometry_page, "Geometry"), (self.preprocess_page, "Preprocessing"),
                                    (self.dispersion_page, "Dispersion"), (self.section_page, "Vs section")), 1):
            self.tabs.addTab(w, f"{i}  {t}")
        self.setCentralWidget(self.tabs)
        self.method = QComboBox()
        for key, name in TITLES.items():
            self.method.addItem(name, key)
        self.method.setToolTip("Each method keeps its own images, picks and Vs profiles")
        self.method.currentIndexChanged.connect(lambda _: self.state.choose(self.method.currentData()))
        corner = QWidget()
        c = QHBoxLayout(corner)
        c.setContentsMargins(0, 0, 10, 4)
        c.addWidget(QLabel("<b>Method</b>"))
        c.addWidget(self.method)
        self.tabs.setCornerWidget(corner)
        self.state.replaced.connect(self._show_method)

        m = self.menuBar().addMenu("&File")
        self.actions_ = []
        entries = (("Import records…", self.import_records, "Ctrl+I"), ("Open the demo line", self.demo, None), None,
                   ("New project", self.new, QKeySequence.New), ("Open project…", self.open, QKeySequence.Open),
                   ("Save project", self.save, QKeySequence.Save), ("Save project as…", self.save_as, QKeySequence.SaveAs),
                   None, ("Export results…", self.export, "Ctrl+E"), None, ("Quit", self.close, QKeySequence.Quit))
        for e in entries:
            if e is None:
                m.addSeparator()
                continue
            a = m.addAction(e[0])
            a.triggered.connect(lambda _=False, slot=e[1]: slot())
            if e[2]:
                a.setShortcut(e[2])
            if e[1] != self.close:
                self.actions_.append(a)
        self.bar, self.what = QProgressBar(), QLabel("")
        self.bar.setFixedWidth(220)
        self.cancel = button("Cancel", self._cancel)
        self.statusBar().addWidget(self.what, 1)
        self.statusBar().addPermanentWidget(self.bar)
        self.statusBar().addPermanentWidget(self.cancel)
        self._busy(False)
        for s in (self.state.replaced, self.state.geometry, self.state.settings, self.state.method, self.state.images,
                  self.state.picks, self.state.profiles):
            s.connect(self._title)
        self._title()
        self.resize(1440, 900)

    def _show_method(self):
        with QSignalBlocker(self.method):
            self.method.setCurrentIndex(self.method.findData(self.state.project.method))

    # ---- background work ----
    def _busy(self, on, what=""):
        self.tabs.setEnabled(not on)
        for a in self.actions_:
            a.setEnabled(not on)
        self.bar.setVisible(on)
        self.cancel.setVisible(on)
        self.cancel.setEnabled(True)
        self.bar.setRange(0, 0)
        self.what.setText(what)

    def run(self, what, fn, done):
        """The pages are locked meanwhile, so the inputs cannot change under the calculation."""
        if self.task:
            return
        self._busy(True, what)
        self.task = Task(fn, self)
        self.task.progress.connect(lambda n, of: (self.bar.setRange(0, of), self.bar.setValue(n)))
        self.task.done.connect(lambda r: self._end(lambda: done(r)) if r is not None else self._end(None, "Cancelled."))
        self.task.failed.connect(lambda t: self._end(lambda: QMessageBox.warning(self, "SWDash", t)))
        self.task.start()

    def _end(self, then, said=""):
        self.task.wait()
        self.task = None
        self._busy(False, said)
        self.state.step.emit(None)
        if then:
            then()

    def _cancel(self):
        if self.task:
            self.task.stop = True
            self.cancel.setEnabled(False)
            self.what.setText("Stopping…")

    # ---- steps ----
    def import_records(self):
        kinds = " ".join(f"*.{e} *.{e.upper()}" for e in EXTENSIONS)
        paths, _ = QFileDialog.getOpenFileNames(self, "Import shot records", "", f"Shot records ({kinds});;All files (*)")
        if paths:
            self.load_records(paths)

    def load_records(self, paths):
        paths = sorted(paths)
        self.run(f"Reading {len(paths)} files…", lambda progress, cancelled: read_files(paths), self._imported)

    def _imported(self, result):
        shots, failed, note = result
        self.state.project.shots += shots
        self.state.replaced.emit()
        self.state.geometry.emit()
        self.tabs.setCurrentIndex(0)
        missing = sum(not s.located for s in shots)
        text = [f"{len(shots)} records read."]
        if missing:
            text.append(f"{missing} have no usable positions in their headers. Fill them in on this page.")
        elif shots:
            text.append("Positions came from the file headers. Compare them with your field notes.")
        self.what.setText(" ".join(text))
        if failed or note:
            more = "\n".join(failed[:12]) + (f"\n…and {len(failed) - 12} more" if len(failed) > 12 else "")
            QMessageBox.information(self, "Import", "\n\n".join(t for t in (" ".join(text), note, more) if t))

    def demo(self):
        if self._may_leave():
            self.state.open(demo_project(), True)
            self.what.setText("Demo line: the ground changes at 48 m.")

    def make_images(self):
        p = self.state.project
        if any(q.curve.edited for q in p.positions):
            if QMessageBox.question(self, "SWDash", "New images replace the picks you edited by hand. Continue?") != QMessageBox.Yes:
                return

        def done(r):
            tasks.apply_images(p, r)
            self.state.position = min(self.state.position, len(p.positions) - 1)
            self.state.images.emit()
            twice = sum(not q.use for q in p.positions)
            self.what.setText(f"Images made at {len(p.positions)} positions." + (
                f" {twice} share their position with another one and are left out of the section; choose on the Vs section page." if twice else ""))
        self.run(f"Making {TITLES[p.method]} images…", lambda a, b: tasks.make_images(p, a, b), done)

    def invert(self, only):
        p = self.state.project

        def done(r):
            tasks.apply_profiles(p, r, only)
            self.state.profiles.emit()
            self.what.setText(f"{len(r)} profiles calculated.")
        live, first = lambda i, now: self.state.step.emit((i, now)), self.state.position
        self.run("Inverting…", lambda a, b: tasks.make_profiles(p, only, a, b, live, first), done)

    def export(self):
        if not self.state.project.positions:
            QMessageBox.information(self, "SWDash", "Make the dispersion images first.")
            return
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder for the results")
        if folder:
            self.export_to(folder)

    def export_to(self, folder):
        names = [n for n in ("dispersion_curves.csv", "vs_profiles.csv", "positions.csv", "settings.json", "section.png")
                 if os.path.exists(os.path.join(folder, n))]
        if names and QMessageBox.question(self, "SWDash", f"Replace these files?\n{', '.join(names)}") != QMessageBox.Yes:
            return
        try:
            section.export(self.state.project, folder)
            if any(q.profile for q in self.state.project.positions):
                self.section_page.save_picture(os.path.join(folder, "section.png"))
            self.what.setText(f"Results written to {folder}")
        except OSError as e:
            QMessageBox.warning(self, "SWDash", f"The results could not be written: {e}")

    # ---- project file ----
    def _title(self, *_):
        name = os.path.basename(self.state.project.path) or "New project"
        self.setWindowTitle(f"{name}{' *' if self.state.dirty else ''} - WVL SWDash {__version__}")

    def _may_leave(self):
        if not self.state.dirty or not self.state.project.shots:
            return True
        b = QMessageBox.question(self, "SWDash", "Save the changes to this project first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        return self.save() if b == QMessageBox.Save else b == QMessageBox.Discard

    def new(self):
        if self._may_leave():
            self.state.open(Project(), False)

    def open(self):
        if self._may_leave():
            path, _ = QFileDialog.getOpenFileName(self, "Open project", "", FILTER)
            if path:
                self.open_path(path)

    def open_path(self, path):
        def done(p):
            self.state.open(p, True)
            self._title()
        self.run("Opening…", lambda *_: Project.load(path), done)

    def save(self):
        return self.save_path(self.state.project.path) if self.state.project.path else self.save_as()

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project", "", FILTER)
        return self.save_path(path if path.endswith(".swd") else path + ".swd") if path else False

    def save_path(self, path):
        try:
            self.state.project.save(path)
        except OSError as e:
            QMessageBox.warning(self, "SWDash", f"The project could not be saved: {e}")
            return False
        self.state.dirty = False
        self._title()
        self.what.setText(f"Saved to {path}")
        return True

    def closeEvent(self, e):
        if self.task:
            self._cancel()
            e.ignore()
        elif self._may_leave():
            e.accept()
        else:
            e.ignore()
