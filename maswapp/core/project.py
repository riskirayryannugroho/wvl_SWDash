"""The project: shot records, their geometry, edits, settings and results, in one file."""
import hashlib
import io
import json
import os
import zipfile
from dataclasses import asdict, dataclass, field, fields

import numpy as np

FORMAT = 6      # 1 held the results of both methods together; 3 added preprocessing; 4 added CWTCC; 5 added whiten; 6 added One Ensemble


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
    shift: float = 0.0          # trigger correction, s, added to every time
    filtered: bool = True       # False: the filters of the line leave this record alone
    top: np.ndarray = None      # hand-drawn mute, (points, 2) position and time; None = by velocity
    bottom: np.ndarray = None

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
        return self.t0 + self.shift + np.arange(self.data.shape[1]) * self.dt

    def signal(self):
        """Traces with the mean removed and polarity corrected."""
        d = self.data.astype(float)
        return (d - d.mean(axis=1, keepdims=True)) * np.where(self.flip, -1.0, 1.0)[:, None]


@dataclass
class Preprocess:
    """Filters applied to every record of the line, in the order given in preprocess.py."""
    average: bool = False
    average_window: float = 0.2     # s
    kind: str = "off"               # frequency filter: off, low, high, band or reject
    f_low: float = 5.0
    f_high: float = 80.0
    slope: float = 0.5              # octaves
    wavelet: bool = False
    family: str = "sym"
    order: int = 4
    level: int = 4
    strength: float = 0.5
    fk: bool = False
    fk_slow: float = 80.0
    fk_fast: float = 1000.0
    agc: bool = False
    agc_window: float = 0.2         # s

    def active(self):
        """The settings that change the traces."""
        out = {}
        for on, names in ((self.average, ("average_window",)), (self.kind != "off", ("kind", "f_low", "f_high", "slope")),
                          (self.wavelet, ("family", "order", "level", "strength")), (self.fk, ("fk_slow", "fk_fast")),
                          (self.agc, ("agc_window",))):
            if on:
                out.update({n: getattr(self, n) for n in names})
        return out

    def problems(self):
        out = []
        if self.kind in ("band", "reject") and not 0 < self.f_low < self.f_high:
            out.append("The lower filter frequency must be above 0 and below the upper one.")
        if self.fk and not 0 < self.fk_slow < self.fk_fast:
            out.append("The slowest F-K velocity must be above 0 and below the fastest.")
        return out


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
    whiten: bool = False            # CMPCC: remove the amplitude of each trace before correlating
    min_spacing: float = 6.0        # CWTCC: smallest pair spacing
    tomo_smooth: float = 8.0        # CWTCC: detail along the line that the tomography removes, m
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
        if min(self.df, self.dv, self.step, self.zone_length, self.max_spacing) <= 0:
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
    engine: str = "evodcinv"
    curve_smoothing: float = 0.5    # octaves of frequency; 0 = invert the picks as they are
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
        if self.layers < 2:
            out.append("The model needs at least 2 layers.")
        return out


METHODS = ("single", "zone", "cmpcc", "cwtcc")      # in the order of the Method list
TITLES = {"single": "One Ensemble", "zone": "Moving Zone", "cmpcc": "CMPCC", "cwtcc": "Two-station CWTCC"}
LENGTH = {"zone": "zone_length", "cmpcc": "max_spacing", "cwtcc": "max_spacing"}
# settings that not every method uses
OWN = {"zone": ("zone_length", "min_receivers"), "cmpcc": ("bin_width", "max_spacing", "whiten"),
       "cwtcc": ("bin_width", "max_spacing", "whiten", "min_spacing", "tomo_smooth"), "single": ("min_receivers",)}
# settings that One Ensemble leaves to the choice of the traces
CHOSEN = ("step", "min_offset", "max_offset", "min_shots")


