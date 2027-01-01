import copy
from dataclasses import replace

import numpy as np
import pytest

from maswapp.core import geometry, imaging, importers, inversion, line, methods as m, preprocess, section, synth, tasks, twostation
from maswapp.core.demo import demo_project
from maswapp.core.project import METHODS, Ensemble, Project, Shot

V = np.arange(100.0, 500.0, 2.0)
IMAGED = ("zone", "cmpcc")       # made position by position; CWTCC solves the whole line at once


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
    return ln.freqs, {k: imaging.image_position(ln, x, k, q, V, p.receiver_spacing()).curve for k in IMAGED}


@pytest.mark.parametrize("method", ["zone", "cmpcc"])
def test_recovers_curve(base, method):
    f, c = curves(base)
    assert np.allclose(c[method].pick, synth.curve(synth.LEFT, f), rtol=0.02)


def test_pair_count():
    f = np.array([20.0])
    ln = line.Line(f, np.arange(24.0), np.array([-5.0]), np.ones((1, 24, 1), complex), np.ones((1, 24), bool))
    assert m.cmpcc_gathers(ln, 11.5, 100, 100, 0, 1e3)[2].sum() == 276


def test_cmpcc_follows_the_paper():
    """Steps 1 to 5 of Hayashi and Suzuki (2004) done literally in the time domain: correlate every pair, stack equal
    spacings that share the midpoint, transform. cmpcc_gathers() does the same with spectra."""
    p = flat(noise=0.5, shots=[-5.0, -9.0], nr=24)
    ln = line.build(p)
    got, sp, n, _ = m.cmpcc_gathers(ln, 11.5, 0, 100, 0, 1e3)
    nt, dt = p.shots[0].data.shape[1], p.shots[0].dt
    lag = np.arange(1 - nt, nt) * dt
    wave = np.exp(-2j * np.pi * lag[:, None] * ln.freqs)
    assert sp.tolist() == list(range(1, 24, 2)) and (n == 1).all()       # one midpoint gives every other spacing
    for k, d in enumerate(sp.astype(int)):
        i, j = (23 - d) // 2, (23 + d) // 2
        stack = sum(np.correlate(s.signal()[j], s.signal()[i], "full") for s in p.shots)
        want = stack @ wave * dt ** 2
        assert np.allclose(got[:, k].sum(axis=0), want, atol=1e-6 * np.abs(want).max())
    # neighbouring midpoints half a spacing apart fill in the other spacings, as in figures 8 and 10 of the paper
    assert m.cmpcc_gathers(ln, 11.5, 1, 100, 0, 1e3)[1].tolist() == list(range(1, 24))


def test_strong_shot_leads_the_stack(base):
    """Amplitudes are kept unless `whiten` is on: records of noise alone then do little harm."""
    p = copy.deepcopy(base)
    rng = np.random.default_rng(3)
    for s in p.shots[::2]:
        s.data = (1e-3 * np.abs(s.data).max() * rng.standard_normal(s.data.shape)).astype(np.float32)
    p.image.bin_width = 1.0
    f, kept = curves(p)
    miss = lambda c: np.median(np.abs(c.pick / synth.curve(synth.LEFT, f) - 1))
    p.image.whiten = True
    f, removed = curves(p)
    assert miss(kept["cmpcc"]) < 0.01 and miss(kept["cmpcc"]) < miss(removed["cmpcc"])
    assert np.array_equal(kept["zone"].pick, removed["zone"].pick)


