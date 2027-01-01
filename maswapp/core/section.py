"""The 2D section and its trust measures, and the export of results."""
import csv
import json
import os
from dataclasses import asdict

import numpy as np

from . import imaging, inversion
from .project import TITLES


def grid(project):
    """The section as calculated: x (n,), z (nz,), median Vs, half-width of the central 68% in %,
    both (nz, n), NaN below the depth limit and where a position has no profile or is left out."""
    ps = project.positions
    x = np.array([p.x for p in ps])
    zs = [p.profile.z for p in ps if p.profile]
    if not zs:
        return x, np.array([]), np.empty((0, len(x))), np.empty((0, len(x)))
    z = max(zs, key=len)
    vs, spread = np.full((len(z), len(x)), np.nan), np.full((len(z), len(x)), np.nan)
    for i, p in enumerate(ps):
        q = p.profile
        if q is None or not p.use:
            continue
        keep = q.z <= q.zmax
        mid = np.median(q.vs, axis=0)
        lo, hi = np.percentile(q.vs, [16, 84], axis=0)
        n = len(q.z)
        vs[:n, i] = np.where(keep, mid, np.nan)
        spread[:n, i] = np.where(keep, 50 * (hi - lo) / mid, np.nan)
    return x, z, vs, spread


def between(project, across=8, down=4):
    """The section interpolated linearly between the profiles, for display only.
    Returns x, z (cell centres), Vs and spread like grid(). Gaps left by missing profiles stay blank."""
    got = [(p.x, p.profile) for p in project.positions if p.profile and p.use]
    if not got:
        return np.array([]), np.array([]), np.empty((0, 0)), np.empty((0, 0))
    step = project.made_with["step"]
    at, q0 = np.array([g[0] for g in got]), got[0][1].z
    zs = max((q.z for _, q in got), key=len)
    limit = np.array([q.zmax for _, q in got])
    x = np.arange(at[0] - step / 2, at[-1] + step / 2 - 1e-9, step / across) + step / across / 2
    dz = q0[1] - q0[0]
    z = np.arange(0, zs[-1] + dz / 2 - 1e-9, dz / down) + dz / down / 2
    j = np.searchsorted(at, x).clip(1, max(len(at) - 1, 1))
    if len(at) == 1:
        left = right = np.zeros(len(x), int)
        w = np.zeros(len(x))
    else:
        left, right = j - 1, j
        w = ((x - at[left]) / (at[right] - at[left])).clip(0, 1)
    # (profiles, 3, z). A profile that ends above the others keeps its last value; its depth limit hides the rest
    fine = np.array([[np.interp(z, q.z, a) for a in np.percentile(q.vs, [50, 16, 84], axis=0)] for _, q in got])
    v = (fine[left] * (1 - w)[:, None, None] + fine[right] * w[:, None, None]).transpose(1, 2, 0)
    deep = limit[left] * (1 - w) + limit[right] * w
    show = z[:, None] <= deep
    show &= np.abs(x[:, None] - at).min(axis=1) <= 0.76 * step
    return x, z, np.where(show, v[0], np.nan), np.where(show, 50 * (v[2] - v[1]) / v[0], np.nan)


def smooth(x, z, v, along, down):
    """A Gaussian blur of a section v (nz, n) from grid() or between(), for display only.

    along, down: standard deviation along the line and in depth, m; 0 = none. Blank cells stay blank and
    do not count."""
    have = np.isfinite(v)
    wz, wx = (np.exp(-0.5 * ((a[:, None] - a) / max(s, 1e-6)) ** 2) for a, s in ((z, down), (x, along)))
    out = wz @ np.where(have, v, 0) @ wx / np.maximum(wz @ have @ wx, 1e-12)
    return np.where(have, out, np.nan)


def checks(project):
    """Per position, in % of phase velocity: the uncertainty of the picks, and for Moving Zone
    the difference between shots on the two sides."""
    out = np.full((len(project.positions), 2), np.nan)
    for i, p in enumerate(project.positions):
        c, ok = p.curve, inversion.inputs(project, p)[1]
        if ok.sum() >= 5:
            out[i, 0] = 100 * np.median((c.sd / c.pick)[ok])
        if c.forward is not None and c.reverse is not None:
            out[i, 1] = imaging.disagreement(c.forward, c.reverse, ok)
    return out


