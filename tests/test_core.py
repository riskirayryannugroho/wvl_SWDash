import copy

import numpy as np
import pytest

from maswapp.core import geometry, imaging, importers, line, methods as m, section, synth, tasks
from maswapp.core.demo import demo_project
from maswapp.core.project import Project, Shot

V = np.arange(100.0, 500.0, 2.0)


def flat(noise=0.1, shots=None, nr=96):
    """The left ground everywhere, so both methods must return its curve."""
    d, dt, rx, sx = synth.make(step=1e4, noise=noise, shots=shots, nr=nr)
    p = Project([Shot(f"r{i}", a, dt, 0.0, rx, 0 * rx, float(x)) for i, (a, x) in enumerate(zip(d, sx))])
    p.image.fmin, p.image.fmax = 12.0, 50.0
    return p


@pytest.fixture(scope="module")
def base():
    return flat()


def curves(p, x=48.0):
    ln = line.build(p)
    q = p.image
    q.resamples = 4
    return ln.freqs, imaging.image_position(ln, x, q, V, p.receiver_spacing()).curves


@pytest.mark.parametrize("method", ["zone", "cmpcc"])
def test_recovers_curve(base, method):
    f, c = curves(base)
    assert np.allclose(c[method].pick, synth.curve(synth.LEFT, f), rtol=0.02)


def test_pair_count():
    f = np.array([20.0])
    ln = line.Line(f, np.arange(24.0), np.array([-5.0]), np.ones((1, 24, 1), complex), np.ones((1, 24), bool))
    assert m.cmpcc_gathers(ln, 11.5, 100, 100, 0, 1e3)[2].sum() == 276


def test_roll_along_mixed_sampling_and_delay(base):
    """Moving 48-channel spreads with a pre-trigger delay and shuffled channels give the same curve."""
    p = copy.deepcopy(base)
    rng = np.random.default_rng(0)
    for s in p.shots:
        a = int(np.clip(s.sx - 24, 0, 48))
        keep = rng.permutation(np.arange(a, a + 48))
        s.data, s.rx, s.rz = s.data[keep], s.rx[keep], s.rz[keep]
        s.dead, s.flip = s.dead[keep], s.flip[keep]
        s.data = np.pad(s.data, ((0, 0), (50, 0)))
        s.t0 = -0.05
    f, c = curves(p)
    for k in c.values():
        assert np.allclose(k.pick, synth.curve(synth.LEFT, f), rtol=0.03)


def test_edits_matter(base):
    p = copy.deepcopy(base)
    for s in p.shots:
        s.data[45] = 1e6 * np.random.default_rng(1).standard_normal(s.data.shape[1])
        s.dead[45] = True
        s.data[50] *= -1
        s.flip[50] = True
    f, c = curves(p)
    assert np.allclose(c["cmpcc"].pick, synth.curve(synth.LEFT, f), rtol=0.02)


def test_mute_keeps_curve(base):
    p = copy.deepcopy(base)
    p.image.mute = True
    f, c = curves(p)
    assert np.allclose(c["zone"].pick, synth.curve(synth.LEFT, f), rtol=0.04)


def test_bad_channel_found():
    p = flat(noise=1.0, shots=[-5.0, 50.5])
    for s in p.shots:
        s.data[30] = np.random.default_rng(0).standard_normal(s.data.shape[1]) * 100
        assert np.flatnonzero(line.suspect_traces(s.data)).tolist() == [30]


def test_geometry_check():
    p = demo_project()
    assert geometry.check(p) == []
    p.shots[3].rx = p.shots[3].rx[::-1].copy()
    p.shots[12].sx = 10.0
    p.shots[5].sx = np.nan
    said = dict(geometry.check(p))
    assert set(said) == {3, 5, 12}
    assert "reversed" in said[3] and "no position" in said[5]
    assert "near 4" in said[12]             # really at 45.5 m


def test_coverage_matches_processing():
    p = demo_project()
    p.shots = p.shots[::3]
    p.shots[2].dead[10:20] = True
    x, shots, pairs = geometry.coverage(p)
    ln, q = line.build(p), p.image
    for k in range(len(x)):
        im = m.zone_images(ln, x[k], q.zone_length, V, q.min_offset, q.max_offset, q.min_receivers)[0]
        assert len(im) == shots[k]
        assert m.cmpcc_gathers(ln, x[k], q.bin_width, q.max_spacing, q.min_offset, q.max_offset)[2].sum() == pairs[k]


