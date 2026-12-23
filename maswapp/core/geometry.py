"""Filling, checking and summarising the geometry."""
from collections import defaultdict

import numpy as np

from .methods import zones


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
    known = (s.sx, s.rx.tobytes(), live.tobytes(), s.flip.tobytes())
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
    from .project import Shot
    groups = defaultdict(list)
    for s in project.active():
        groups[(round(s.sx, 3), tuple(np.round(s.rx, 3)), s.data.shape, s.dt, s.t0)].append(s)
    made = 0
    for same in groups.values():
        if len(same) < 2:
            continue
        ok = np.array([~s.dead for s in same])
        total = np.einsum("sc,sct->ct", ok.astype(float), np.array([s.signal() for s in same]))
        first = same[0]
        new = Shot(f"{first.name} (stack of {len(same)})", total, first.dt, first.t0, first.rx,
                   first.rz, first.sx, first.sz, dead=~ok.any(axis=0))
        for s in same:
            s.use = False
        project.shots.insert(project.shots.index(first), new)
        made += 1
    return made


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
    p.step = round(max(dx, dx * round(length / dx / 6)), 2)
    p.bin_width = round(2 * dx, 2)
    p.min_offset = round(max(4 * dx, 4.0) if dx < 1.5 else 3 * dx, 2)
    p.max_offset = round(2 * length, 2)
    p.min_receivers = min(8, max(4, int(length / dx * 0.5)))


def coverage(project):
    """What the present settings would give: (positions, shots per zone, pairs per midpoint)."""
    st, p = project.stations(), project.image
    if len(st) < 2 or p.step <= 0 or p.zone_length <= 0:
        return np.array([]), np.array([]), np.array([])
    x = positions(st, p)
    shots, pairs = np.zeros(len(x), int), np.zeros(len(x), int)
    for s in project.active():
        rx = np.sort(s.rx[~s.dead])
        d = np.abs(rx - s.sx)
        i, j = np.triu_indices(len(rx), 1)
        gap, mid = rx[j] - rx[i], (rx[i] + rx[j]) / 2
        near = np.minimum(d[i], d[j])
        ok = ((s.sx <= rx[i]) | (s.sx >= rx[j])) & (gap <= p.max_spacing + 1e-6)
        ok &= (near >= p.min_offset) & (near <= p.max_offset)
        mid = mid[ok]
        for k, c in enumerate(x):
            pairs[k] += int((np.abs(mid - c) <= p.bin_width / 2 + 1e-6).sum())
            z = np.abs(rx - c) <= p.zone_length / 2 + 1e-6
            if z.sum() >= p.min_receivers:
                a = rx[z]
                inside = a[0] < s.sx < a[-1]
                shots[k] += int(not inside and p.min_offset <= d[z].min() <= p.max_offset)
    return x, shots, pairs


def positions(stations, p):
    class _L:
        rx = stations
    return zones(_L, p.zone_length, p.step)
