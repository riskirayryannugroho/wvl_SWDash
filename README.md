# WVL SWDash

Desktop app that turns active-shot MASW records into a 2D shear-wave velocity (Vs) section by two methods, Common Zone and CMPCC, and shows how far each result can be trusted.

![The app with the Vs section of the demo line](docs/app-section.png)

## Start

Install [Python 3.12](https://www.python.org/downloads/), then:

- **Windows:** double-click `run.bat`
- **macOS and Linux:** run `./run.sh`

The first start downloads the libraries and needs an internet connection. To learn the app, choose **Open the demo line**.

## Example results

### Demo line, where the true ground is known

A calculated line with 26 shots and 96 receivers. The ground changes at 48 m. Noise is added; reflections and higher modes are not included.

**Dispersion curves at 23.5 m.** Both methods follow the true curve.

![Dispersion images and curves of the demo line](docs/demo-dispersion.png)

**Inversion at 23.5 m.** Bands hold the middle 68% of the models that fit, dotted lines are the depth limits. The step at 4 m comes out as a gradual rise, because surface waves cannot tell the two apart within the pick error.

![Vs profile and fit of the demo line](docs/demo-profile.png)

**2D section.** Triangles mark the calculated profiles. The two methods disagree on both sides of the step at 48 m, which is where one layered model cannot be right.

![2D Vs section of the demo line](docs/demo-section.png)

| Away from the step, above the depth limit | Common Zone | CMPCC |
| --- | --- | --- |
| Typical (median) Vs error | 1.4% | 1.6% |
| Error exceeded by one cell in ten | 13% | 16% |
| Cells where the 68% band holds the true Vs | 72% | 73% |

### Field line

25 hammer shots on 96 receivers, 1.5 m apart: the public test line of [PAC](https://github.com/JoseCunhaTeixeira/PAC). The picks are automatic and were not corrected. The true ground is not known.

![Dispersion images and curves of the field line](docs/field-dispersion.png)

![2D Vs section of the field line](docs/field-section.png)

The large disagreement near 113 to 119 m means that at least one automatic pick there follows the wrong ridge. Correct it on the Dispersion page before using that part.

`python docs/figures.py` draws the demo figures again.

## Steps

1. **Geometry.** Import SEG-2, SEG-Y or SU files. Positions come from the headers, or are typed, pasted or filled evenly, including roll-along. The page shows the line map, the coverage and any position that disagrees with the arrivals.
2. **Shot gathers.** Click traces to mark them dead or reverse them, find bad traces, stack repeats, and mute outside the surface-wave cone.
3. **Dispersion.** Make both images at every position. Choose the colour map and the smoothing. Correct the picks by dragging, erase them, or track the ridge again from a clicked point.
   ![Picking on the dispersion page](docs/app-dispersion.png)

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
| Band around a Vs profile | Middle 68% of the models that fit the curve within its error, sampled evenly |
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