def test_fill_and_stack():
    p = flat(shots=[-5.0, -5.0, 100.0])
    geometry.fill_receivers(p.shots, 0, 2, move=10, every=2)
    assert p.shots[2].rx[0] == 10 and p.shots[1].rx[1] == 2
    geometry.fill_sources(p.shots, -4, 8, repeats=2)
    assert [s.sx for s in p.shots] == [-4, -4, 4]
    assert geometry.stack_repeats(p) == 1
    assert len(p.active()) == 2
    a = p.shots[0]
    assert np.allclose(a.data, p.shots[1].signal() + p.shots[2].signal(), atol=1e-4)


def test_segy_round_trip(tmp_path):
    from obspy import Stream, Trace
    from obspy.core import AttribDict
    st = Stream()
    for rec in (7, 8):
        for i in range(12):
            t = Trace(np.random.default_rng(i).standard_normal(300).astype(np.float32), dict(delta=0.0005))
            h = AttribDict(original_field_record_number=rec, group_coordinate_x=100000 + 120 * i,
                           group_coordinate_y=500000 + 160 * i, source_coordinate_x=100000 - 60,
                           source_coordinate_y=500000 - 80, scalar_to_be_applied_to_all_coordinates=-100,
                           delay_recording_time=-20)
            t.stats.segy = AttribDict(trace_header=h)
            st.append(t)
    f = str(tmp_path / "a.sgy")
    st.write(f, format="SEGY", data_encoding=5)
    shots, failed, note = importers.read_files([f])
    assert len(shots) == 2 and not failed and "projected" in note
    s = shots[0]
    assert s.t0 == -0.02 and s.dt == 0.0005
    assert np.allclose(s.rx, np.arange(12) * 2.0, atol=0.002) and abs(s.sx + 1) < 0.002
    assert np.allclose(s.data[3], st[3].data)


def test_unreadable_file(tmp_path):
    f = tmp_path / "x.dat"
    f.write_bytes(b"not a record")
    shots, failed, _ = importers.read_files([str(f)])
    assert shots == [] and failed[0].startswith("x.dat")


def test_whole_chain_and_file(tmp_path):
    """Demo line through both methods, inversion, saving and export."""
    p = demo_project()
    p.image.step, p.image.resamples = 16.0, 10
    seen = []
    tasks.apply_images(p, tasks.make_images(p, lambda a, b: seen.append(a)))
    assert seen[-1] == len(p.positions) and not p.images_stale
    tasks.apply_profiles(p, tasks.make_profiles(p))
    q = p.positions[0]
    for k in q.profiles.values():
        v = np.median(k.vs, axis=0)
        assert abs(v[k.z < 3].mean() / 180 - 1) < 0.12
        assert np.nanmedian(np.abs(k.fit[0] / synth.curve(synth.LEFT, p.freqs) - 1)) < 0.04
    f = str(tmp_path / "line.swd")
    p.save(f)
    r = Project.load(f)
    assert not r.images_stale and not section.stale(r)
    assert np.array_equal(r.positions[0].curves["cmpcc"].pick, q.curves["cmpcc"].pick)
    r.positions[0].curves["zone"].pick[20] += 9
    assert section.stale(r) == {(0, "zone")} and r.positions[0].curves["zone"].edited
    r.shots[0].dead[3] = True
    assert r.images_stale
    names = section.export(r, str(tmp_path / "out"))
    assert all((tmp_path / "out" / n).stat().st_size > 100 for n in names)


def test_cancel():
    p = demo_project()
    assert tasks.make_images(p, cancelled=lambda: True) is None


def test_mean_vs():
    from maswapp.core.project import Profile
    z = np.arange(0.25, 35, 0.5)
    vs = np.where(z < 10, 200.0, 400.0)[None]
    q = Profile(z, vs, np.empty((0, 0)), 0.5, "", 34)
    assert np.isclose(section.mean_vs(q, 30.0)[0], 30 / (10 / 200 + 20 / 400))
    q.zmax = 20
    assert section.mean_vs(q, 30.0) is None