def test_older_files_keep_their_images(tmp_path):
    """Before format 5 the amplitude was always removed. Such results open up to date and stay as they were made."""
    import json
    import zipfile
    p = demo_project()
    p.method, p.image.step, p.image.resamples, p.image.whiten = "cmpcc", 36.0, 3, True
    tasks.apply_images(p, tasks.make_images(p))
    new, old = str(tmp_path / "new.swd"), str(tmp_path / "old.swd")
    p.save(new)
    with zipfile.ZipFile(new) as a, zipfile.ZipFile(old, "w") as b:
        for n in a.namelist():
            d = a.read(n)
            if n == "project.json":
                meta = json.loads(d)
                meta["format"] = 4
                del meta["image"]["whiten"], meta["results"]["cmpcc"]["made_with"]["whiten"]
                d = json.dumps(meta)
            b.writestr(n, d)
    q = Project.load(old)
    assert q.image.whiten and q.made_with["whiten"] and not q.images_stale
    q.image.whiten = False
    assert q.images_stale
    q.method = "zone"
    key = q.current_images_key()
    q.image.whiten = True
    assert q.current_images_key() == key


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
    p.shots[4].rx = p.shots[4].rx[::-1].copy()
    p.image.bin_width, p.image.max_spacing = 3.0, 19.0
    ln, q = line.build(p), p.image
    x, shots = geometry.coverage(p)
    for k in range(len(x)):
        assert len(m.zone_images(ln, x[k], q.zone_length, V, q.min_offset, q.max_offset, q.min_receivers)[0]) == shots[k]
    p.method = "cmpcc"
    x, pairs = geometry.coverage(p)
    for k in range(len(x)):
        assert m.cmpcc_gathers(ln, x[k], q.bin_width, q.max_spacing, q.min_offset, q.max_offset)[2].sum() == pairs[k]
    assert pairs.sum() > 1000
    p.method = "cwtcc"
    x, count = geometry.coverage(p)
    i, j = twostation.pairs(ln.rx, q)
    for k in range(0, len(x), 5):
        want, seen = 0, set()
        for a, b in zip(i, j):
            if ln.rx[a] <= x[k] <= ln.rx[b]:
                by = [s for s in range(len(ln.sx)) if ln.live[s, a] and ln.live[s, b]
                      and twostation.shots_used(ln.sx[s], ln.rx[a], ln.rx[b], q)]
                want += len(by) >= q.min_shots
                seen.update((s, a, b) for s in by)
        assert count[k] == want
        assert sum(geometry.receivers_used(s, x[k], "cwtcc", q)[1] for s in p.active()) == len(seen)


def test_cmp_gather_moves_out(base):
    """Correlated traces arrive later at larger spacings, at a surface-wave speed."""
    ln = line.build(base)
    sp, t, d = imaging.cmp_gather(ln, 48.0, base.image)
    peak = t[d.argmax(axis=1)]
    assert np.all(np.diff(sp) > 0) and d.shape == (len(sp), len(t))
    # the envelope travels at group velocity, which is below the phase velocity here
    assert 110 < 1 / np.polyfit(sp, peak, 1)[0] < 260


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


def walk_away(s, near=5, n=24):
    """The section of n receivers that starts `near` metres after the source."""
    x = s.rx[s.rx >= s.sx + near - 1e-6][:n]
    return Ensemble(s, x[0], x[-1])


@pytest.mark.parametrize("method", METHODS)
def test_whole_chain_and_file(tmp_path, method):
    """Demo line through one method, inversion, saving and export."""
    p = demo_project()
    p.method, p.image.step, p.image.resamples = method, 24.0, 10
    if method == "single":
        p.ensembles = [walk_away(p.shots[k]) for k in (1, 7, 12)]
    seen = []
    tasks.apply_images(p, tasks.make_images(p, lambda a, b: seen.append(a)))
    # CWTCC counts pairs, then frequencies
    assert seen[-1] == (len(p.freqs) if method == "cwtcc" else len(p.positions)) and not p.images_stale
    tasks.apply_profiles(p, tasks.make_profiles(p))
    q = p.positions[0]
    v = np.median(q.profile.vs, axis=0)
    assert abs(v[q.profile.z < 3].mean() / 180 - 1) < 0.12
    assert np.nanmedian(np.abs(q.profile.fit[0] / synth.curve(synth.LEFT, p.freqs) - 1)) < 0.04
    p.positions[1].use = False
    f = str(tmp_path / "line.swd")
    p.save(f)
    r = Project.load(f)
    assert r.method == method and not r.images_stale and not section.stale(r) and not r.positions[1].use
    assert np.array_equal(r.positions[0].curve.pick, q.curve.pick)
    r.positions[0].curve.pick[20] += 9
    assert section.stale(r) == {0} and r.positions[0].curve.edited
    names = section.export(r, str(tmp_path / "out"))
    assert all((tmp_path / "out" / n).stat().st_size > 100 for n in names)
    # the other method's own setting changes nothing here, and its results are separate
    setattr(r.image, "bin_width" if method == "zone" else "zone_length", 9.0)
    if method != "cwtcc":
        r.image.tomo_smooth += 1
    assert not r.images_stale
    s = r.ensembles[0].shot if method == "single" else r.shots[0]
    s.dead[np.flatnonzero(s.rx > s.sx + 10)[0]] = True
    assert r.images_stale
    r.method = "cmpcc" if method == "zone" else "zone"
    assert r.positions == []


