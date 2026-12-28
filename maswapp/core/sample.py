"""Even sampling of all models that fit, so that their spread is a fair uncertainty.

A global search crowds its models around the best one, so their spread is far too narrow. Here a
group of walkers starts from models the search accepted, and moves through everything with a
misfit below the limit, every such model being equally likely (stretch moves of Goodman and
Weare, 2010, mixed with differential moves in the manner of ter Braak, 2006).
"""
import numpy as np

WALKERS, STEPS, KEEP = 48, 200, 400


def spread(misfit, start, low, high, limit, seed, report=None):
    """misfit(x) of one parameter vector; start: accepted vectors. Returns up to KEEP vectors.
    report(step, steps, walkers) is called after each step, if given."""
    rng = np.random.default_rng(seed)
    n = start.shape[1]
    inside = lambda x: (x >= low).all() and (x <= high).all() and misfit(x) <= limit
    p = start[rng.choice(len(start), WALKERS, replace=len(start) < WALKERS)]
    # a small shake separates walkers that start from one model
    q = np.clip(p + 1e-3 * (high - low) * rng.standard_normal(p.shape), low, high)
    for i in range(WALKERS):
        if inside(q[i]):
            p[i] = q[i]
    kept = []
    for step in range(STEPS):
        for half in (0, 1):
            mine = np.arange(half, WALKERS, 2)
            other = rng.permutation(np.arange(1 - half, WALKERS, 2))
            if step % 3 == 2:
                new = p[mine] + (0.6 if step % 2 else 1.0) * (p[other] - p[np.roll(other, 1)])
                chance = np.ones(len(mine))
            else:
                z = (1 + rng.random(len(mine))) ** 2 / 2
                new = p[other] + z[:, None] * (p[mine] - p[other])
                chance = np.minimum(1, z ** (n - 1))
            for i, x, c in zip(mine, new, chance):
                if rng.random() < c and inside(x):
                    p[i] = x
        if step >= STEPS // 3:              # the first third still remembers the start
            kept.append(p.copy())
        if report:
            report(step + 1, STEPS, p)
    kept = np.concatenate(kept)
    return kept[np.linspace(0, len(kept) - 1, KEEP).astype(int)]
