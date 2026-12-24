"""Imaging and inversion on several processor cores, with progress and cancelling."""
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace

import numpy as np

from . import geometry, imaging, inversion, line as lines, twostation
from .project import Results, TITLES

# one thread per worker process: the processes already fill the cores, and more threads only wait for each
# other. Set for the workers, which read it when they start
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

_LINE = _WIDE = _WAVELETS = None


def _start(line, wide=None, p=None):
    global _LINE, _WIDE, _WAVELETS
    _LINE, _WIDE = line, wide
    if wide is not None:
        _WAVELETS = twostation.wavelets(line.freqs, wide, p)


def _image(args):
    return imaging.image_position(_LINE, *args)


def _pairs(args):
    return twostation.midpoint_group(_LINE, _WIDE, _WAVELETS, *args)


def _map(args):
    return twostation.tomography(*args)


def _invert(args):
    return inversion.run(*args)


def cores():
    return max(1, min(8, (os.cpu_count() or 2) - 1))


def _pool(n, *start):
    # "spawn" behaves the same on Windows, macOS and Linux, and is safe beside Qt's threads
    return ProcessPoolExecutor(min(cores(), max(n, 1)), multiprocessing.get_context("spawn"), _start, start or (None,))


def _run(pool, fn, jobs, progress, cancelled):
    out = [None] * len(jobs)
    with pool:
        todo = {pool.submit(fn, j): i for i, j in enumerate(jobs)}
        for n, done in enumerate(as_completed(todo), 1):
            if cancelled():
                pool.shutdown(wait=False, cancel_futures=True)
                return None
            out[todo[done]] = done.result()
            progress(n, len(jobs))
    return out


def make_images(project, progress=lambda a, b: None, cancelled=lambda: False):
    """The method in use, along the line. Returns Results for apply_images(), or None if cancelled."""
    key, p = project.current_images_key(), project.image
    bad = p.problems() + project.prep.problems()
    if bad:
        raise ValueError(" ".join(bad))
    if not project.active():
        raise ValueError("No shot has a complete geometry yet.")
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


def apply_images(project, result):
    project.results[project.method] = result


def make_profiles(project, only=None, progress=lambda a, b: None, cancelled=lambda: False):
    """Invert every curve (or the positions in `only`). Returns {position: Profile}."""
    bad = project.invert.problems()
    if bad:
        raise ValueError(" ".join(bad))
    inp = {i: inversion.inputs(project, q) for i, q in enumerate(project.positions) if only is None or i in only}
    where = [i for i, v in inp.items() if v[1].sum() >= 8]
    if not where:
        raise ValueError("No curve has the 8 usable picks an inversion needs.")
    jobs = [(project.freqs, inp[i], project.invert, inversion.key(project, project.positions[i])) for i in where]
    out = _run(_pool(len(where)), _invert, jobs, progress, cancelled)
    return None if out is None else dict(zip(where, out))


def apply_profiles(project, result, only=None):
    for i, pos in enumerate(project.positions):
        if only is None or i in only:
            pos.profile = result.get(i)
