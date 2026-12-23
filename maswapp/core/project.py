"""The project: shot records, their geometry, edits, settings and results, in one file."""
import hashlib
import io
import json
import os
import zipfile
from dataclasses import asdict, dataclass, field, fields

import numpy as np

FORMAT = 1


@dataclass
class Shot:
    """One record. Positions are metres along the line; time zero is the trigger."""
    name: str
    data: np.ndarray            # (channels, samples), as recorded
    dt: float                   # s
    t0: float                   # time of the first sample relative to the trigger, s
    rx: np.ndarray              # (channels,) receiver positions, NaN when unknown
    rz: np.ndarray              # (channels,) receiver elevations
    sx: float = np.nan          # source position
    sz: float = 0.0             # source elevation
    dead: np.ndarray = None     # (channels,) bool, left out of processing
    flip: np.ndarray = None     # (channels,) bool, polarity reversed
    use: bool = True

    def __post_init__(self):
        n = len(self.data)
        self.data = np.asarray(self.data, np.float32)
        self.rx = np.array(self.rx, float)
        self.rz = np.array(self.rz, float)
        self.dead = np.zeros(n, bool) if self.dead is None else np.array(self.dead, bool)
        self.flip = np.zeros(n, bool) if self.flip is None else np.array(self.flip, bool)
        for a in (self.rx, self.rz, self.dead, self.flip):
            if a.shape != (n,):
                raise ValueError(f"{self.name}: geometry does not match its {n} channels")

    @property
    def located(self):
        return np.isfinite(self.sx) and bool(np.isfinite(self.rx).all())

    @property
    def times(self):
        return self.t0 + np.arange(self.data.shape[1]) * self.dt

    def signal(self):
        """Traces with the mean removed and polarity corrected."""
        d = self.data.astype(float)
        return (d - d.mean(axis=1, keepdims=True)) * np.where(self.flip, -1.0, 1.0)[:, None]


@dataclass
class ImageSettings:
    fmin: float = 8.0
    fmax: float = 60.0
    df: float = 1.0
    vmin: float = 80.0
    vmax: float = 700.0
    dv: float = 3.0
    zone_length: float = 24.0
    step: float = 4.0
    bin_width: float = 2.0
    max_spacing: float = 24.0
    min_offset: float = 4.0
    max_offset: float = 45.0
    min_receivers: int = 8
    min_shots: int = 3
    resamples: int = 40
    mute: bool = False
    mute_slow: float = 90.0
    mute_fast: float = 700.0
    mute_pad: float = 0.06

    def problems(self):
        out = []
        if not 0 < self.fmin < self.fmax:
            out.append("The lowest frequency must be above 0 and below the highest.")
        if not 0 < self.vmin < self.vmax:
            out.append("The lowest velocity must be above 0 and below the highest.")
        if self.df <= 0 or self.dv <= 0 or self.step <= 0 or self.zone_length <= 0:
            out.append("Steps and lengths must be above 0.")
        elif (self.fmax - self.fmin) / self.df < 8:
            out.append("The frequency band needs at least 8 steps.")
        elif (self.vmax - self.vmin) / self.dv < 10:
            out.append("The velocity range needs at least 10 steps.")
        if self.min_offset >= self.max_offset:
            out.append("The smallest offset must be below the largest.")
        if self.mute and not 0 < self.mute_slow < self.mute_fast:
            out.append("The slow mute velocity must be above 0 and below the fast one.")
        return out


@dataclass
class InvertSettings:
    engine: str = "evodcinv"    # or "smooth", which inverts the whole line at once
    curve_smoothing: float = 0.5    # octaves of frequency; 0 = invert the picks as they are
    smooth_layers: int = 12
    link_side: float = 10.0     # %, Vs change allowed from one profile to the next; 0 = no link
    link_down: float = 15.0     # %, Vs change allowed from one layer to the next
    layers: int = 4
    depth: float = 0.0          # m, 0 = half the zone length
    vs_min: float = 80.0
    vs_max: float = 800.0
    max_drop: float = 10.0      # %, largest fall of Vs from one layer to the next
    min_error: float = 2.0      # %, smallest error allowed on a pick
    runs: int = 3
    iterations: int = 60
    seed: int = 1

    def problems(self):
        out = []
        if not 0 < self.vs_min < self.vs_max:
            out.append("The lowest Vs must be above 0 and below the highest.")
        if self.link_down <= 0:
            out.append("The change allowed between layers must be above 0.")
        if self.layers < 2:
            out.append("The model needs at least 2 layers.")
        return out


METHODS = ("zone", "cmpcc")
TITLES = {"zone": "Common Zone", "cmpcc": "CMPCC"}


@dataclass
class Curve:
    """Dispersion image and picks of one method at one position."""
    image: np.ndarray           # (velocities, frequencies)
    auto: np.ndarray            # automatic picks, m/s
    pick: np.ndarray            # picks in use; NaN = no pick
    sd: np.ndarray              # spread when shots are redrawn, m/s
    count: int                  # shots (Common Zone) or trace pairs (CMPCC)
    shots: int
    forward: np.ndarray = None  # Common Zone only: picks from shots on one side
    reverse: np.ndarray = None

    @property
    def edited(self):
        return not np.array_equal(self.auto, self.pick, equal_nan=True)