def mean_vs(profile, depth):
    """Travel-time average Vs down to a depth: (median, 16%, 84%), or None if not reached."""
    if depth > profile.zmax + 0.25 or depth > profile.z[-1] + 0.5:
        return None
    use = profile.z < depth
    step = np.full(use.sum(), 0.5)
    step[-1] = depth - 0.5 * (use.sum() - 1)
    v = depth / (step / profile.vs[:, use]).sum(axis=1)
    return np.median(v), *np.percentile(v, [16, 84])


def stale(project):
    """Positions whose picks or settings changed since they were inverted."""
    return {i for i, p in enumerate(project.positions) if p.profile and p.profile.key != inversion.key(project, p)}


def export(project, folder):
    """Write the results of the method in use: curves, profiles, position summary and every setting. Returns the file names."""
    os.makedirs(folder, exist_ok=True)
    f = project.freqs

    def write(name, head, rows):
        with open(os.path.join(folder, name), "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h)
            w.writerow(head)
            w.writerows([["" if isinstance(v, float) and np.isnan(v) else v for v in r] for r in rows])
        return name

    curves, profiles, summary, single = [], [], [], project.method == "single"
    more = ["record", "first_receiver_m", "last_receiver_m"] if single else []
    trust, old = checks(project), stale(project)
    for i, (p, t) in enumerate(zip(project.positions, trust)):
        c, q = p.curve, p.profile
        source = [c.record, c.lo, c.hi] if single else []
        v, ok = inversion.inputs(project, p)[:2]
        curves += [[p.x, float(f[k]), round(float(c.pick[k]), 2), round(float(v[k]), 2), round(float(c.sd[k]), 2),
                    "yes" if ok[k] else "no", "yes" if c.pick[k] != c.auto[k] else "no", *source]
                   for k in range(len(f)) if np.isfinite(c.pick[k])]
        row = [p.x, c.shots, *(round(float(v), 2) for v in t)]
        if q is not None:
            a = np.percentile(q.vs, [50, 16, 84], axis=0)
            profiles += [[p.x, float(q.z[k]), *(round(float(v), 1) for v in a[:, k]), "yes" if q.z[k] <= q.zmax else "no", *source]
                         for k in range(len(q.z))]
            v30 = mean_vs(q, 30.0)
            row += [round(q.misfit, 2), len(q.vs), round(q.zmax, 1), round(float(v30[0]), 1) if v30 else "",
                    "yes" if p.use else "no", "yes" if i in old else "no"]
        summary.append(row + [""] * (10 - len(row)) + source if single else row)
    names = [
        write("dispersion_curves.csv", ["x_m", "frequency_hz", "picked_m_s", "inverted_m_s", "sd_m_s",
                                        "used_in_inversion", "picked_by_hand", *more], curves),
        write("vs_profiles.csv", ["x_m", "depth_m", "vs_median_m_s", "vs_p16_m_s", "vs_p84_m_s", "above_depth_limit", *more], profiles),
        write("positions.csv", ["x_m", "shots", "uncertainty_pct", "forward_reverse_pct", "misfit", "models", "depth_limit_m",
                                "vs30_m_s", "in_section", "out_of_date", *more], summary)]
    from .. import __version__
    with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as h:
        json.dump(dict(app_version=__version__, method=TITLES[project.method], images_made_with=project.made_with,
                       images_out_of_date=project.images_stale, preprocessing=project.prep.active(), inversion=asdict(project.invert),
                       picked_on_smoothed_image=project.smooth_image,
                       shots=[dict(name=s.name, source_m=None if np.isnan(s.sx) else s.sx, used=s.use,
                                   receivers_m=[None if np.isnan(v) else v for v in s.rx.tolist()],
                                   dead_channels=(np.flatnonzero(s.dead) + 1).tolist(),
                                   reversed_channels=(np.flatnonzero(s.flip) + 1).tolist(),
                                   trigger_correction_s=s.shift, filtered=s.filtered,
                                   mute_top=None if s.top is None else s.top.tolist(),
                                   mute_bottom=None if s.bottom is None else s.bottom.tolist())
                              for s in project.shots]), h, indent=1)
    return names + ["settings.json"]
