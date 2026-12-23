"""The real window, driven by mouse and handlers, without a screen."""
import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from maswapp.ui import style
from maswapp.ui.main import MainWindow
from PySide6.QtCore import QSettings

QSettings.setDefaultFormat(QSettings.IniFormat)     # keep the tests away from the real choices


@pytest.fixture(scope="module")
def win():
    app = QApplication.instance() or QApplication([])
    style.apply(app)
    w = MainWindow()
    w.show()
    w.demo()
    w.state.project.image.step, w.state.project.image.resamples = 24.0, 5
    w.state.settings.emit()
    w.make_images()
    wait(w)
    yield w
    w.state.dirty = False
    w.close()


def pump(s=0.05):
    end = time.time() + s
    while time.time() < end:
        QApplication.processEvents()


def wait(w):
    while w.task:
        pump()
    pump()


def spot(plot, x, y):
    """Widget point of a data position."""
    return plot.mapFromScene(plot.getViewBox().mapViewToScene(QPointF(x, y)))


def drag(plot, a, b):
    v = plot.viewport()
    p, q = spot(plot, *a), spot(plot, *b)
    QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, p)
    for k in np.linspace(0, 1, 12):
        QTest.mouseMove(v, QPoint(round(p.x() + k * (q.x() - p.x())), round(p.y() + k * (q.y() - p.y()))))
        pump(0.03)
    QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, q)
    pump()


def test_pick_erase_track_restore(win):
    page, p = win.dispersion_page, win.state.project
    win.tabs.setCurrentWidget(page)
    win.state.select(0)
    pump()
    c, w = p.positions[0].curve, page.image.w
    page.snap.setChecked(False)
    drag(w, (30, 300), (40, 300))
    mid = (p.freqs > 31) & (p.freqs < 39)
    assert np.allclose(c.pick[mid], 300, atol=6) and c.edited
    page.tools.button(1).click()
    drag(w, (30, 300), (40, 300))
    assert np.isnan(c.pick[mid]).all()
    page.tools.button(2).click()
    QTest.mouseClick(w.viewport(), Qt.LeftButton, Qt.NoModifier, spot(w, 30, float(c.auto[p.freqs == 30][0])))
    pump()
    assert np.allclose(c.pick, c.auto, rtol=0.05)
    page._restore()
    assert not c.edited
    page.tools.button(0).click()
    page.snap.setChecked(True)


def test_smoothing_controls(win):
    page, p = win.dispersion_page, win.state.project
    win.state.select(0)
    c = p.positions[0].curve
    raw = c.pick.copy()
    page.smoothing.setCurrentText("Strong")
    assert p.invert.curve_smoothing == 1.0 and np.array_equal(c.pick, raw, equal_nan=True)
    line = page.image.smooth
    assert line.isVisible() and not np.allclose(line.yData, raw, equal_nan=True)
    page.smoothing.setCurrentText("Off")
    assert not line.isVisible()
    before = page.image.img.image.copy()
    page.blur.setChecked(True)
    assert not np.array_equal(before, page.image.img.image)
    page.blur.setChecked(False)
    page.smoothing.setCurrentText("Light")


def test_click_kills_trace(win):
    win.tabs.setCurrentWidget(win.records_page)
    win.state.select_shot(4)
    pump(0.2)
    s = win.state.project.shots[4]
    QTest.mouseClick(win.records_page.plot.viewport(), Qt.LeftButton, Qt.NoModifier, spot(win.records_page.plot, 60, 0.4))
    pump()
    assert np.flatnonzero(s.dead).tolist() == [60]
    assert win.state.project.images_stale and win.dispersion_page.stale.isVisibleTo(win.dispersion_page)
    s.dead[60] = False
    win.state.geometry.emit()
    assert not win.state.project.images_stale


