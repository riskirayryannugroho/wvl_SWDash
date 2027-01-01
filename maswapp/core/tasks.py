"""Imaging and inversion on several processor cores, with progress and cancelling."""
import multiprocessing
import os
import queue
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, dataclass, replace

import numpy as np

from . import geometry, imaging, inversion, line as lines, twostation
from .project import Results, TITLES

# one thread per worker process: the processes already fill the cores, and more threads only wait for each
# other. Set for the workers, which read it when they start
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

_LINE = _WIDE = _WAVELETS = _NEWS = None


@dataclass
class Step:
    """What the inversion of one position has found so far."""
    said: str
    z: np.ndarray       # depths, m
    vs: np.ndarray      # (1, nz) the best model yet, or (3, nz) the 16, 50 and 84% values of the models that fit
    fit: np.ndarray     # its curve at the frequencies of the project; NaN outside the band


def _start(line, wide=None, p=None):
    global _LINE, _WIDE, _WAVELETS
    _LINE, _WIDE = line, wide
    if wide is not None:
        _WAVELETS = twostation.wavelets(line.freqs, wide, p)


def _image(args):
    return imaging.image_position(_LINE, *args)


def _single(args):
    return imaging.image_ensemble(*args)


def _pairs(args):
    return twostation.midpoint_group(_LINE, _WIDE, _WAVELETS, *args)


def _map(args):
    return twostation.tomography(*args)


def _listen(news):
    global _NEWS
    _NEWS = news
    news.cancel_join_thread()       # news nobody reads any more must not keep a finished process alive


def _invert(args):
    i, *args = args
    return inversion.run(*args, report=_NEWS and (lambda *a: _NEWS.put((i, Step(*a)))))


def cores():
    return max(1, min(8, (os.cpu_count() or 2) - 1))


# "spawn" behaves the same on Windows, macOS and Linux, and is safe beside Qt's threads
_SPAWN = multiprocessing.get_context("spawn")


def _pool(n, *start, prepare=_start):
    return ProcessPoolExecutor(min(cores(), max(n, 1)), _SPAWN, prepare, start or (None,))


def _run(pool, fn, jobs, progress, cancelled, watch=lambda finished: None):
    """watch: called about ten times a second with the (job number, result) that came in since the last call."""
    out = [None] * len(jobs)
    with pool:
        todo = {pool.submit(fn, j): i for i, j in enumerate(jobs)}
        while todo:
            finished = []
            for done in wait(todo, 0.1, FIRST_COMPLETED).done:
                i = todo.pop(done)
                out[i] = done.result()
                finished.append((i, out[i]))
                progress(len(jobs) - len(todo), len(jobs))
            if cancelled():
                pool.shutdown(wait=False, cancel_futures=True)
                return None
            watch(finished)
    return out


def make_images(project, progress=lambda a, b: None, cancelled=lambda: False):
    """The method in use, along the line. Returns Results for apply_images(), or None if cancelled."""
    key, p = project.current_images_key(), project.image
    bad = p.problems() + project.prep.problems()
    if bad:
        raise ValueError(" ".join(bad))
    if not project.active():
        raise ValueError("No shot has a complete geometry yet.")
    if project.method == "single":
        return _make_single(project, key, progress, cancelled)
    line = lines.build(project)
    vels = np.arange(p.vmin, p.vmax + p.dv / 2, p.dv)
    if project.method == "cwtcc" and not 0 < p.min_spacing <= p.max_spacing:
        raise ValueError("The smallest pair spacing must be above 0 and at most the largest.")
    xs, dx = geometry.positions(line.rx, p, project.method), project.receiver_spacing()
    if len(xs) == 0:
        raise ValueError(f"The {'zone' if project.method == 'zone' else 'largest pair spacing'} is longer than the line. Make it shorter.")
    made = asdict(p)
    if project.method == "cwtcc":
        wide = lines.build(replace(project, image=twostation.band(p, 0.5 / max(s.dt for s in project.active()))))
        jobs = [(ij, p, vels) for ij in twostation.groups(line.rx, p)]
        out = _run(_pool(len(jobs), line, wide, p), _pairs, jobs, progress, cancelled)
        got = [g for g in out or [] if g is not None]
        if got:
            jobs = twostation.maps_input(line.rx, got, p, dx)
            out = _run(_pool(len(jobs)), _map, jobs, progress, cancelled)
        if got and out is not None:
            out = twostation.assemble(line, got, out, xs, p, vels, dx)
    else:
        out = _run(_pool(len(xs), line), _image, [(x, project.method, p, vels, dx) for x in xs], progress, cancelled)
    if out is None:
        return None
    out = [q for q in out if q]
    if not out:
        raise ValueError(f"No position has enough shots for {TITLES[project.method]}. Lower the least number of shots, or widen the offsets.")
    return Results(out, line.freqs, vels, key, made, dx)


