"""Read shot records: SEG-2, SEG-Y and SU. Positions are taken from the headers when present."""
import os
import warnings

import numpy as np
import obspy

from .project import Shot

EXTENSIONS = ("dat", "sg2", "seg2", "sgy", "segy", "su")


def read_file(path):
    """All shot records in one file, as a list of Shot."""
    with open(path, "rb") as f:
        head = f.read(2)
    name = os.path.basename(path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")         # ObsPy warns about every SEG-2 delay and header
        try:
            if head in (b"\x55\x3a", b"\x3a\x55"):
                return [_seg2(obspy.read(path, format="SEG2"), name)]
            fmt = "SU" if path.lower().endswith(".su") else "SEGY"
            return _segy(obspy.read(path, format=fmt, unpack_trace_headers=True), name, fmt.lower())
        except Exception as e:
            raise ValueError(f"{name}: could not be read as SEG-2, SEG-Y or SU ({e})") from e


def _stack(traces, name):
    dts = {round(t.stats.delta, 9) for t in traces}
    if len(dts) > 1:
        raise ValueError("channels have different sampling")
    n = min(t.stats.npts for t in traces)
    return np.array([t.data[:n] for t in traces], np.float32), float(traces[0].stats.delta)


def _number(text):
    """First number of a header value such as '12.50' or '12.5 0.0 0.0'; NaN if there is none."""
    try:
        return float(str(text).split()[0])
    except (ValueError, IndexError):
        return np.nan


def _heights(text):
    parts = str(text).split()
    return _number(parts[2]) if len(parts) > 2 else 0.0


def _seg2(st, name):
    data, dt = _stack(st, name)
    h = [t.stats.seg2 for t in st]
    rx = np.array([_number(x.get("RECEIVER_LOCATION")) for x in h])
    rz = np.nan_to_num([_heights(x.get("RECEIVER_LOCATION")) for x in h])
    sx = _number(h[0].get("SOURCE_LOCATION"))
    sz = float(np.nan_to_num(_heights(h[0].get("SOURCE_LOCATION"))))
    delay = _number(h[0].get("DELAY", 0))
    unit = 0.3048 if str(h[0].get("UNITS", "")).upper().startswith("FEET") else 1.0
    rx, sx = _usable(rx * unit, sx * unit)
    return Shot(name, data, dt, 0.0 if np.isnan(delay) else delay, rx, rz * unit, sx, sz * unit)


def _usable(rx, sx):
    """Drop header positions that are clearly unset, such as every receiver at 0."""
    if len(rx) > 1 and (np.isnan(rx).any() or len(np.unique(rx)) < len(rx)):
        return np.full(len(rx), np.nan), np.nan
    return rx, sx


def _offsets(values, scale):
    """Source-receiver distances of a gather prepared elsewhere, or None. The header holds whole numbers, so uneven
    steps mean that they were rounded and cannot be used."""
    d = np.array(values, float) * scale
    steps = np.diff(d)
    if len(d) < 3 or steps[0] == 0 or not np.allclose(steps, steps[0], rtol=0.01):
        return None
    return d


def _segy(st, name, fmt):
    groups = {}
    for t in st:
        groups.setdefault(t.stats[fmt].trace_header.original_field_record_number, []).append(t)
    out = []
    for rec, traces in groups.items():
        data, dt = _stack(traces, name)
        h = [t.stats[fmt].trace_header for t in traces]
        k = h[0].scalar_to_be_applied_to_all_coordinates
        k = 1.0 if k == 0 else (float(k) if k > 0 else 1.0 / -k)
        e = h[0].scalar_to_be_applied_to_all_elevations_and_depths
        e = 1.0 if e == 0 else (float(e) if e > 0 else 1.0 / -e)
        gx = np.array([[x.group_coordinate_x, x.group_coordinate_y] for x in h], float) * k
        s = np.array([h[0].source_coordinate_x, h[0].source_coordinate_y], float) * k
        rx, sx = _usable(gx[:, 0], s[0])
        offsets = None
        if np.isnan(rx).all():
            offsets = _offsets([x.distance_from_center_of_the_source_point_to_the_center_of_the_receiver_group for x in h], k)
            if offsets is not None:
                rx, sx = offsets, 0.0
        rz = np.array([x.receiver_group_elevation for x in h], float) * e
        shot = Shot(name if len(groups) == 1 else f"{name} #{rec}", data, dt,
                    h[0].delay_recording_time / 1000.0, rx, rz, sx,
                    h[0].surface_elevation_at_source * e)
        shot.offsets_only = offsets is not None
        if np.ptp(gx[:, 1]) > 0 and len(np.unique(gx, axis=0)) == len(gx):
            shot.map = gx, s                    # real map coordinates: see read_files
        out.append(shot)
    return out


def read_files(paths):
    """Read many files as one line. Returns the shots, the files that failed and a note."""
    shots, failed, note = [], [], ""
    for p in paths:
        try:
            shots += read_file(p)
        except (ValueError, OSError) as e:
            failed.append(str(e))
    mapped = [s for s in shots if hasattr(s, "map")]
    if mapped:
        _project(mapped)
        note = ("Map coordinates were projected onto one straight line that starts at the first receiver. "
                "Import all files of a line together, so that they share it.")
    bare = [s for s in shots if getattr(s, "offsets_only", False)]
    if bare:
        x = bare[0].rx
        note = (f"{note}\n\n" if note else "") + (
            f"{len(bare)} records hold only the distance from source to receiver, so their source is put at 0 m "
            f"({bare[0].name}: receivers from {x[0]:g} to {x[-1]:g} m). Check these distances. They are enough for One Ensemble, where you "
            "type the place of each profile. The other methods need real positions.")
    return shots, failed, note


def _project(shots):
    """Map coordinates to distance along the best straight line through all receivers."""
    g = np.concatenate([s.map[0] for s in shots])
    centre = g.mean(axis=0)
    d = np.linalg.svd(g - centre, full_matrices=False)[2][0]
    if d[np.argmax(np.abs(d))] < 0:
        d = -d
    start = ((g - centre) @ d).min()
    for s in shots:
        s.rx = np.round((s.map[0] - centre) @ d - start, 3)
        s.sx = round(float((s.map[1] - centre) @ d - start), 3)
        del s.map
