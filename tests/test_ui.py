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
    win.tabs.setCurrentWidget(win.preprocess_page)
    win.state.select_shot(4)
    pump(0.2)
    s = win.state.project.shots[4]
    QTest.mouseClick(win.preprocess_page.plot.viewport(), Qt.LeftButton, Qt.NoModifier, spot(win.preprocess_page.plot, 60, 0.4))
    pump()
    assert np.flatnonzero(s.dead).tolist() == [60]
    assert win.state.project.images_stale and win.dispersion_page.stale.isVisibleTo(win.dispersion_page)
    s.dead[60] = False
    win.state.geometry.emit()
    assert not win.state.project.images_stale


def test_preprocessing(win):
    """Every filter control reaches the project, the hand mute can be dragged, and all of it can be undone."""
    page, p = win.preprocess_page, win.state.project
    win.tabs.setCurrentWidget(page)
    win.state.select_shot(4)
    key = p.current_images_key()
    _, kind, wavelet, fk, gain = page.forms
    kind.w["kind"].setCurrentText("Band pass")
    assert p.prep.kind == "band" and p.images_stale and page.corners["f_low"].isVisible()
    page.corners["f_high"].setValue(40.0)
    page.corners["f_high"].sigPositionChangeFinished.emit(page.corners["f_high"])
    pump()
    assert p.prep.f_high == 40 and kind.w["f_high"].value() == 40 and page.warn.isVisibleTo(page)
    for form, name in ((wavelet, "wavelet"), (fk, "fk"), (gain, "agc")):
        form.w[name].setChecked(True)
    assert not np.allclose(*page.traces)
    page.filtered.setChecked(False)
    assert np.array_equal(*page.traces)
    page.filtered.setChecked(True)
    page._off()
    assert p.current_images_key() == key and not page.warn.isVisibleTo(page)

    page.hand.setChecked(True)
    pump(0.3)
    s = p.shots[4]
    x, t = s.bottom[2]
    drag(page.plot, (x, t), (x, t + 0.1))
    assert abs(s.bottom[2][1] - t - 0.1) < 0.02 and s.top[2][1] < t
    page.hand.setChecked(False)
    assert s.top is None and p.current_images_key() == key
    page.mode.button(2).click()
    QTest.mouseClick(page.plot.viewport(), Qt.LeftButton, Qt.NoModifier, spot(page.plot, 30, 0.4))
    assert page.channel == 30 and page.of.currentIndex() == 1
    page.of.setCurrentIndex(2)
    page.of.setCurrentIndex(0)
    page.mode.button(0).click()


def test_join_and_sort(win):
    page, p = win.preprocess_page, win.state.project
    win.tabs.setCurrentWidget(page)
    was = list(p.shots)
    win.state.select_shot(1)
    page.other.setCurrentIndex(1)
    assert "Correlation" in page.alike.text() and not page.plus.isEnabled()     # other source
    x, was[0].sx = was[0].sx, was[1].sx
    page.other.setCurrentIndex(0)
    page.other.setCurrentIndex(1)
    page.plus.click()
    assert len(p.shots) == len(was) + 1 and page._shot().name.startswith("demo 02 (+ ") and sum(not s.use for s in p.shots) == 2
    was[0].sx = x
    page._sort(lambda s: -s.sx)
    assert p.shots[-1] is was[0] and page._shot().name.startswith("demo 02 (+ ")
    p.shots[:] = was
    for s in was:
        s.use = True
    win.state.select_shot(0)
    page.shift.setValue(5)
    page._time(False)
    assert p.shots[0].shift == 0.005 and p.shots[1].shift == 0 and p.shots[0].dt == 0.001
    page.shift.setValue(0)
    page._time(True)
    assert not p.images_stale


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
    assert f"{win.state.project.positions[0].x:g} m" in page.where.text()
    blue = [c for c in page.traces.plotItem.curves if c.opts["pen"].color().name() == style.BLUE]
    assert len(blue) == 1 and abs(np.median(blue[0].xData) - win.state.project.positions[0].x) <= 0.5
    first = page.input.currentIndex()
    page._next(1)
    assert page.input.currentIndex() == first + 1


