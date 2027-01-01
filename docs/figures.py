"""Draw the README figures from real app results.

uv run docs/figures.py                      the demo line with Moving Zone, calculated from scratch
uv run docs/figures.py cwtcc                the same with another method; files are called demo-cwtcc-....png
uv run docs/figures.py line.swd name x      a saved project with the method it was saved with;
                                            files are called name-....png, x (m) is the position shown
"""
import os
import sys

import matplotlib
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from maswapp.core import geometry, inversion, preprocess, section, synth, tasks  # noqa: E402
from maswapp.core.demo import demo_project  # noqa: E402
from maswapp.core.project import TITLES, Ensemble, Project  # noqa: E402

INK, SOFT, GRID = "#191919", "#666666", "#e7e7e7"
BLUE, ORANGE = "#257de0", "#f47230"
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT,
                     "axes.edgecolor": "#bbbbbb", "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left"})


def true_ground(x):
    """Layers of the demo line at x, or None near its step, where no single model is right."""
    return None if abs(x - 48) < 12 else synth.LEFT if x < 48 else synth.RIGHT


def true_vs(model, z):
    return model[np.searchsorted(np.cumsum(model[:-1, 0]), z, side="right"), 1]


def gather(ax, p, pos):
    """One record behind a result: of those with the most traces that count (drawn dark), the nearest."""
    c = pos.curve
    if p.method == "single":
        used = [(e.shot, e.traces(), 0) for e in p.ensembles if (e.shot.name, *e.span()) == (c.record, c.lo, c.hi)]
    else:
        used = [(s, *geometry.receivers_used(s, pos.x, p.method, p.image)) for s in p.active()]
    s, on, pairs = min(used, key=lambda u: (-u[1].sum(), abs(u[0].sx - pos.x)))
    d = preprocess.run(s, p.prep, p.image)
    d = d / np.maximum(np.abs(d).max(axis=1, keepdims=True), 1e-30)
    gap, t = p.spacing, s.times
    off = np.abs(s.rx[on] - s.sx).max()
    end = min(t[-1], 1.3 * off / p.image.vmin)
    for x, trace, dark in zip(s.rx, d, on):
        ax.plot(x + .8 * gap * trace, t, color=INK if dark else "#c9c9c9", lw=.6, zorder=3 if dark else 2)
    half = {"zone": p.image.zone_length, "cmpcc": p.image.bin_width, "cwtcc": p.image.step, "single": c.hi - c.lo}[p.method] / 2
    ax.axvspan(pos.x - half, pos.x + half, color=BLUE, alpha=.12, lw=0)
    ax.plot(s.sx, 0, "*", color=ORANGE, ms=13, clip_on=False, zorder=4)
    ax.set(ylim=(end, 0), xlabel="Position along the line (m)", ylabel="Time (s)")
    what = f"{on.sum()} receivers in the zone" if p.method == "zone" else f"{on.sum()} receivers in the section" if p.method == "single" else \
        f"{pairs} pairs {'around the midpoint' if p.method == 'cmpcc' else 'across this position'}"
    ax.set_title(f"Input: {s.name}, {what}")