# ---- One Ensemble ----

def test_one_ensemble_is_one_moving_zone_shot(base):
    """The same traces of one shot give the same image as Moving Zone makes for that shot."""
    p = copy.copy(base)
    e = Ensemble(p.shots[2], 10.0, 33.0)
    p.method, p.ensembles, p.image = "single", [e], replace(p.image, resamples=5)
    q = tasks.make_images(p).positions[0]
    ln, v = line.build(p), np.arange(p.image.vmin, p.image.vmax + p.image.dv / 2, p.image.dv)
    im, ids, _ = m.zone_images(ln, 21.5, 23.0, v, 0, 1e3)
    assert q.x == 21.5 and np.allclose(q.curve.image, im[list(ids).index(2)])
    assert q.curve.length == 23 and q.curve.spacing == 1 and q.curve.count == 24 and (q.curve.sd > 0).any()


def test_default_section_is_the_longest_side():
    """Without limits: every trace from the source to the far end, or the whole record if the source is not inside it."""
    rx = np.arange(24.0)
    def used(sx, dead=()):
        s = Shot("s", np.ones((24, 10)), 0.001, 0.0, rx, 0 * rx, sx)
        s.dead[list(dead)] = True
        return Ensemble(s).span()
    assert used(-5.0) == used(0.0) == used(30.0) == used(np.nan) == (0, 23)
    assert used(5.5) == (6, 23) and used(16.0) == (0, 16)
    assert used(11.5) == (12, 23) and used(11.5, dead=(20,)) == (0, 11)
    assert used(12.5, dead=(0, 1, 2)) == (13, 23)


def test_prepared_gathers():
    """One file is one profile: offsets in the file, the place on the line typed in. Sections may differ in length."""
    p = Project()
    d, dt, rx, sx = synth.make(noise=1.0)
    for k, (i, n, at) in enumerate(((1, 24, 10.0), (2, 48, 20.0), (3, 24, 30.0), (4, 24, 30.0))):
        on = np.flatnonzero(rx >= sx[i] + 5)[:n]
        p.shots.append(Shot(f"g{k}", d[i][on], dt, 0.0, rx[on] - sx[i], 0 * rx[on], 0.0))
        p.ensembles.append(Ensemble(p.shots[-1], at=at))
    p.method = "single"
    p.image.fmin, p.image.vmax, p.image.resamples = 12.0, 520.0, 3
    x, n = geometry.coverage(p)
    assert x.tolist() == [10, 20, 30, 30] and n.tolist() == [24, 48, 24, 24]
    tasks.apply_images(p, tasks.make_images(p))
    assert [(q.x, q.use, q.curve.length) for q in p.positions] == [(10, True, 23), (20, True, 47), (30, True, 23), (30, False, 23)]
    assert p.made_with["step"] == 10
    depth = [inversion.inputs(p, q)[3] for q in p.positions]
    assert depth == [11.5, 23.5, 11.5, 11.5]
    # only the chosen records and sections count for "out of date"
    p.image.min_offset += 1
    assert not p.images_stale
    p.ensembles[1].hi = 40.0
    assert p.images_stale
    p.ensembles[1].hi = None
    # profiles of different depth join in one section, and each stops at its own depth limit
    from maswapp.core.project import Profile
    for q, h in zip(p.positions, depth):
        z = np.arange(0.25, h, 0.5)
        q.profile = Profile(z, np.tile(200 + z, (3, 1)), np.empty((0, 0)), 0.5, "", h - 1)
    x, z, v, _ = section.between(p)
    near = lambda a: v[:, np.abs(x - a).argmin()]
    assert z[np.isfinite(near(20))].max() > 21 and z[np.isfinite(near(10))].max() < 11.5
    assert np.nanmax(np.abs(near(20)[z > 0.25] - 200 - z[z > 0.25])) < 1