@dataclass
class Profile:
    """Accepted Vs models of one method at one position."""
    z: np.ndarray               # depths, m
    vs: np.ndarray              # (models, depths) m/s
    fit: np.ndarray             # (models, frequencies) calculated curves, best first; NaN outside the band
    misfit: float
    key: str                    # fingerprint of the inputs, to notice later changes
    zmax: float                 # half the longest wavelength used, m
    engine: str = "evodcinv"


@dataclass
class Position:
    x: float
    curves: dict = field(default_factory=dict)      # method -> Curve
    profiles: dict = field(default_factory=dict)    # method -> Profile


@dataclass
class Project:
    shots: list = field(default_factory=list)
    image: ImageSettings = field(default_factory=ImageSettings)
    invert: InvertSettings = field(default_factory=InvertSettings)
    freqs: np.ndarray = None
    vels: np.ndarray = None
    positions: list = field(default_factory=list)
    images_key: str = ""        # fingerprint of geometry, edits and settings behind the images
    made_with: dict = field(default_factory=dict)   # ImageSettings behind the images
    spacing: float = 0.0        # receiver spacing behind the images
    path: str = ""

    # ---- geometry ----
    def active(self):
        return [s for s in self.shots if s.use and s.located]

    def stations(self):
        """Every receiver position on the line, merged to the millimetre."""
        xs = [s.rx for s in self.active()]
        return np.unique(np.round(np.concatenate(xs), 3)) if xs else np.array([])

    def receiver_spacing(self):
        """Typical spacing within a spread (not between interleaved spreads)."""
        gaps = [np.diff(np.unique(np.round(s.rx, 3))) for s in self.active() if len(s.rx) > 1]
        gaps = np.concatenate(gaps) if gaps else np.array([])
        return float(np.median(gaps)) if len(gaps) else 0.0

    # ---- fingerprints ----
    def current_images_key(self):
        h = hashlib.sha256(json.dumps(asdict(self.image), sort_keys=True).encode())
        for s in self.active():
            h.update(s.name.encode())
            h.update(np.array([s.sx, s.dt, s.t0]).tobytes())
            for a in (s.rx, s.dead, s.flip):
                h.update(a.tobytes())
        return h.hexdigest()

    @property
    def images_stale(self):
        return bool(self.positions) and self.images_key != self.current_images_key()

    # ---- file ----
    def save(self, path):
        """Write everything to one file; an existing file is replaced only once that worked."""
        arrays, meta = {}, dict(format=FORMAT, image=asdict(self.image), invert=asdict(self.invert),
                                images_key=self.images_key, made_with=self.made_with,
                                spacing=self.spacing, shots=[], positions=[])
        for i, s in enumerate(self.shots):
            meta["shots"].append(dict(name=s.name, dt=s.dt, t0=s.t0, use=s.use,
                                      sx=None if np.isnan(s.sx) else s.sx, sz=s.sz))
            for k in ("data", "rx", "rz", "dead", "flip"):
                arrays[f"s{i}.{k}"] = getattr(s, k)
        if self.freqs is not None:
            arrays.update(freqs=self.freqs, vels=self.vels)
        for i, p in enumerate(self.positions):
            row = dict(x=p.x, curves={}, profiles={})
            for group, cls in (("curves", Curve), ("profiles", Profile)):
                for m, obj in getattr(p, group).items():
                    row[group][m] = {}
                    for f in fields(cls):
                        v = getattr(obj, f.name)
                        if isinstance(v, np.ndarray):
                            arrays[f"p{i}.{group}.{m}.{f.name}"] = v.astype(np.float32) if f.name == "image" else v
                        else:
                            row[group][m][f.name] = v
            meta["positions"].append(row)
        tmp = f"{path}.part"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            z.writestr("project.json", json.dumps(meta, indent=1))
            for k, a in arrays.items():
                b = io.BytesIO()
                np.save(b, a, allow_pickle=False)
                z.writestr(k + ".npy", b.getvalue())
        os.replace(tmp, path)
        self.path = str(path)

    @classmethod
    def load(cls, path):
        try:
            with zipfile.ZipFile(path) as z:
                meta = json.loads(z.read("project.json"))
                arrays = {n[:-4]: np.load(io.BytesIO(z.read(n)), allow_pickle=False)
                          for n in z.namelist() if n.endswith(".npy")}
        except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as e:
            raise ValueError(f"{os.path.basename(str(path))} is not a SWDash project") from e
        if meta.get("format", 0) > FORMAT:
            raise ValueError("This project was saved by a newer version of the app")
        p = cls(image=ImageSettings(**meta["image"]), invert=InvertSettings(**meta["invert"]),
                images_key=meta["images_key"], made_with=meta["made_with"],
                spacing=meta["spacing"], path=str(path),
                freqs=arrays.get("freqs"), vels=arrays.get("vels"))
        for i, m in enumerate(meta["shots"]):
            sx = np.nan if m["sx"] is None else m["sx"]
            p.shots.append(Shot(m["name"], arrays[f"s{i}.data"], m["dt"], m["t0"], arrays[f"s{i}.rx"],
                                arrays[f"s{i}.rz"], sx, m["sz"], arrays[f"s{i}.dead"],
                                arrays[f"s{i}.flip"], m["use"]))
        for i, row in enumerate(meta["positions"]):
            pos = Position(row["x"])
            for group, kind in (("curves", Curve), ("profiles", Profile)):
                for m, vals in row[group].items():
                    pre = f"p{i}.{group}.{m}."
                    vals = {**vals, **{k[len(pre):]: a for k, a in arrays.items() if k.startswith(pre)}}
                    getattr(pos, group)[m] = kind(**vals)
            p.positions.append(pos)
        return p
