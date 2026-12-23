"""Draw the README figures from real app results.

python docs/figures.py                  the demo line, calculated from scratch
python docs/figures.py line.swd name    a saved project; files are called name-....png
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

from maswapp.core import inversion, section, synth, tasks  # noqa: E402
from maswapp.core.demo import demo_project  # noqa: E402
from maswapp.core.project import METHODS, TITLES, Project  # noqa: E402

INK, SOFT, GRID = "#191919", "#666666", "#e7e7e7"
COLOUR = {"zone": "#257de0", "cmpcc": "#f47230"}
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT,
                     "axes.edgecolor": "#bbbbbb", "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left"})


def true_ground(x):
    """Layers of the demo line at x, or None near its step, where no single model is right."""
    return None if abs(x - 48) < 12 else synth.LEFT if x < 48 else synth.RIGHT


def true_vs(model, z):
    return model[np.searchsorted(np.cumsum(model[:-1, 0]), z, side="right"), 1]


def dispersion(p, i, demo, path):
    pos, f, v = p.positions[i], p.freqs, p.vels
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.3), sharey=True, layout="constrained")
    for ax, m in zip(axes, METHODS):
        c = pos.curves[m]
        line, ok, error, _ = inversion.inputs(p, pos, m)
        im = ax.pcolormesh(f, v, c.image, cmap="viridis", vmin=0, vmax=1, shading="nearest", rasterized=True)
        for lam in (2 * p.spacing, p.made_with["zone_length"]):
            ax.plot(f, f * lam, color="w", lw=1, ls=":")
        ax.errorbar(f[ok], c.pick[ok], error[ok], fmt="o", ms=4, mfc="w", mec=INK, mew=.6, ecolor="w", elinewidth=.8)
        ax.plot(f, line, color=COLOUR["cmpcc"], lw=2)
        model = true_ground(pos.x) if demo else None
        if model is not None:
            ax.plot(f, synth.curve(model, f), color=INK, lw=1.4, ls="--")
        ax.set(xlim=(f[0], f[-1]), ylim=(v[0], v[-1]), xlabel="Frequency (Hz)")
        ax.set_title(f"{TITLES[m]}, {c.count} {'shots' if m == 'zone' else 'trace pairs'}")
    axes[0].set_ylabel("Phase velocity (m/s)")
    fig.colorbar(im, ax=axes, label="Normalised amplitude", pad=.01).outline.set_visible(False)
    # drawn for the white page: the marks that are white on the image are grey in the key
    key = [Line2D([], [], color=SOFT, marker="o", mfc="w", mec=INK, ms=5, lw=.8, label="Picks and their uncertainty"),
           Line2D([], [], color=COLOUR["cmpcc"], lw=2, label="Smoothed curve, inverted"),
           Line2D([], [], color=SOFT, lw=1, ls=":", label="Wavelength limits")]
    if demo:
        key.append(Line2D([], [], color=INK, lw=1.4, ls="--", label="True curve"))
    fig.legend(handles=key, loc="outside lower center", ncols=4, frameon=False)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def profile(p, i, demo, path):
    pos, f = p.positions[i], p.freqs
    fig, (a, b) = plt.subplots(1, 2, figsize=(10, 4.3), width_ratios=(1, 1.5), layout="constrained")
    for m, r in pos.profiles.items():
        line, ok, error, _ = inversion.inputs(p, pos, m)
        lo, mid, hi = np.percentile(r.vs, [16, 50, 84], axis=0)
        edge = np.append(r.z - .25, r.z[-1] + .25)
        a.stairs(hi, edge, baseline=lo, orientation="horizontal", fill=True, color=COLOUR[m], alpha=.18)
        a.stairs(mid, edge, baseline=None, orientation="horizontal", color=COLOUR[m], lw=2, label=TITLES[m])
        a.axhline(r.zmax, color=COLOUR[m], lw=1, ls=":")
        b.errorbar(f[ok], line[ok], error[ok], fmt="o", ms=4, color=COLOUR[m], elinewidth=3, ecolor=COLOUR[m] + "40",
                   label=f"{TITLES[m]}: curve to fit")
        b.plot(f, r.fit[0], color=COLOUR[m], lw=2, label=f"{TITLES[m]}: best model")
    model = true_ground(pos.x) if demo else None
    if model is not None:
        a.stairs(true_vs(model, r.z), edge, baseline=None, orientation="horizontal", color=INK, lw=1.4, ls="--", label="True ground")
    a.set(ylim=(edge[-1], 0), xlabel="Vs (m/s)", ylabel="Depth (m)", title=f"Vs profile at {pos.x:g} m")
    b.set(xlabel="Frequency (Hz)", ylabel="Phase velocity (m/s)", title="Fit to the curves")
    for ax in (a, b):
        ax.grid(color=GRID, lw=.6)
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=9)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def sections(p, demo, path):
    got = [section.between(p, m) for m in METHODS]
    shown = np.concatenate([g[2][np.isfinite(g[2])] for g in got])
    lo, hi = np.percentile(shown, [2, 98])
    deep = max(g[1][np.isfinite(g[2]).any(axis=1)].max() for g in got)
    n = 3 if demo else 2
    fig, axes = plt.subplots(n + 1, 1, figsize=(10, 2 * n + 2.4), sharex=True, layout="constrained")
    look = dict(cmap="viridis", vmin=lo, vmax=hi, shading="nearest", rasterized=True)
    x, z = got[0][:2]
    if demo:
        t = np.array([true_vs(synth.LEFT if a < 48 else synth.RIGHT, z) for a in x]).T
        axes[0].pcolormesh(x, z, t, **look)
        axes[0].set_title("True ground")
    for ax, m, (x, z, vs, _) in zip(axes[n - 2:], METHODS, got):
        im = ax.pcolormesh(x, z, vs, **look)
        ax.plot([q.x for q in p.positions if m in q.profiles], np.zeros(sum(m in q.profiles for q in p.positions)), "v",
                color=INK, ms=5, clip_on=False)
        ax.set_title(TITLES[m])
    for ax in axes[:n]:
        ax.set(ylim=(deep, 0), ylabel="Depth (m)")
    fig.colorbar(im, ax=axes[:n], label="Vs (m/s)", extend="both", pad=.01).outline.set_visible(False)
    t, xs, ax = section.checks(p), [q.x for q in p.positions], axes[-1]
    for k, (name, c, mark) in enumerate((("Methods differ", COLOUR["zone"], "o"), ("Uncertainty of the picks", COLOUR["cmpcc"], "s"))):
        ax.plot(xs, t[:, k], color=c, marker=mark, ms=5, lw=1.8, label=name)
    ax.set(ylim=(0, None), ylabel="% of velocity", xlabel="Position along the line (m)", title="Checks on the picks")
    ax.grid(axis="y", color=GRID, lw=.6)
    ax.legend(frameon=False, fontsize=9)
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main():
    demo = len(sys.argv) < 3
    if demo:
        p, name = demo_project(), "demo"
        tasks.apply_images(p, tasks.make_images(p))
        tasks.apply_profiles(p, tasks.make_profiles(p))
        i = int(np.argmin([abs(q.x - 23.5) for q in p.positions]))      # clear of the step at 48 m
    else:
        p, name = Project.load(sys.argv[1]), sys.argv[2]
        i = int(np.argmin([abs(q.x - 65) for q in p.positions]))
    for kind, draw in (("dispersion", dispersion), ("profile", profile)):
        draw(p, i, demo, os.path.join(HERE, f"{name}-{kind}.png"))
    sections(p, demo, os.path.join(HERE, f"{name}-section.png"))


if __name__ == "__main__":
    main()