def test_methods_are_separate(win):
    """Switching the method shows its own results and keeps the other's picks."""
    p, page = win.state.project, win.dispersion_page
    p.positions[0].curve.pick[5] += 7
    kept = p.positions[0].curve
    win.method.setCurrentIndex(2)
    assert p.method == "cmpcc" and p.positions == [] and not win.section_page.all.isEnabled()
    win.make_images()
    wait(win)
    assert p.positions and p.positions[0].curve is not kept
    page.input.setCurrentIndex(page.input.count() - 1)
    assert "midpoint" in page.traces.plotItem.titleLabel.text
    win.method.setCurrentIndex(3)
    assert p.method == "cwtcc" and p.positions == [] and page.own[2].isVisibleTo(page) and page.own[1].isVisibleTo(page)
    win.tabs.setCurrentIndex(0)
    assert "Two-station" in win.geometry_page.cover.plotItem.titleLabel.text
    win.tabs.setCurrentWidget(page)
    p.image.min_spacing, p.image.resamples = 14.0, 3        # fewer pairs, to keep the test short
    win.state.settings.emit()
    win.make_images()
    wait(win)
    assert p.positions and "receiver pairs" in page.image.w.plotItem.titleLabel.text
    assert "across this position" in page.traces.plotItem.titleLabel.text
    page.input.setCurrentIndex(page.input.count() - 1)
    assert "midpoint" in page.traces.plotItem.titleLabel.text
    p.image.resamples = 5
    win.method.setCurrentIndex(1)
    assert p.positions[0].curve is kept and not page.own[2].isVisibleTo(page) and not p.images_stale
    page._restore()


def test_profiles_toggle(win):
    page, p = win.section_page, win.state.project
    win.tabs.setCurrentWidget(page)
    win.state.select(0)
    names = lambda: [i.name() for i in page.prof.plotItem.listDataItems()]
    page._fresh()
    x = f"{p.positions[0].x:g} m"
    assert list(page.on) == [0] and names() == [f"{x}, before"] and "not inverted yet" in page.facts.text()
    said = []
    look = lambda news: said.append((page.live and page.live[0], page.facts.text(), names()))
    win.state.step.connect(look)
    win.invert(None)
    wait(win)
    win.state.step.disconnect(look)
    watched = [i for i, *_ in said if i is not None]
    from_here = watched[watched.index(0):]                          # the chosen position is followed until it is done
    assert set(from_here[:from_here.count(0)]) == {0} and any("best model so far" in n for *_, n in said) and any("finished" in t for _, t, _ in said)
    assert page.live is None and list(page.on) == [0] and names() == [f"{x}, before", x]
    page.before.setChecked(False)
    assert names() == [x]
    page.before.setChecked(True)
    page.after.setChecked(False)
    assert names() == [f"{x}, before"]
    page.after.setChecked(True)

    raw = page.cells.rect
    for box, word in ((page.blend, "interpolated"), (page.smooth, "smoothed")):
        for on in (True, False):
            box.setChecked(on)
            assert (word in page.sec.titleLabel.text) == on
    page.blend.setChecked(True)
    assert page.cells.rect == raw

    def stretch():                      # length of a metre of depth over a metre along the line, on screen
        pump(0.2)
        px, py = page.sec.vb.viewPixelSize()
        return px / py
    assert page.scale.value() == 1 and abs(stretch() - 1) < 0.02
    flat = page.area.height()
    page.scale.setValue(3)
    assert abs(stretch() - 3) < 0.05 and page.area.height() > flat
    page.fill.setChecked(True)
    assert stretch() > 3 and not page.scale.isEnabled()
    page.fill.setChecked(False)
    page.scale.setValue(1)
    assert abs(stretch() - 1) < 0.02
    page.smooth.setChecked(True)
    assert page.along.value() == p.made_with["step"] / 2 and page.down.isEnabled()
    was = page.along.value()
    page.along.setValue(5)
    page.draw()
    assert page.along.value() == 5 != was
    page.smooth.setChecked(False)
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