def test_offsets_in_the_header(tmp_path):
    """A prepared SEG-Y gather without coordinates still has its offsets, unless they were rounded."""
    from obspy import Stream, Trace
    from obspy.io.segy.segy import SEGYTraceHeader
    for name, off in (("even", [5, 6, 7, 8, 9]), ("rounded", [5, 6, 8, 9, 11])):
        st = Stream()
        for d in off:
            t = Trace(np.random.default_rng(d).standard_normal(200).astype(np.float32), dict(delta=0.001))
            t.stats.segy = {"trace_header": SEGYTraceHeader()}
            t.stats.segy.trace_header.distance_from_center_of_the_source_point_to_the_center_of_the_receiver_group = d
            st.append(t)
        st.write(str(tmp_path / f"{name}.sgy"), format="SEGY", data_encoding=5)
    (a,), _, note = importers.read_files([str(tmp_path / "even.sgy")])
    assert a.rx.tolist() == [5, 6, 7, 8, 9] and a.sx == 0 and "only the distance" in note
    (b,), _, note = importers.read_files([str(tmp_path / "rounded.sgy")])
    assert not b.located and note == ""


def test_source_inside_the_section(base):
    """Both sides are used, compared with each other, and the longest wavelength follows the distances."""
    p = copy.copy(base)
    s = p.shots[len(p.shots) // 2]
    p.method, p.ensembles, p.image = "single", [Ensemble(s, s.rx.min(), s.rx.max())], replace(p.image, resamples=3)
    c = tasks.make_images(p).positions[0].curve
    assert c.forward is not None and c.reverse is not None and c.length == np.ptp(np.abs(s.rx - s.sx)) < np.ptp(s.rx)
    p.ensembles = [Ensemble(s, 0.0, 3.0)]
    with pytest.raises(ValueError, match="live receivers"):
        tasks.make_images(p)
    p.ensembles = []
    with pytest.raises(ValueError, match="at least one"):
        tasks.make_images(p)


# ---- two-station CWTCC (Ikeda and Tsuji, 2020) ----

def test_phase_misfit_minimum():
    """The quick search comes within 0.5% of the smallest misfit of equation 6, also when a third of the window is noise."""
    rng = np.random.default_rng(0)
    weight = rng.random((60, 20))
    weight /= weight.sum(axis=0)
    true = rng.random(20)
    ratio = np.exp(-2j * np.pi * (true + 0.03 * rng.standard_normal((60, 20))))
    ratio[:20] = np.exp(2j * np.pi * rng.random((20, 20)))
    got, trial = twostation.best_cycles(weight, ratio), np.arange(0, 1, 0.001)
    for k in range(20):
        of = lambda cycles: twostation.misfit(weight[:, k], ratio[:, k], cycles)
        assert of(got[k:k + 1])[0] <= of(trial).min() * 1.005


def test_pair_across_a_change():
    """A pair across the step of the demo line sees the average slowness between its stations, in spite of
    an earlier wave as strong as the surface wave that a time window must keep out."""
    d, dt, rx, sx = synth.make(noise=0.5)
    t = np.arange(d.shape[2]) * dt
    for a, x0 in zip(d, sx):
        early = 0.05 + np.abs(rx - x0)[:, None] / 1500
        a += np.abs(a).max(axis=1, keepdims=True) * (1 - 2 * (np.pi * 40 * (t - early)) ** 2) * np.exp(-(np.pi * 40 * (t - early)) ** 2)
    p = Project([Shot(f"r{i}", a, dt, 0.0, rx, 0 * rx, float(x)) for i, (a, x) in enumerate(zip(d, sx))])
    geometry.suggest(p)
    p.image = q = replace(p.image, fmin=12.0, fmax=50.0, resamples=0)
    ln, wide = line.build(p), line.build(replace(p, image=twostation.band(q)))
    i, j = np.array([40]), np.array([56])
    got = twostation.midpoint_group(ln, wide, twostation.wavelets(ln.freqs, wide, q), (i, j), q, V)
    true = 2 / (1 / synth.curve(synth.LEFT, ln.freqs) + 1 / synth.curve(synth.RIGHT, ln.freqs))
    c = got.curves[0, 0]
    ok = np.isfinite(c)
    lam = c[ok] * 1.0 / ln.freqs[ok]
    assert ok.sum() > 15 and lam.min() > 16 / 3 and lam.max() < 32        # equation 10
    assert np.median(np.abs(c / true - 1)[ok]) < 0.02 and np.abs(c / true - 1)[ok].max() < 0.06


def test_tomography_finds_change_and_ignores_strays():
    lo, hi = np.triu_indices(97, 1)
    keep = (hi - lo >= 6) & (hi - lo <= 23)
    lo, hi = lo[keep].astype(float), hi[keep].astype(float)
    left = (np.minimum(hi, 48) - lo).clip(0)
    c = (hi - lo) / (left / 250 + (hi - lo - left) / 180)
    rng = np.random.default_rng(0)
    c *= 1 + 0.01 * rng.standard_normal(len(c))
    c[rng.random(len(c)) < 0.1] *= 1.5
    out = twostation.tomography(lo, hi, np.array([c, np.full(len(c), np.nan)]).T, np.arange(97.0), 8.0)
    assert np.allclose(out[:42, 0], 250, rtol=0.03) and np.allclose(out[54:, 0], 180, rtol=0.03)
    assert np.isnan(out[:, 1]).all()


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
    p = Project()
    p.made_with["step"] = 4.0
    for i, v in enumerate((200.0, 300.0, 300.0, 400.0)):
        q = Profile(z, np.tile(v + 5 * z, (3, 1)), np.empty((0, 0)), 0.5, "", 10.0 if i else 6.0)
        p.positions.append(Position(4.0 * i, None, q, use=i != 2))
    x, d, vs, spread = section.between(p)
    at = lambda a, b: vs[np.abs(d - b).argmin(), np.abs(x - a).argmin()]
    assert abs(at(0, 3) - 215) < 9 and abs(at(2, 3) - 265) < 9 and abs(at(4, 3) - 315) < 9
    assert np.isnan(at(0, 8)) and np.isfinite(at(4, 8)) and np.isnan(at(8, 3)) and abs(at(12, 3) - 415) < 9
    assert np.isnan(section.grid(p)[2][:, 2]).all()
    del p.positions[1:]
    assert np.isfinite(section.between(p)[2]).any()


def test_smoothed_section():
    """Blurs what is there, keeps blanks blank and an even section even."""
    x, z = np.arange(0, 40, 4.0), np.arange(0.25, 10, 0.5)
    v = np.full((len(z), len(x)), 200.0)
    v[12:, 3] = np.nan
    assert np.allclose(section.smooth(x, z, v, 4.0, 1.0), v, equal_nan=True)
    v[:, 5:] = 300
    v[8:, :3] = 260
    s = section.smooth(x, z, v, 4.0, 1.0)
    assert np.array_equal(np.isnan(s), np.isnan(v)) and 200 < s[0, 4] < 250 < s[0, 5] < 300
    assert np.isnan(section.smooth(x, z, v * np.nan, 4.0, 1.0)).all()
    # each direction on its own, and none
    assert np.allclose(section.smooth(x, z, v, 0, 0), v, equal_nan=True)
    assert np.allclose(section.smooth(x, z, v, 0, 1.0)[:, 5:], 300) and section.smooth(x, z, v, 0, 1.0)[7, 0] > 201
    assert np.allclose(section.smooth(x, z, v, 4.0, 0)[0], section.smooth(x, z, v, 4.0, 0)[7])


@pytest.fixture(scope="module")
def imaged():
    p = demo_project()
    p.image.step, p.image.resamples = 24.0, 5
    tasks.apply_images(p, tasks.make_images(p))
    return p


def test_vs_before_inversion(imaged):
    """Each usable phase velocity stands at a third of its wavelength."""
    z, v = inversion.from_picks(imaged, imaged.positions[0])
    c, ok = inversion.inputs(imaged, imaged.positions[0])[:2]
    assert len(z) == ok.sum() and (np.diff(z) >= 0).all()
    assert np.allclose(np.sort(c[ok] / imaged.freqs[ok] / 3), z) and np.allclose(np.sort(c[ok]), np.sort(v))


def test_inversion_reports_its_steps(imaged):
    """Watching changes nothing in the result, the best model only gets better, and the last news is the profile."""
    news = []
    seen = tasks.make_profiles(imaged, only=[0], live=lambda i, now: news.append((i, now)), first=0)
    plain = tasks.make_profiles(imaged, only=[0])
    assert np.array_equal(seen[0].vs, plain[0].vs) and seen[0].misfit == plain[0].misfit
    assert {i for i, _ in news} == {0} and news[-1][1] is seen[0]
    steps = [now for _, now in news[:-1]]
    fits = [float(s.said.split()[-1]) for s in steps if s.said.startswith("Searching")]
    assert len(fits) > 2 and fits == sorted(fits, reverse=True)
    assert all(s.vs.shape in ((1, len(s.z)), (3, len(s.z))) and len(s.fit) == len(imaged.freqs) for s in steps)
    assert len(tasks.make_profiles(imaged, only=[0], live=lambda *_: None)) == 1


def test_opens_format_1(tmp_path):
    """Files of the first versions held both methods at each position."""
    import json
    import zipfile
    p = demo_project()
    p.image.step, p.image.resamples = 36.0, 3
    for k in IMAGED:
        p.method = k
        tasks.apply_images(p, tasks.make_images(p))
    f = str(tmp_path / "new.swd")
    p.save(f)
    old = str(tmp_path / "old.swd")
    with zipfile.ZipFile(f) as a, zipfile.ZipFile(old, "w") as b:
        meta = json.loads(a.read("project.json"))
        r = meta.pop("results")
        meta.pop("method")
        meta.update(format=1, images_key="x", made_with=r["zone"]["made_with"], spacing=1.0, positions=[
            dict(x=row["x"], curves={k: r[k]["positions"][i]["curve"] for k in IMAGED}, profiles={})
            for i, row in enumerate(r["zone"]["positions"])])
        b.writestr("project.json", json.dumps(meta))
        for n in a.namelist():
            part = n[:-4].split(".")
            if len(part) == 2 and part[0] == "cmpcc":
                continue
            if part[0] in IMAGED:
                n2 = part[1] if len(part) == 2 else f"p{part[1]}.curves.{part[0]}.{part[3]}"
                b.writestr(n2 + ".npy", a.read(n))
            elif n.endswith(".npy"):
                b.writestr(n, a.read(n))
    q = Project.load(old)
    for k in IMAGED:
        assert [c.x for c in q.results[k].positions] == [c.x for c in p.results[k].positions]
        assert np.array_equal(q.results[k].positions[1].curve.pick, p.results[k].positions[1].curve.pick)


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


FILTERS = [dict(kind="band", f_low=8.0, f_high=70.0), dict(average=True), dict(wavelet=True), dict(fk=True, fk_slow=90.0),
           dict(agc=True)]


@pytest.mark.parametrize("on", FILTERS, ids=lambda d: next(iter(d)))
def test_filters_keep_curve(on):
    """No filter may move the curve: all of them have to leave the phase of the surface wave alone."""
    p = flat(noise=2.0)
    for k, v in on.items():
        setattr(p.prep, k, v)
    f, c = curves(p)
    ok = f > 14                                 # below, the zone holds little over one wavelength
    for method in IMAGED:
        assert np.allclose(c[method].pick[ok], synth.curve(synth.LEFT, f)[ok], rtol=0.04)


def test_frequency_filter():
    t = np.arange(2000) * 0.001
    tone = {f: np.sin(2 * np.pi * f * t)[None] for f in (10, 30, 50)}
    prep = Project().prep
    prep.f_low, prep.f_high, prep.slope = 20.0, 40.0, 0.2
    for kind, kept in (("low", (10, 30)), ("high", (30, 50)), ("band", (30,)), ("reject", (10, 50)), ("off", (10, 30, 50))):
        prep.kind = kind
        for f, d in tone.items():
            out = preprocess.frequency_filter(d, 0.001, prep)[0, 500:1500]
            assert np.allclose(out, d[0, 500:1500] if f in kept else 0, atol=0.03), (kind, f)


def test_wavelet_lowers_noise():
    rng = np.random.default_rng(0)
    d, *_ = synth.make(noise=0, shots=[-5.0])
    d = d[0] / np.abs(d[0]).max(axis=1, keepdims=True)
    noisy = d + 0.1 * rng.standard_normal(d.shape)
    assert np.std(preprocess.denoise(noisy, "sym", 4, 4, 0.5) - d) < 0.5 * np.std(noisy - d)
    assert np.allclose(preprocess.denoise(noisy, "db", 3, 5, 0), noisy)


def test_fk_removes_fast_and_returning_waves():
    p = flat(noise=0, shots=[-5.0])
    s = p.shots[0]
    pulse = lambda at: np.exp(-((s.times[None] - at[:, None]) / 0.008) ** 2) * np.cos(2 * np.pi * 30 * (s.times[None] - at[:, None]))
    clean, x = s.data.astype(float).copy(), s.rx
    top = np.abs(clean).max()
    far = slice(10, 86)                                             # ends of a spread always keep some of it
    for wave in (pulse(0.1 + x / 2500), pulse(0.9 - x / 200)):      # a fast one, and one that comes back
        s.data = (clean + top * wave).astype(np.float32)
        out = preprocess.fk_filter(s.signal(), s, 90, 800)
        rest = preprocess.fk_filter(clean, s, 90, 800)
        assert np.std((out - rest)[far]) < 0.35 * np.std(top * wave[far])
    s.rx = s.rx ** 1.2
    p.prep.fk = True
    assert "uneven" in preprocess.fk_problem(s) and preprocess.notes(p)


def test_agc_and_average():
    d = np.random.default_rng(0).standard_normal((2, 4000)) * np.linspace(1, 50, 4000)
    a = preprocess.agc(d, 201)
    assert np.isclose(np.std(a[:, 200:600]), np.std(a[:, -600:-200]), rtol=0.15)
    assert not preprocess.agc(np.zeros((1, 100)), 11).any()


def test_hand_mute_time_shift_and_file(tmp_path):
    p = flat(shots=[-5.0, 50.5])
    p.image.mute = True
    a, b = p.shots
    by_speed = preprocess.mute(a, p.image)
    preprocess.draw_by_hand(a, p.image)
    inside = (a.times > 0.03) & (a.times < 0.96)        # at the ends of the record nothing fades
    assert np.allclose(preprocess.mute(a, p.image)[:, inside], by_speed[:, inside], atol=0.02)
    a.top[:, 1] = 0.3
    assert not preprocess.run(a, p.prep, p.image)[:, a.times < 0.29].any()
    b.shift, b.filtered, p.prep.kind = 0.02, False, "band"
    assert np.isclose(b.times[0], 0.02)
    assert np.array_equal(preprocess.run(b, Project().prep, p.image), preprocess.run(b, p.prep, p.image))
    key, f = p.current_images_key(), str(tmp_path / "a.swd")
    p.save(f)
    q = Project.load(f)
    assert q.current_images_key() == key and q.prep == p.prep and np.array_equal(q.shots[0].top, a.top)
    q.prep.f_low += 1
    assert q.current_images_key() != key
    key = q.current_images_key()
    q.prep.agc_window += 1                  # belongs to a filter that is off
    assert q.current_images_key() == key


def test_stack_and_subtract_with_shift():
    p = flat(noise=0, shots=[-5.0, -5.0, 20.5])
    a, b, c = p.shots
    b.data = -np.roll(a.data, 7, axis=1)
    b.t0 = 0.003                            # 3 of the 7 samples are known from the header
    assert geometry.comparable(a, b)
    # b lies 7 + 3 samples late and has the opposite polarity
    assert np.isclose(geometry.similarity(a, b, -0.010), -1, atol=0.01)
    new = geometry.add(p, a, b, -0.010, -1)
    assert p.shots[0] is new and not a.use and not b.use
    assert np.allclose(new.data[:, 50:900], 2 * a.signal()[:, 50:900], atol=1e-3 * np.abs(a.data).max())


def test_combine_spreads():
    p = flat(noise=0, shots=[-5.0, -5.0])
    p.shots[1].data = p.shots[0].data
    whole = p.shots[0].signal()
    for s, part in zip(p.shots, (slice(0, 50), slice(48, 96))):
        for k in ("data", "rx", "rz", "dead", "flip"):
            setattr(s, k, getattr(s, k)[part])
    p.shots[0].dead[49] = True              # the second spread has this station alive
    assert geometry.combine_spreads(p) == 1
    new, = p.active()
    assert np.array_equal(new.rx, np.arange(96.0)) and not new.dead.any()
    assert np.allclose(new.data, whole, atol=1e-3 * np.abs(whole).max())
