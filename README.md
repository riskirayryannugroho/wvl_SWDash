# WVL SWDash

Desktop app that turns active-shot MASW records into a 2D shear-wave velocity (Vs) section by two methods, Common Zone and CMPCC, and shows how far each result can be trusted.

![Vs section of the demo line](docs/section.png)

## Start

Install [Python 3.12](https://www.python.org/downloads/), then:

- **Windows:** double-click `run.bat`
- **macOS and Linux:** run `./run.sh`

The first start downloads the libraries and needs an internet connection. To learn the app, choose **Open the demo line**.

## Steps

1. **Geometry.** Import SEG-2, SEG-Y or SU files. Positions come from the headers, or are typed, pasted or filled evenly, including roll-along. The page shows the line map, the coverage and any position that disagrees with the arrivals.
2. **Shot gathers.** Click traces to mark them dead or reverse them, find bad traces, stack repeats, and mute outside the surface-wave cone.
3. **Dispersion.** Make both images at every position. Choose the colour map and the smoothing. Correct the picks by dragging, erase them, or track the ridge again from a clicked point.
4. **Vs section.** Invert, compare the two sections, and export.

**Export results** writes `dispersion_curves.csv`, `vs_profiles.csv`, `positions.csv`, `settings.json` and `section.png`. A project is one `.swd` file that holds the records, edits, settings and results.

## How the numbers are made

| Shown | Meaning |
| --- | --- |
| Uncertainty of a pick | Spread of the automatic picks when the shots are redrawn at random. It stays the same when a pick is moved by hand. |
| Smooth curve | Penalised least squares along log frequency, weighted by the uncertainty. The line goes into the inversion, the picks stay. |
| Smooth image | A light blur for viewing, snapping and tracking. Automatic picks come from the original image. |
| Interpolated section | Linear between the profiles, for display only. Triangles mark the calculated profiles. |
| Filled picks | Wavelength between two receiver spacings and one zone length. Only these are inverted. |
| Band around a Vs profile | Middle 68% of all models that fit the picks within their error |
| Depth limit | Half the longest wavelength used |
| Vs30 | Given only where the depth limit reaches 30 m |

Common Zone makes one image per shot for a fixed group of receivers, normalises and stacks them. CMPCC follows Hayashi and Suzuki (2004): trace pairs are correlated, grouped by midpoint, stacked by spacing, then transformed.

## Limits of this version

- Fundamental-mode Rayleigh waves only
- Offsets are distances along the line; elevation only shifts the drawing of the section
- Each position is inverted on its own, without a lateral constraint
- Map coordinates are projected onto one straight line, so import all files of a line together

## Code

| Folder | Content |
| --- | --- |
| `maswapp/core` | Processing, without any interface code |
| `maswapp/core/inversion.py` | The only file that knows the inversion engine. Add another to `ENGINES`. |
| `maswapp/ui` | The four pages |
| `tests` | `pip install pytest`, then `python -m pytest tests` |
