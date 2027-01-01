"""Filling, checking and summarising the geometry."""
from collections import defaultdict

import numpy as np

from . import twostation
from .line import Line
from .project import LENGTH


def fill_receivers(shots, first, spacing, move=0.0, every=1):
    """Even spacing; for roll-along the spread moves by `move` metres after `every` shots."""
    for i, s in enumerate(shots):
        s.rx = first + move * (i // max(every, 1)) + np.arange(len(s.rx)) * float(spacing)


def fill_sources(shots, first, step, repeats=1):
    """Even spacing; `repeats` records in a row share one position."""
    for i, s in enumerate(shots):
        s.sx = first + step * (i // max(repeats, 1))


def _peak_times(shot):
    """Time of the strongest smoothed energy on each trace: the surface wave, roughly."""
    e = shot.signal() ** 2
    n = max(3, int(0.02 / shot.dt))
    c = np.cumsum(np.pad(e, ((0, 0), (n, 0))), axis=1)
    return shot.t0 + (np.argmax(c[:, n:] - c[:, :-n], axis=1) - n / 2) * shot.dt


def _misfit(rx, sx, t):
    """Median miss of arrival = start + offset / speed, with speed free but positive."""
    d = np.abs(rx - sx)
    if np.ptp(d) == 0:
        return np.inf
    i, j = np.triu_indices(len(d), 1)
    run = d[j] - d[i]
    far = np.abs(run) > 0.3 * np.ptp(d)
    slow = max(float(np.median((t[j] - t[i])[far] / run[far])), 0.0)
    r = t - slow * d
    return float(np.median(np.abs(r - np.median(r))))


def _arrivals(s, live):
    """What the arrivals say against the positions, or "". Kept until the record changes."""
    known = (s.sx, s.dt, s.rx.tobytes(), live.tobytes(), s.flip.tobytes())
    if getattr(s, "_checked", (None,))[0] != known:
        s._checked = known, _compare_arrivals(s, live)
    return s._checked[1]


def _compare_arrivals(s, live):
    t, rx = _peak_times(s)[live], s.rx
    now = _misfit(rx[live], s.sx, t)
    # differences under 15 ms can be noise, so they never raise a warning
    if now <= 0.015:
        return ""
    if _misfit((rx.min() + rx.max() - rx)[live], s.sx, t) < 0.4 * now:
        return "Arrivals fit better with the spread reversed."
    gap = np.median(np.abs(np.diff(np.sort(rx))))
    grid = np.arange(rx.min() - gap / 2, rx.max() + gap, gap)
    fits = [_misfit(rx[live], g, t) for g in grid]
    best = int(np.argmin(fits))
    if fits[best] < 0.4 * now and abs(grid[best] - s.sx) > 3 * gap:
        return f"Arrivals suggest a source near {grid[best]:.0f} m, not {s.sx:g} m."
    return ""


def check(project):
    """Problems in plain words: list of (shot index or None, text)."""
    out, seen = [], defaultdict(list)
    for i, s in enumerate(project.shots):
        if not s.use:
            continue
        if not np.isfinite(s.sx):
            out.append((i, "The source has no position."))
        if not np.isfinite(s.rx).all():
            out.append((i, "Some receivers have no position."))
        if not s.located:
            continue
        if len(np.unique(np.round(s.rx, 3))) < len(s.rx):
            out.append((i, "Two receivers share one position."))
            continue
        seen[(round(s.sx, 3), tuple(np.round(s.rx, 3)))].append(i)
        live = ~s.dead & (s.data.std(axis=1) > 0)
        if live.sum() < 8:
            out.append((i, "Fewer than 8 live channels."))
            continue
        text = _arrivals(s, live)
        if text:
            out.append((i, text))
    for ids in seen.values():
        if len(ids) > 1:
            names = ", ".join(project.shots[k].name for k in ids[1:4])
            out.append((ids[0], f"Repeat of the same source and spread: {names}. They can be stacked."))
    return out


def stack_repeats(project):
    """Add up records with the same source, spread and sampling. Originals stay, switched off."""
    groups = defaultdict(list)
    for s in project.active():
        groups[(round(s.sx, 3), tuple(np.round(s.rx, 3)), s.data.shape, s.dt, round(s.t0 + s.shift, 6))].append(s)
    made = 0
    for same in groups.values():
        if len(same) < 2:
            continue
        ok = np.array([~s.dead for s in same])
        total = np.einsum("sc,sct->ct", ok.astype(float), np.array([s.signal() for s in same]))
        _replace(project, same, f"stack of {len(same)}", total, ~ok.any(axis=0))
        made += 1
    return made


def comparable(a, b):
    """Whether two records can be laid over each other: same spread and sampling."""
    return a is not b and a.data.shape == b.data.shape and a.dt == b.dt and a.located and b.located \
        and np.allclose(a.rx, b.rx, atol=1e-3)


def moved(shot, reference, shift=0.0):
    """Traces of a record on the time axis of a comparable one, moved later by `shift` seconds."""
    n = int(round((shot.t0 + shot.shift - reference.t0 - reference.shift + shift) / shot.dt))
    d, out = shot.signal(), np.zeros(shot.data.shape)
    nt = d.shape[1]
    if abs(n) < nt:
        out[:, max(n, 0):nt + min(n, 0)] = d[:, max(-n, 0):nt - max(n, 0)]
    return out


def similarity(a, b, shift=0.0):
    """Correlation coefficient of two comparable records over the channels live in both."""
    ok = ~a.dead & ~b.dead
    x, y = a.signal()[ok], moved(b, a, shift)[ok]
    return float((x * y).sum() / max(np.sqrt((x ** 2).sum() * (y ** 2).sum()), 1e-30))


def add(project, a, b, shift=0.0, sign=1):
    """Stack (sign 1) or subtract (sign -1) two comparable records. Originals stay, switched off."""
    dead = a.dead | b.dead if sign < 0 else a.dead & b.dead
    total = a.signal() * ~a.dead[:, None] + sign * moved(b, a, shift) * ~b.dead[:, None]
    return _replace(project, [a, b], f"{'+' if sign > 0 else '-'} {b.name}", total, dead)


def combine_spreads(project):
    """Join records with one source position but different receivers. Where receivers repeat, the first live
    one counts. Originals stay, switched off."""
    groups = defaultdict(list)
    for s in project.active():
        groups[(round(s.sx, 3), s.data.shape[1], s.dt, round(s.t0 + s.shift, 6))].append(s)
    made = 0
    for same in groups.values():
        spreads = {tuple(np.round(s.rx, 3)) for s in same}
        if len(spreads) < 2:
            continue
        rx, rz = np.concatenate([s.rx for s in same]), np.concatenate([s.rz for s in same])
        dead, d = np.concatenate([s.dead for s in same]), np.concatenate([s.signal() for s in same])
        order = np.lexsort((dead, np.round(rx, 3)))
        first = order[np.unique(np.round(rx[order], 3), return_index=True)[1]]
        _replace(project, same, f"{len(same)} spreads", d[first], dead[first], rx[first], rz[first])
        made += 1
    return made


def _replace(project, old, what, data, dead, rx=None, rz=None):
    from .project import Shot
    s = old[0]
    new = Shot(f"{s.name} ({what})", data, s.dt, s.t0, s.rx if rx is None else rx, s.rz if rz is None else rz, s.sx, s.sz,
               dead=dead, shift=s.shift, filtered=s.filtered,
               top=None if s.top is None else s.top.copy(), bottom=None if s.bottom is None else s.bottom.copy())
    for o in old:
        o.use = False
    # by identity: records hold arrays, so == does not give one answer
    project.shots.insert(next(i for i, o in enumerate(project.shots) if o is s), new)
    return new


def suggest(project):
    """Starting settings from the geometry. A place to begin, not values to trust."""
    st, dx = project.stations(), project.receiver_spacing()
    if len(st) < 4 or dx <= 0:
        return
    span = st[-1] - st[0]
    spread = np.median([np.ptp(s.rx) for s in project.active()])
    p = project.image
    length = min(23 * dx, max(span / 2, 11 * dx), spread)
    p.zone_length = p.max_spacing = round(float(length), 2)
    p.min_spacing = round(float(min(6 * dx, length)), 2)
    p.tomo_smooth = round(float(length) / 2, 2)
    p.step = round(max(dx, dx * round(length / dx / 6)), 2)
    p.bin_width = round(2 * dx, 2)
    p.min_offset = round(max(4 * dx, 4.0) if dx < 1.5 else 3 * dx, 2)
    p.max_offset = round(2 * length, 2)
    p.min_receivers = min(8, max(4, int(length / dx * 0.5)))


def receivers_used(shot, x, method, p):
    """Channels of one record that count at position x (bool), and how many trace pairs that is.
    Follows the same rules as the processing in methods.py. p is an ImageSettings."""
    d, live = np.abs(shot.rx - shot.sx), ~shot.dead
    none = np.zeros(len(shot.rx), bool)
    if method == "zone":
        z = live & (np.abs(shot.rx - x) <= p.zone_length / 2 + 1e-6)
        if z.sum() < p.min_receivers or shot.rx[z].min() < shot.sx < shot.rx[z].max():
            return none, 0
        return (z, 0) if p.min_offset <= d[z].min() <= p.max_offset else (none, 0)
    reach = p.max_spacing if method == "cwtcc" else (p.max_spacing + p.bin_width) / 2
    near = np.flatnonzero(live & (np.abs(shot.rx - x) <= reach + 1e-6))
    near = near[np.argsort(shot.rx[near])]
    a, b = np.triu_indices(len(near), 1)
    i, j = near[a], near[b]
    lo, hi, first = shot.rx[i], shot.rx[j], np.minimum(d[i], d[j])
    if method == "cwtcc":
        ok = (lo <= x) & (hi >= x) & (hi - lo >= p.min_spacing - 1e-6) & (hi - lo <= p.max_spacing + 1e-6)
        ok &= twostation.shots_used(shot.sx, lo, hi, p)
        none[i[ok]] = none[j[ok]] = True
        return none, int(ok.sum())
    ok = (np.abs((lo + hi) / 2 - x) <= p.bin_width / 2 + 1e-6) & (hi - lo <= p.max_spacing + 1e-6)
    ok &= ((shot.sx <= lo) | (shot.sx >= hi)) & (first >= p.min_offset) & (first <= p.max_offset)
    none[i[ok]] = none[j[ok]] = True
    return none, int(ok.sum())


def coverage(project):
    """What the present settings would give: positions, and shots per zone, trace pairs
    per midpoint, receiver pairs across each position, or receivers per ensemble."""
    st, p, m = project.stations(), project.image, project.method
    if m == "single":
        got = sorted((e.x, int(e.traces().sum())) for e in project.chosen() if e.traces().any())
        return np.array([g[0] for g in got]), np.array([g[1] for g in got], int)
    if len(st) < 2 or min(p.step, getattr(p, LENGTH[m])) <= 0:
        return np.array([]), np.array([])
    x = positions(st, p, m)
    if m == "cwtcc":
        return x, twostation.crossing(_layout(project, st), x, p)
    got = [[receivers_used(s, c, m, p) for s in project.active()] for c in x]
    return x, np.array([sum(int(u.any()) if m == "zone" else n for u, n in row) for row in got], int)


def _layout(project, stations):
    """The line without its traces: where the shots are and which stations each one has alive."""
    shots = project.active()
    live = np.zeros((len(shots), len(stations)), bool)
    for k, s in enumerate(shots):
        live[k, np.searchsorted(stations, np.round(s.rx, 3))] = ~s.dead & (np.abs(s.data).max(axis=1) > 0)
    return Line(None, stations, np.array([s.sx for s in shots]), None, live)


def positions(stations, p, method):
    """Centres of the zones or midpoint bins along the line. Tomography needs only a pair across the place."""
    half = (p.min_spacing if method == "cwtcc" else getattr(p, LENGTH[method])) / 2
    return np.arange(stations[0] + half, stations[-1] - half + 1e-6, p.step)
