# WVL SWDash

Desktop app that turns active-shot MASW records into a 2D shear-wave velocity (Vs) section and shows how far the result can be trusted. Two methods are available: Common Zone and CMPCC.

![The app with the Vs section of the demo line](docs/app-section.png)

## Start

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/). On Windows: `winget install --id=astral-sh.uv -e`
2. Start the app:
   - **Windows:** double-click `run.bat`
   - **macOS (Apple chip) and Linux:** run `./run.sh`

uv installs the right Python and the libraries by itself. The first start downloads them and needs an internet connection. To learn the app, choose **Open the demo line**.

## Choose a method

Pick **Common Zone** or **CMPCC** at the top right. Every page then shows that method only. Each method keeps its own images, picks and profiles, so you can switch without losing work.

| Method | How it makes one dispersion image |
| --- | --- |
| Common Zone | One image per shot for a fixed group of receivers, normalised and stacked |
| CMPCC | Trace pairs are correlated, grouped by midpoint, stacked by spacing, then transformed (Hayashi and Suzuki, 2004) |

## Example results

### Demo line with Common Zone

A calculated line with 26 shots and 96 receivers, so the true ground is known. It changes at 48 m. Noise is added; reflections and higher modes are not included.

**Shot gather and its dispersion curve at 23.5 m.** The dark traces are the ones used. One of the 13 shots is shown.

![Shot gather and dispersion curve of the demo line](docs/demo-dispersion.png)

**Inversion at 23.5 m.** The step at 4 m comes out as a gradual rise, because surface waves cannot tell the two apart within the pick error.

![Vs profile and fit of the demo line](docs/demo-profile.png)

**2D section.** Triangles mark the calculated profiles. The section is blank below the depth limit.

![2D Vs section of the demo line](docs/demo-section.png)

Away from the change at 48 m and above the depth limit, the typical (median) Vs error is 1.4%, and one cell in ten is off by more than 13%. The 68% band holds the true Vs in 72% of the cells.

### Field line with CMPCC

25 hammer shots on 96 receivers, 1.5 m apart: the public test line of [PAC](https://github.com/JoseCunhaTeixeira/PAC). The picks are automatic and were not corrected, and the true ground is not known, so read this as an example of the output and not as a checked result.

![Shot gather and dispersion curve of the field line](docs/field-dispersion.png)

![Vs profile and fit of the field line](docs/field-profile.png)

![2D Vs section of the field line](docs/field-section.png)

`uv run docs/figures.py` draws the demo figures again.

## Steps

1. **Geometry.** Import SEG-2, SEG-Y or SU files. Positions come from the headers, or are typed, pasted or filled evenly, including roll-along. The page shows the line map, the coverage and any position that disagrees with the arrivals.
2. **Preprocessing.** Clean the records, and see each one and its spectrum before and after. The original data stay in the project, so everything can be undone.
   - **Traces:** mark dead or reversed traces, find bad ones, compare, stack or subtract two records, join spreads, sort, and correct the trigger time or sample interval.
   - **Filters:** average removal, frequency filter, wavelet noise removal, F-K filter and gain (AGC), used on every record in this order.
   - **Mute:** by velocity for every record, or drawn by hand for one record.

   ![Filters on the preprocessing page](docs/app-preprocessing.png)

3. **Dispersion.** Make the images. Each position shows its input shot gather beside the dispersion curve; step through the shots with the arrows. With CMPCC you can also show the stacked correlations. Choose the colour map and the smoothing. Correct the picks by dragging, erase them, or track the ridge again from a clicked point.
   ![Picking on the dispersion page](docs/app-dispersion.png)

4. **Vs section.** Invert, then click a column of the section, or tick it in the table, to show or hide its 1D profile. Up to eight can be shown together. Untick **In section** to leave a profile out. Export the results.

**Export results** writes `dispersion_curves.csv`, `vs_profiles.csv`, `positions.csv`, `settings.json` and `section.png`. A project is one `.swd` file that holds the records, edits, settings and results.

## How the numbers are made

| Shown | Meaning |
| --- | --- |
| Uncertainty of a pick | Spread of the automatic picks when the shots are redrawn at random. It stays the same when a pick is moved by hand. |
| Smooth curve | Penalised least squares along log frequency, weighted by the uncertainty. The line goes into the inversion, the picks stay. |
| Smooth image | A light blur for viewing, snapping and tracking. Automatic picks come from the original image. |
| Interpolated section | Linear between the profiles, for display only. Triangles mark the calculated profiles. |
| Filled picks | Wavelength between two receiver spacings and the zone length (Common Zone) or the largest pair spacing (CMPCC). Only these are inverted. |
| Band around a Vs profile | Middle 68% of the models that fit the curve within its error, sampled evenly |
| Depth limit | Half the longest wavelength used |
| Vs30 | Given only where the depth limit reaches 30 m |

## When to use the filters

Both methods treat every frequency on its own and use only its phase. This decides which filters matter:

| Filter | Effect on the dispersion curve |
| --- | --- |
| Average removal, frequency filter | Almost none inside the pass band. They mainly clear the view. Frequencies that are cut out are lost for picking. |
| Wavelet noise removal | Can steady the picks when the noise is random |
| F-K filter | Removes fast body waves and waves that come back. It can also make noise look like a wave inside the velocity range, so compare the pick uncertainty with and without it. |
| AGC | Lifts noise as well as signal and seldom helps |
| Mute | Removes other waves where they are separate in time. Too narrow a mute harms the low frequencies. |

The tools follow the trace editor of ZondST2D. First-arrival picking, amplitude collection and reflection tools are left out, because they serve refraction and reflection work. Gain per trace is left out because it cannot change a result that uses only the phase.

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
| `tests` | `uv run pytest` |

The libraries are listed in `pyproject.toml` and fixed to exact versions in `uv.lock`. `uv add name` adds one, `uv lock --upgrade` moves to newer versions.

Every change is written in [CHANGELOG.md](CHANGELOG.md).

The [knowledge base](docs/knowledge_base.md) holds the decisions, methods, test results, lessons, open questions and references behind the app.