def _make_single(project, key, progress, cancelled):
    p, chosen = project.image, project.chosen()
    if not chosen:
        raise ValueError("Add at least one ensemble first.")
    bad = [t for t in (e.problem(p.min_receivers) for e in chosen) if t]
    if bad:
        raise ValueError("\n".join(bad[:8]) + (f"\n…and {len(bad) - 8} more" if len(bad) > 8 else ""))
    freqs, vels = np.arange(p.fmin, p.fmax + p.df / 2, p.df), np.arange(p.vmin, p.vmax + p.dv / 2, p.dv)
    spec, jobs = {}, []
    for e in chosen:
        s, on = e.shot, e.traces()
        if id(s) not in spec:
            spec[id(s)] = lines.spectra(s, project.prep, p, freqs)[0]
        jobs.append((e.x, e.span(), s.name, spec[id(s)][on], (s.rx - s.sx)[on], freqs, p, vels))
    out = _run(_pool(len(jobs)), _single, jobs, progress, cancelled)
    if out is None:
        return None
    out.sort(key=lambda q: q.x)
    taken = set()
    for q in out:                       # a section has room for one profile per place: the first one added
        q.use = round(q.x, 2) not in taken
        taken.add(round(q.x, 2))
    made, xs = asdict(p), sorted(taken)
    made["step"] = float(np.median(np.diff(xs))) if len(xs) > 1 else out[0].curve.hi - out[0].curve.lo
    return Results(out, freqs, vels, key, made, project.receiver_spacing())


def apply_images(project, result):
    project.results[project.method] = result


def make_profiles(project, only=None, progress=lambda a, b: None, cancelled=lambda: False, live=None, first=None):
    """Invert every curve (or the positions in `only`). Returns {position: Profile}.

    live(position, Step or finished Profile): called with the latest state of each position being
    inverted, about ten times a second. first: the position to start with."""
    bad = project.invert.problems()
    if bad:
        raise ValueError(" ".join(bad))
    inp = {i: inversion.inputs(project, q) for i, q in enumerate(project.positions) if only is None or i in only}
    where = [i for i, v in inp.items() if v[1].sum() >= 8]
    if not where:
        raise ValueError("No curve has the 8 usable picks an inversion needs.")
    where.sort(key=lambda i: i != first)
    jobs = [(i, project.freqs, inp[i], project.invert, inversion.key(project, project.positions[i])) for i in where]
    if live is None:
        out = _run(_pool(len(where)), _invert, jobs, progress, cancelled)
    else:
        news, over = _SPAWN.Queue(), set()

        def watch(finished):
            latest = {}
            while True:
                try:
                    i, step = news.get_nowait()
                except queue.Empty:
                    break
                latest[i] = step
            latest.update((where[n], profile) for n, profile in finished)
            for i, state in latest.items():
                if i not in over:           # news can arrive after the result
                    live(i, state)
            over.update(where[n] for n, _ in finished)
        out = _run(_pool(len(where), news, prepare=_listen), _invert, jobs, progress, cancelled, watch)
        news.close()
    return None if out is None else dict(zip(where, out))


def apply_profiles(project, result, only=None):
    for i, pos in enumerate(project.positions):
        if only is None or i in only:
            pos.profile = result.get(i)