def dispersion(p, pos, demo, path):
    f, v, c = p.freqs, p.vels, pos.curve
    fig, (left, ax) = plt.subplots(1, 2, figsize=(11, 4.6), layout="constrained")
    gather(left, p, pos)
    line, ok, error, _ = inversion.inputs(p, pos)
    im = ax.pcolormesh(f, v, c.image, cmap="viridis", vmin=0, vmax=1, shading="nearest", rasterized=True)
    gap, longest = p.limits(c)
    for lam in (2 * gap, longest):
        ax.plot(f, f * lam, color="w", lw=1, ls=":")
    ax.errorbar(f[ok], c.pick[ok], error[ok], fmt="o", ms=4, mfc="w", mec=INK, mew=.6, ecolor="w", elinewidth=.8)
    ax.plot(f, line, color=ORANGE, lw=2)
    model = true_ground(pos.x) if demo else None
    if model is not None:
        ax.plot(f, synth.curve(model, f), color=INK, lw=1.4, ls="--")
    count = f"{c.shots} shots" if p.method == "zone" else f"{c.count} receivers of {c.record}" if p.method == "single" else f"{c.count} {'receiver ' if p.method == 'cwtcc' else ''}pairs from {c.shots} shots"
    ax.set(xlim=(f[0], f[-1]), ylim=(v[0], v[-1]), xlabel="Frequency (Hz)", ylabel="Phase velocity (m/s)",
           title=f"{TITLES[p.method]} at {pos.x:g} m: {count}")
    fig.colorbar(im, ax=ax, label="Normalised amplitude", pad=.01).outline.set_visible(False)
    # drawn for the white page: the marks that are white on the image are grey in the key
    key = [Line2D([], [], color=ORANGE, marker="*", ls="", ms=11, label="Source"),
           Line2D([], [], color=SOFT, marker="o", mfc="w", mec=INK, ms=5, lw=.8, label="Picks and their uncertainty"),
           Line2D([], [], color=ORANGE, lw=2, label="Smoothed curve, inverted"),
           Line2D([], [], color=SOFT, lw=1, ls=":", label="Wavelength limits")]
    if model is not None:
        key.append(Line2D([], [], color=INK, lw=1.4, ls="--", label="True curve"))
    fig.legend(handles=key, loc="outside lower center", ncols=5, frameon=False)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def profile(p, pos, demo, path):
    f, r = p.freqs, pos.profile
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 4.3), width_ratios=(1, 1.5), layout="constrained")
    line, ok, error, _ = inversion.inputs(p, pos)
    lo, mid, hi = np.percentile(r.vs, [16, 50, 84], axis=0)
    edge = np.append(r.z - .25, r.z[-1] + .25)
    a.stairs(hi, edge, baseline=lo, orientation="horizontal", fill=True, color=BLUE, alpha=.18, label="Middle 68% of the models")
    a.stairs(mid, edge, baseline=None, orientation="horizontal", color=BLUE, lw=2, label="Median")
    a.axhline(r.zmax, color=SOFT, lw=1, ls=":", label="Depth limit")
    b.errorbar(f[ok], line[ok], error[ok], fmt="o", ms=4, color=BLUE, elinewidth=3, ecolor=BLUE + "40", label="Curve to fit")
    b.plot(f, r.fit[0], color=ORANGE, lw=2, label="Best model")
    model = true_ground(pos.x) if demo else None
    if model is not None:
        a.stairs(true_vs(model, r.z), edge, baseline=None, orientation="horizontal", color=INK, lw=1.4, ls="--", label="True ground")
    a.set(ylim=(edge[-1], 0), xlabel="Vs (m/s)", ylabel="Depth (m)", title=f"{TITLES[p.method]}: Vs at {pos.x:g} m")
    b.set(xlabel="Frequency (Hz)", ylabel="Phase velocity (m/s)", title="Fit to the curve")
    for ax in (a, b):
        ax.grid(color=GRID, lw=.6)
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=9)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def sections(p, demo, path):
    x, z, vs, _ = section.between(p)
    lo, hi = np.percentile(vs[np.isfinite(vs)], [2, 98])
    n = 2 if demo else 1
    fig, axes = plt.subplots(n, 1, figsize=(10, 2.3 * n + 1), sharex=True, squeeze=False, layout="constrained")
    axes = axes[:, 0]
    look = dict(cmap="viridis", vmin=lo, vmax=hi, shading="nearest", rasterized=True)
    if demo:
        t = np.array([true_vs(synth.LEFT if a < 48 else synth.RIGHT, z) for a in x]).T
        axes[0].pcolormesh(x, z, t, **look)
        axes[0].set_title("True ground")
    im = axes[-1].pcolormesh(x, z, vs, **look)
    at = [q.x for q in p.positions if q.profile and q.use]
    axes[-1].plot(at, np.zeros(len(at)), "v", color=INK, ms=5, clip_on=False)
    axes[-1].set(title=TITLES[p.method], xlabel="Position along the line (m)")
    for ax in axes:
        ax.set(ylim=(z[np.isfinite(vs).any(axis=1)].max(), 0), ylabel="Depth (m)")
    fig.colorbar(im, ax=axes, label="Vs (m/s)", extend="both", pad=.01).outline.set_visible(False)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def accuracy(p):
    """Demo line: how far the picks are from the true curves between 12 and 84 m, by distance from the step, and
    how far the section is from the true ground, away from the step and above the depth limit."""
    f, off = p.freqs, ([], [], [])
    left, right = synth.curve(synth.LEFT, f), synth.curve(synth.RIGHT, f)
    for q in p.positions:
        if 12 <= q.x <= 84:
            w = np.clip((q.x - 48) / 4 + .5, 0, 1)          # the ground changes over 4 m, as in synth.make
            c = q.curve.pick
            ok = np.isfinite(c) & (c / f >= 2 * p.limits(q.curve)[0]) & (c / f <= p.limits(q.curve)[1])
            off[int(abs(q.x - 48) <= 12) + int(abs(q.x - 48) < 4)].append(np.abs(c * ((1 - w) / left + w / right) - 1)[ok])
    for where, e in zip(("over 12 m from the change", "4 to 12 m from it", "under 4 m from it"), off):
        mid, high = 100 * np.percentile(np.concatenate(e), [50, 90])
        print(f"{TITLES[p.method]}, phase velocity {where}: median error {mid:.1f}%, one value in ten above {high:.1f}%")
    miss, held = [], []
    for q in p.positions:
        model = true_ground(q.x)
        if q.profile is None or model is None:
            continue
        r = q.profile
        keep = r.z <= r.zmax
        true = true_vs(model, r.z)[keep]
        lo, mid, hi = np.percentile(r.vs[:, keep], [16, 50, 84], axis=0)
        miss.append(np.abs(mid / true - 1))
        held.append((true >= lo) & (true <= hi))
    miss = 100 * np.concatenate(miss)
    print(f"{TITLES[p.method]}: median error {np.median(miss):.1f}%, one cell in ten above {np.percentile(miss, 90):.0f}%, "
          f"band holds the truth in {100 * np.concatenate(held).mean():.0f}% of {len(miss)} cells")


def main():
    demo = len(sys.argv) < 4
    if demo:
        p, name, x = demo_project(), "demo", 23.5       # clear of the step at 48 m
        if len(sys.argv) > 1:
            p.method = sys.argv[1]
            name = f"demo-{p.method}"
        if p.method == "single":            # 24 receivers of each record, from 5 m after the source, as a moving spread gives
            for s in p.shots:
                far = s.rx[s.rx >= s.sx + 5 - 1e-6][:24]
                if len(far) == 24:
                    p.ensembles.append(Ensemble(s, far[0], far[-1]))
        tasks.apply_images(p, tasks.make_images(p))
        tasks.apply_profiles(p, tasks.make_profiles(p))
        accuracy(p)
    else:
        p, name, x = Project.load(sys.argv[1]), sys.argv[2], float(sys.argv[3])
    pos = min((q for q in p.positions if q.profile), key=lambda q: abs(q.x - x))
    for kind, draw in (("dispersion", dispersion), ("profile", profile)):
        draw(p, pos, demo, os.path.join(HERE, f"{name}-{kind}.png"))
    sections(p, demo, os.path.join(HERE, f"{name}-section.png"))


if __name__ == "__main__":
    main()
