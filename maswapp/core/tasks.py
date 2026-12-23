"""Imaging and inversion on several processor cores, with progress and cancelling."""
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict

import numpy as np

from . import geometry, imaging, inversion, line as lines
from .project import METHODS

_LINE = None


def _start(line):
    global _LINE
    _LINE = line


def _image(args):
    return imaging.image_position(_LINE, *args)


def _invert(args):
    return inversion.run(*args)


def _invert_line(args):
    return inversion.run_line(*args)


def cores():
    return max(1, min(8, (os.cpu_count() or 2) - 1))


def _pool(n, line=None):
    # "spawn" behaves the same on Windows, macOS and Linux, and is safe beside Qt's threads
    return ProcessPoolExecutor(min(cores(), max(n, 1)), multiprocessing.get_context("spawn"), _start, (line,))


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
    """Both methods along the line. Returns a dict for apply_images(), or None if cancelled."""
    key, p = project.current_images_key(), project.image
    bad = p.problems()
    if bad:
        raise ValueError(" ".join(bad))
    if not project.active():
        raise ValueError("No shot has a complete geometry yet.")
    line = lines.build(project)
    vels = np.arange(p.vmin, p.vmax + p.dv / 2, p.dv)
    xs, dx = geometry.positions(line.rx, p), project.receiver_spacing()
    if len(xs) == 0:
        raise ValueError("The zone is longer than the line. Choose a shorter zone.")
    made = asdict(p)
    out = _run(_pool(len(xs), line), _image, [(x, p, vels, dx) for x in xs], progress, cancelled)
    if out is None:
        return None
    out = [q for q in out if q.curves]
    if not out:
        raise ValueError("No position has enough shots. Lower the least number of shots, or widen the offsets.")
    return dict(positions=out, freqs=line.freqs, vels=vels, images_key=key, made_with=made, spacing=dx)


def apply_images(project, result):
    for k, v in result.items():
        setattr(project, k, v)


def make_profiles(project, only=None, progress=lambda a, b: None, cancelled=lambda: False):
    """Invert every curve (or the positions in `only`). Returns {(position, method): Profile}."""
    bad = project.invert.problems()
    if bad:
        raise ValueError(" ".join(bad))
    s, keys, pos = project.invert, inversion.keys(project), project.positions
    where = [(i, m) for m in METHODS for i in inversion.usable(project, m) if only is None or i in only]
    if not where:
        raise ValueError("No curve has the 8 usable picks an inversion needs.")
    inp = {w: inversion.inputs(project, pos[w[0]], w[1]) for w in where}
    if s.engine == "smooth":
        groups = [g for g in ([w for w in where if w[1] == m] for m in METHODS) if g]
        jobs = [(project.freqs, [pos[i].x for i, _ in g], [inp[w] for w in g], s, [keys[w] for w in g]) for g in groups]
        out = _run(_pool(len(jobs)), _invert_line, jobs, progress, cancelled)
        return None if out is None else {w: r for g, rs in zip(groups, out) for w, r in zip(g, rs)}
    out = _run(_pool(len(where)), _invert, [(project.freqs, inp[w], s, keys[w]) for w in where], progress, cancelled)
    return None if out is None else dict(zip(where, out))


def apply_profiles(project, result, only=None):
    for i, pos in enumerate(project.positions):
        if only is None or i in only:
            pos.profiles = {m: result[i, m] for m in METHODS if (i, m) in result}
