"""The 2D section and its trust measures, and the export of results."""
import csv
import json
import os
from dataclasses import asdict

import numpy as np

from . import imaging, inversion
from .project import METHODS, TITLES


def grid(project, method):
    """Section of one method: x (n,), z (nz,), median Vs, half-width of the central 68% in %,
    both (nz, n), NaN below the depth limit or where there is no profile."""
    ps = project.positions
    x = np.array([p.x for p in ps])
    zs = [p.profiles[k].z for p in ps for k in p.profiles]
    if not zs:
        return x, np.array([]), np.empty((0, len(x))), np.empty((0, len(x)))
    z = max(zs, key=len)
    vs, spread = np.full((len(z), len(x)), np.nan), np.full((len(z), len(x)), np.nan)
    for i, p in enumerate(ps):
        q = p.profiles.get(method)
        if q is None:
            continue
        keep = q.z <= q.zmax
        mid = np.median(q.vs, axis=0)
        lo, hi = np.percentile(q.vs, [16, 84], axis=0)
        n = len(q.z)
        vs[:n, i] = np.where(keep, mid, np.nan)
        spread[:n, i] = np.where(keep, 50 * (hi - lo) / mid, np.nan)
    return x, z, vs, spread


def checks(project):
    """Per position, in % of phase velocity: disagreement of the methods, their combined
    uncertainty, and the forward-reverse difference of Common Zone."""
    out = np.full((len(project.positions), 3), np.nan)
    for i, p in enumerate(project.positions):
        ok = {m: inversion.inputs(project, p, m)[0] for m in p.curves}
        if len(ok) == 2:
            a, b = p.curves["zone"], p.curves["cmpcc"]
            both = ok["zone"] & ok["cmpcc"]
            out[i, 0] = imaging.disagreement(a.pick, b.pick, both)
            if both.sum() >= 5:
                out[i, 1] = 100 * np.median(np.hypot(a.sd / a.pick, b.sd / b.pick)[both])
        z = p.curves.get("zone")
        if z is not None and z.forward is not None and z.reverse is not None:
            out[i, 2] = imaging.disagreement(z.forward, z.reverse, ok["zone"])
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


def stale(project, pos, method):
    q = pos.profiles.get(method)
    return q is not None and (method not in pos.curves or q.key != inversion.key(project, pos, method))


def export(project, folder):
    """Write curves, profiles, position summary and every setting. Returns the file names."""
    os.makedirs(folder, exist_ok=True)
    f = project.freqs

    def write(name, head, rows):
        with open(os.path.join(folder, name), "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h)
            w.writerow(head)
            w.writerows([["" if isinstance(v, float) and np.isnan(v) else v for v in r] for r in rows])
        return name

    curves, profiles, summary = [], [], []
    trust = checks(project)
    for p, t in zip(project.positions, trust):
        row = [p.x, *(round(float(v), 2) for v in t)]
        for m in METHODS:
            c, q = p.curves.get(m), p.profiles.get(m)
            if c is not None:
                ok = inversion.inputs(project, p, m)[0]
                curves += [[p.x, TITLES[m], float(f[k]), round(float(c.pick[k]), 2), round(float(c.sd[k]), 2),
                            "yes" if ok[k] else "no", "yes" if c.pick[k] != c.auto[k] else "no"]
                           for k in range(len(f)) if np.isfinite(c.pick[k])]
            if q is not None:
                a = np.percentile(q.vs, [50, 16, 84], axis=0)
                profiles += [[p.x, TITLES[m], float(q.z[k]), *(round(float(v), 1) for v in a[:, k]),
                              "yes" if q.z[k] <= q.zmax else "no"] for k in range(len(q.z))]
            v30 = mean_vs(q, 30.0) if q else None
            row += [c.shots if c else 0, round(q.misfit, 2) if q else np.nan, len(q.vs) if q else 0,
                    round(q.zmax, 1) if q else np.nan, round(float(v30[0]), 1) if v30 else np.nan,
                    ("yes" if stale(project, p, m) else "no") if q else ""]
        summary.append(row)
    names = [
        write("dispersion_curves.csv", ["x_m", "method", "frequency_hz", "phase_velocity_m_s", "sd_m_s",
                                        "used_in_inversion", "picked_by_hand"], curves),
        write("vs_profiles.csv", ["x_m", "method", "depth_m", "vs_median_m_s", "vs_p16_m_s", "vs_p84_m_s",
                                  "above_depth_limit"], profiles),
        write("positions.csv", ["x_m", "method_disagreement_pct", "uncertainty_pct", "forward_reverse_pct"]
              + [f"{m}_{k}" for m in METHODS for k in ("shots", "misfit", "models", "depth_limit_m", "vs30_m_s",
                                                       "out_of_date")], summary)]
    from .. import __version__
    with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as h:
        json.dump(dict(app_version=__version__, images_made_with=project.made_with,
                       images_out_of_date=project.images_stale, inversion=asdict(project.invert),
                       shots=[dict(name=s.name, source_m=None if np.isnan(s.sx) else s.sx, used=s.use,
                                   receivers_m=[None if np.isnan(v) else v for v in s.rx.tolist()],
                                   dead_channels=(np.flatnonzero(s.dead) + 1).tolist(),
                                   reversed_channels=(np.flatnonzero(s.flip) + 1).tolist())
                              for s in project.shots]), h, indent=1)
    return names + ["settings.json"]