def test_curve_smoothing():
    """Less noise, no visible bias, uncertain picks follow the others, gaps stay gaps."""
    from maswapp.core.smooth import smooth_curve
    f = np.arange(12.0, 61.0)
    true = synth.curve(synth.LEFT, f)
    noisy = true * (1 + 0.02 * np.random.default_rng(0).standard_normal(len(f)))
    s = smooth_curve(f, noisy, 0.02 * true, 0.5)
    assert np.std(s / true) < 0.7 * np.std(noisy / true)
    assert np.allclose(smooth_curve(f, true, 0.02 * true, 0.5), true, rtol=0.005)
    odd, error = true.copy(), 0.02 * true
    odd[20], error[20], odd[30] = 1.5 * true[20], 0.5 * true[20], np.nan
    s = smooth_curve(f, odd, error, 0.5)
    assert abs(s[20] / true[20] - 1) < 0.02 and np.isnan(s[30])
    assert np.array_equal(smooth_curve(f, noisy, error, 0), noisy)


def test_interpolated_section():
    """Passes through the profiles, follows the depth limit, and leaves gaps blank."""
    from maswapp.core.project import Position, Profile
    z = np.arange(0.25, 12, 0.5)
    p = Project(made_with=dict(step=4.0))
    for i, v in enumerate((200.0, 300.0, 300.0, 400.0)):
        q = Position(4.0 * i)
        if i != 2:
            q.profiles["zone"] = Profile(z, np.tile(v + 5 * z, (3, 1)), np.empty((0, 0)), 0.5, "", 10.0 if i else 6.0)
        p.positions.append(q)
    x, d, vs, spread = section.between(p, "zone")
    at = lambda a, b: vs[np.abs(d - b).argmin(), np.abs(x - a).argmin()]
    assert abs(at(0, 3) - 215) < 9 and abs(at(2, 3) - 265) < 9 and abs(at(4, 3) - 315) < 9
    assert np.isnan(at(0, 8)) and np.isfinite(at(4, 8)) and np.isnan(at(8, 3)) and abs(at(12, 3) - 415) < 9
    p.positions = p.positions[:1]
    assert np.isfinite(section.between(p, "zone")[2]).any()


def test_smooth_image_keeps_ridge(base):
    from maswapp.core.smooth import smooth_image
    f, c = curves(base)
    s = smooth_image(c["zone"].image, f, V)
    assert np.allclose(s.max(axis=0), 1)
    assert np.allclose(m.pick(s, f, V), c["zone"].pick, rtol=0.03)


def test_uncertainty_band_holds_the_truth():
    """Exact curves with 2% error: the 95% range must hold the true ground nearly everywhere."""
    from maswapp.core.inversion import evodcinv_engine
    from maswapp.core.project import InvertSettings
    f, held, near = np.arange(8.0, 61.0), [], []
    s = InvertSettings(vs_min=90.0, vs_max=550.0)
    for g in (synth.LEFT, synth.RIGHT):
        c = synth.curve(g, f)
        z, vs, fit, best = evodcinv_engine(f, c, 0.02 * c, 12.0, s)
        true = g[np.searchsorted(np.cumsum(g[:-1, 0]), z, side="right"), 1]
        lo, mid, hi = np.percentile(vs, [2.5, 50, 97.5], axis=0)
        held += list((lo <= true) & (true <= hi))
        near += list(np.abs(mid / true - 1))
        assert best < 0.5 and np.allclose(fit[0], c, rtol=0.03)
    assert np.mean(held) > 0.85 and np.median(near) < 0.1


def test_even_sampling():
    """Uniform inside a tilted ellipse: known spread, whatever the start."""
    from maswapp.core.sample import spread
    cov = np.array([[1.0, 0.8], [0.8, 1.0]])
    inv = np.linalg.inv(cov)
    got = spread(lambda x: x @ inv @ x, np.zeros((1, 2)) + 0.5, np.full(2, -9.0), np.full(2, 9.0), 1.0, 0)
    assert np.allclose(np.cov(got.T), cov / 4, atol=0.05)      # uniform in an ellipse: cov / (n + 2)