@dataclass
class Ensemble:
    """One Ensemble: a record, or a section of it, that gives one curve and one Vs profile."""
    shot: Shot
    lo: float = None        # first and last receiver position, m; one None = no limit on that end,
    hi: float = None        # both None = every trace on the longest side of the source
    at: float = None        # position of the profile, m; None = middle of the receivers used

    def traces(self):
        """Live channels of the section (bool)."""
        s = self.shot
        live = ~s.dead & np.isfinite(s.rx) & (np.abs(s.data).max(axis=1) > 0)
        if self.lo is None and self.hi is None:
            return live & self._longest_side(live)
        return live & (s.rx >= (-np.inf if self.lo is None else self.lo - 1e-6)) & (s.rx <= (np.inf if self.hi is None else self.hi + 1e-6))

    def _longest_side(self, live):
        """Channels on the side of the source that reaches the farthest. Equal sides: the one with more receivers, then the right."""
        off = self.shot.rx - self.shot.sx
        if not (live & (off < 0)).any() or not (live & (off > 0)).any():
            return live                     # source at an end, outside the receivers, or without a position
        reach = [(round(float(np.abs(off[live & on]).max()), 3), int((live & on).sum())) for on in (off <= 0, off >= 0)]
        return off <= 0 if reach[0] > reach[1] else off >= 0

    def span(self):
        """First and last receiver used; NaN if there is none."""
        x = self.shot.rx[self.traces()]
        return (float(x.min()), float(x.max())) if len(x) else (np.nan, np.nan)

    @property
    def x(self):
        """Where the profile goes."""
        return sum(self.span()) / 2 if self.at is None else self.at

    @property
    def reach(self):
        """Range of distances from the source, m: the longest wavelength used. With the source inside the section
        this is less than its length."""
        return float(np.ptp(np.abs(self.shot.rx - self.shot.sx)[self.traces()])) if self.traces().any() else 0.0

    def problem(self, least):
        """Why this section cannot be used, or an empty text."""
        n = int(self.traces().sum())
        if n < least:
            return f"{self.shot.name}: {n} live receivers in the section, and {least} are needed."
        if len(np.unique(np.round(self.shot.rx[self.traces()], 3))) < n:
            return f"{self.shot.name}: two receivers share one position."
        return ""


@dataclass
class Curve:
    """Dispersion image and picks of one method at one position."""
    image: np.ndarray           # (velocities, frequencies)
    auto: np.ndarray            # automatic picks, m/s
    pick: np.ndarray            # picks in use; NaN = no pick
    sd: np.ndarray              # spread when shots are redrawn, m/s
    count: int                  # shots (Moving Zone), trace pairs (CMPCC), receiver pairs across the position (CWTCC)
                                # or receivers (One Ensemble)
    shots: int
    forward: np.ndarray = None  # Moving Zone and One Ensemble: picks from shots on one side
    reverse: np.ndarray = None
    # One Ensemble only, where every position has its own
    record: str = ""
    lo: float = 0.0             # first and last receiver used, m
    hi: float = 0.0
    spacing: float = 0.0
    length: float = 0.0         # longest wavelength allowed, m

    @property
    def edited(self):
        return not np.array_equal(self.auto, self.pick, equal_nan=True)


@dataclass
class Profile:
    """Accepted Vs models of one method at one position."""
    z: np.ndarray               # depths, m
    vs: np.ndarray              # (models, depths) m/s
    fit: np.ndarray             # (1, frequencies) curve of the best model; NaN outside the band
    misfit: float
    key: str                    # fingerprint of the inputs, to notice later changes
    zmax: float                 # half the longest wavelength used, m


@dataclass
class Position:
    x: float
    curve: Curve
    profile: Profile = None
    use: bool = True            # part of the 2D section


@dataclass
class Results:
    """Everything calculated with one method."""
    positions: list = field(default_factory=list)
    freqs: np.ndarray = None
    vels: np.ndarray = None
    images_key: str = ""        # fingerprint of geometry, edits and settings behind the images
    made_with: dict = field(default_factory=dict)   # ImageSettings behind the images
    spacing: float = 0.0        # receiver spacing behind the images