def test_one_ensemble(win):
    """Drag a section, add it, type its position, add whole records, and go from images to a section."""
    page, p = win.dispersion_page, win.state.project
    win.tabs.setCurrentWidget(page)
    win.method.setCurrentIndex(0)                       # the first in the list
    pump(0.3)
    assert p.method == "single" and page.ensembles.isVisibleTo(page) and not page.go.isEnabled()
    assert not page.forms[3].w["step"].isVisibleTo(page) and page.input.count() == len(p.active())
    page.input.setCurrentIndex(1)
    s = p.shots[1]
    page.band.setRegion((s.sx + 5, s.sx + 28))
    pump()
    page._add()
    assert [(e.shot is s, *e.span()) for e in p.ensembles] == [(True, s.sx + 5.5, s.sx + 27.5)] or p.ensembles[0].traces().sum() == 24
    assert page.go.isEnabled() and f"{p.ensembles[0].x:g} m" in page.where.text()
    page.input.setCurrentIndex(3)                       # only looked at: nothing is added
    assert page.row == -1 and len(p.ensembles) == 1
    page.list.setCurrentCell(0, 0)
    assert page.input.currentData() == 1 and page.row == 0
    page.list.item(0, 3).setText("20,5")
    pump()
    assert p.ensembles[0].at == 20.5
    page.list.item(0, 3).setText("")
    pump()
    assert p.ensembles[0].at is None
    drag(page.traces, (p.ensembles[0].span()[1], 0.2), (60, 0.2))           # the edge of the band, by mouse
    assert abs(p.ensembles[0].span()[1] - 60) <= 1
    page._add_all()
    assert len(p.ensembles) == 1 + len(p.active())
    e = p.ensembles[1 + len(p.active()) // 2]           # by default the longest side of the source, from it to the far end
    (a, b), sx = e.span(), e.shot.sx
    assert e.shot.rx.min() < sx < e.shot.rx.max() and (a >= sx) != (b <= sx)
    r = p.ensembles.index(e)
    page._put(r, 1 if a >= sx else 2, str(a + 10 if a >= sx else b - 10))
    assert e.span() == ((a + 10, b) if a >= sx else (a, b - 10))        # the other end stays
    for r in range(len(p.ensembles) - 1, 2, -1):
        page.list.setCurrentCell(r, 0)
        page._remove()
    assert len(p.ensembles) == 3
    p.ensembles[1].at = p.ensembles[2].at = 47.5
    win.make_images()
    wait(win)
    assert len(p.positions) == 3 and sum(q.use for q in p.positions) == 2 and "share their position" in win.what.text()
    for i in range(3):
        win.state.select(i)
        pump()
        c = p.positions[i].curve
        assert c.record in page.image.w.plotItem.titleLabel.text and p.ensembles[page.row].span() == (c.lo, c.hi)
    win.tabs.setCurrentIndex(0)
    assert "One Ensemble" in win.geometry_page.cover.plotItem.titleLabel.text
    win.tabs.setCurrentWidget(win.section_page)
    i = next(i for i, q in enumerate(p.positions) if not q.use)
    win.invert(None)
    wait(win)
    win.section_page.table.item(i, 2).setCheckState(Qt.Checked)
    pump()
    assert p.positions[i].use and sum(q.use for q in p.positions) == 2
    win.method.setCurrentIndex(1)
    assert not page.ensembles.isVisibleTo(page) and page.forms[3].w["step"].isVisibleTo(page)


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
