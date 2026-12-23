"""A made-up line with known ground, for learning the app and for tests."""
from . import synth
from .geometry import suggest
from .project import Project, Shot


def demo_project():
    data, dt, rx, sx = synth.make(noise=3.0)
    p = Project([Shot(f"demo {i + 1:02d}", d, dt, 0.0, rx, 0 * rx, float(x)) for i, (d, x) in enumerate(zip(data, sx))])
    suggest(p)
    p.image.fmin, p.image.fmax, p.image.vmin, p.image.vmax, p.image.dv = 12.0, 60.0, 90.0, 520.0, 2.0
    p.invert.vs_min, p.invert.vs_max = 90.0, 550.0
    return p