@dataclass
class Project:
    """`method` is the one in use; the others keep their own results until they are chosen again."""
    shots: list = field(default_factory=list)
    image: ImageSettings = field(default_factory=ImageSettings)
    invert: InvertSettings = field(default_factory=InvertSettings)
    prep: Preprocess = field(default_factory=Preprocess)
    method: str = "zone"
    results: dict = field(default_factory=lambda: {m: Results() for m in METHODS})
    ensembles: list = field(default_factory=list)       # of One Ensemble
    smooth_image: bool = False  # show, snap to and track on a smoothed image
    path: str = ""

    # results of the method in use
    positions = property(lambda self: self.results[self.method].positions)
    freqs = property(lambda self: self.results[self.method].freqs)
    vels = property(lambda self: self.results[self.method].vels)
    made_with = property(lambda self: self.results[self.method].made_with)
    spacing = property(lambda self: self.results[self.method].spacing)

    @property
    def length(self):
        """Longest wavelength allowed: the length of ground one result is made from."""
        if self.method == "single":
            return max((q.curve.length for q in self.positions), default=0.0)
        return self.made_with[LENGTH[self.method]]

    def limits(self, curve):
        """Receiver spacing and longest wavelength allowed behind one curve."""
        return (curve.spacing, curve.length) if self.method == "single" else (self.spacing, self.length)

    # ---- geometry ----
    def chosen(self):
        """Ensembles whose record is in use."""
        active = {id(s) for s in self.active()}
        return [e for e in self.ensembles if id(e.shot) in active]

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
        other = {k for names in OWN.values() for k in names} - set(OWN[self.method])
        shots = self.active()
        if self.method == "single":
            other |= set(CHOSEN)
            shots = [e.shot for e in self.chosen()]
        used = {k: v for k, v in asdict(self.image).items() if k not in other}
        if used.get("whiten"):
            del used["whiten"]          # what every file before format 5 did, so its results stay up to date
        h = hashlib.sha256(json.dumps([self.method, used], sort_keys=True).encode())
        filters = self.prep.active()
        if filters:
            h.update(json.dumps(filters, sort_keys=True).encode())
        if self.method == "single":
            h.update(repr([(e.lo, e.hi, e.at) for e in self.chosen()]).encode())
        for s in shots:
            h.update(s.name.encode())
            h.update(np.array([s.sx, s.dt, s.t0 + s.shift]).tobytes())
            for a in (s.rx, s.dead, s.flip):
                h.update(a.tobytes())
            if s.top is not None:
                h.update(s.top.tobytes() + s.bottom.tobytes())
            if filters and not s.filtered:
                h.update(b"unfiltered")
        return h.hexdigest()

    @property
    def images_stale(self):
        return bool(self.positions) and self.results[self.method].images_key != self.current_images_key()

    # ---- file ----
    def save(self, path):
        """Write everything to one file; an existing file is replaced only once that worked."""
        arrays, meta = {}, dict(format=FORMAT, image=asdict(self.image), invert=asdict(self.invert), prep=asdict(self.prep), method=self.method,
                                smooth_image=self.smooth_image, shots=[], results={}, ensembles=[])
        for i, s in enumerate(self.shots):
            meta["shots"].append(dict(name=s.name, dt=s.dt, t0=s.t0, use=s.use, shift=s.shift, filtered=s.filtered,
                                      sx=None if np.isnan(s.sx) else s.sx, sz=s.sz))
            for k in ("data", "rx", "rz", "dead", "flip"):
                arrays[f"s{i}.{k}"] = getattr(s, k)
            if s.top is not None:
                arrays.update({f"s{i}.top": s.top, f"s{i}.bottom": s.bottom})
        number = {id(s): i for i, s in enumerate(self.shots)}
        meta["ensembles"] = [dict(shot=number[id(e.shot)], lo=e.lo, hi=e.hi, at=e.at) for e in self.ensembles if id(e.shot) in number]
        for m, r in self.results.items():
            if not r.positions:
                continue
            arrays.update({f"{m}.freqs": r.freqs, f"{m}.vels": r.vels})
            rows = []
            for i, p in enumerate(r.positions):
                row = dict(x=p.x, use=p.use)
                for part in ("curve", "profile"):
                    obj = getattr(p, part)
                    if obj is None:
                        continue
                    row[part] = {}
                    for f in fields(obj):
                        v = getattr(obj, f.name)
                        if isinstance(v, np.ndarray):
                            arrays[f"{m}.{i}.{part}.{f.name}"] = v.astype(np.float32) if f.name == "image" else v
                        else:
                            row[part][f.name] = v
                rows.append(row)
            meta["results"][m] = dict(images_key=r.images_key, made_with=r.made_with, spacing=r.spacing, positions=rows)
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
        p = cls(image=ImageSettings(**meta["image"]), invert=InvertSettings(**meta["invert"]), path=str(path),
                prep=Preprocess(**meta.get("prep", {})),
                method=meta.get("method", "zone"), smooth_image=meta.get("smooth_image", False))
        for i, m in enumerate(meta["shots"]):
            sx = np.nan if m["sx"] is None else m["sx"]
            p.shots.append(Shot(m["name"], arrays[f"s{i}.data"], m["dt"], m["t0"], arrays[f"s{i}.rx"],
                                arrays[f"s{i}.rz"], sx, m["sz"], arrays[f"s{i}.dead"],
                                arrays[f"s{i}.flip"], m["use"], m.get("shift", 0.0), m.get("filtered", True),
                                arrays.get(f"s{i}.top"), arrays.get(f"s{i}.bottom")))
        p.ensembles = [Ensemble(p.shots[e["shot"]], e["lo"], e["hi"], e["at"]) for e in meta.get("ensembles", [])]
        if meta["format"] == 1:
            meta["results"], arrays = _split(meta, arrays)
        if meta["format"] < 5:
            # images made before the setting existed were whitened; keep them, and the way they were made
            p.image.whiten = bool({"cmpcc", "cwtcc"} & set(meta["results"]))
            for r in meta["results"].values():
                r["made_with"]["whiten"] = True
        for m, r in meta["results"].items():
            got = Results([], arrays[f"{m}.freqs"], arrays[f"{m}.vels"], r["images_key"], r["made_with"], r["spacing"])
            for i, row in enumerate(r["positions"]):
                part = {}
                for name, kind in (("curve", Curve), ("profile", Profile)):
                    if name in row:
                        pre = f"{m}.{i}.{name}."
                        part[name] = kind(**row[name], **{k[len(pre):]: a for k, a in arrays.items() if k.startswith(pre)})
                got.positions.append(Position(row["x"], use=row["use"], **part))
            p.results[m] = got
        return p


def _split(meta, arrays):
    """Results of a format 1 file, which held both methods at each position, one method at a time."""
    results, out = {}, {}
    for m in METHODS:
        rows = []
        for i, old in enumerate(meta["positions"]):
            if m not in old["curves"]:
                continue
            row = dict(x=old["x"], use=True)
            for name, group in (("curve", "curves"), ("profile", "profiles")):
                if m in old[group]:
                    row[name] = old[group][m]
                    pre = f"p{i}.{group}.{m}."
                    out.update({f"{m}.{len(rows)}.{name}.{k[len(pre):]}": a for k, a in arrays.items() if k.startswith(pre)})
            rows.append(row)
        if rows:
            out.update({f"{m}.freqs": arrays["freqs"], f"{m}.vels": arrays["vels"]})
            results[m] = dict(images_key=meta["images_key"], made_with=meta["made_with"], spacing=meta["spacing"], positions=rows)
    return results, out