def test_table_edit_and_paste(win):
    page, shots = win.geometry_page, win.state.project.shots
    was = [s.sx for s in shots]
    page.shots.item(0, 3).setText("-3,5")
    pump()
    assert shots[0].sx == -3.5
    page.shots.item(1, 0).setCheckState(Qt.Unchecked)
    pump()
    assert not shots[1].use
    shots[1].use = True
    page.shots.setCurrentCell(2, 3)
    QApplication.clipboard().setText("7\n8\n")
    QTest.keyClick(page.shots, Qt.Key_V, Qt.ControlModifier)
    assert [s.sx for s in shots[2:5]] == [7, 8, was[4]]
    page.shots.item(3, 3).setText("words")       # not a number: ignored
    pump()
    assert shots[3].sx == 8
    for s, x in zip(shots, was):
        s.sx = x
    win.state.geometry.emit()


def p_count(win):
    return win.state.project.positions[0].curve.shots


def test_input_gather(win):
    """Only contributing records are listed, and both kinds of input are drawn."""
    page = win.dispersion_page
    win.tabs.setCurrentWidget(page)
    win.state.select(0)                 # centred near 11.5 m, zone 0 to 23 m
    names = [page.input.itemText(i) for i in range(page.input.count())]
    assert names[0] == "demo 09, source at 29.5 m" and len(names) == p_count(win)
    assert "receivers in the zone" in page.traces.plotItem.titleLabel.text
    first = page.input.currentIndex()
    page._next(1)
    assert page.input.currentIndex() == first + 1


def test_methods_are_separate(win):
    """Switching the method shows its own results and keeps the other's picks."""
    p, page = win.state.project, win.dispersion_page
    p.positions[0].curve.pick[5] += 7
    kept = p.positions[0].curve
    win.method.setCurrentIndex(1)
    assert p.method == "cmpcc" and p.positions == [] and not win.section_page.all.isEnabled()
    win.make_images()
    wait(win)
    assert p.positions and p.positions[0].curve is not kept
    page.input.setCurrentIndex(page.input.count() - 1)
    assert "midpoint" in page.traces.plotItem.titleLabel.text
    win.method.setCurrentIndex(0)
    assert p.positions[0].curve is kept
    page._restore()


def test_profiles_toggle(win):
    page, p = win.section_page, win.state.project
    win.tabs.setCurrentWidget(page)
    win.state.select(0)
    win.invert(None)
    wait(win)
    assert list(page.on) == [0]
    view = page.sec.vb

    def click(i):
        at = page.area.mapFromScene(view.mapViewToScene(QPointF(p.positions[i].x, 2.0)))
        QTest.mouseClick(page.area.viewport(), Qt.LeftButton, Qt.NoModifier, at)
        pump(0.6)                       # longer than a double click
    click(1)
    assert list(page.on) == [0, 1] and win.state.position == 1
    click(0)
    assert list(page.on) == [1]
    page.table.item(2, 1).setCheckState(Qt.Checked)
    pump()
    assert list(page.on) == [1, 2]
    page.table.item(2, 2).setCheckState(Qt.Unchecked)
    pump()
    assert not p.positions[2].use and np.isnan(page.g[2][:, 2]).all()
    page._hide()
    assert page.on == {} and p.positions[1].profile
    for q in p.positions:
        q.profile = None
    win.state.profiles.emit()


def test_invert_save_open(win, tmp_path):
    win.invert([1])
    wait(win)
    q = win.state.project.positions
    assert q[1].profile and not q[0].profile
    f = str(tmp_path / "a.swd")
    assert win.save_path(f) and not win.state.dirty
    win.export_to(str(tmp_path))
    assert (tmp_path / "section.png").stat().st_size > 10000
    win.open_path(f)
    wait(win)
    assert win.state.project.path == f and win.state.project.positions[1].profile
    win.state.picks.emit(0)
    assert win.state.dirty


def test_new_project_is_empty(win):
    win.state.dirty = False
    win.new()
    for i in range(4):
        win.tabs.setCurrentIndex(i)
        pump()
    assert win.geometry_page.empty.isVisibleTo(win.geometry_page) and not win.section_page.all.isEnabled()


def test_colour_maps():
    from maswapp.ui import style as s
    for name in s.MAPS:
        a, b = (s.colour_map(name, s.VS, f).getLookupTable(nPts=5, alpha=False) for f in (False, True))
        assert np.abs(a[::-1].astype(int) - b.astype(int)).max() <= 2
