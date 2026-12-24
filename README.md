# WVL SWDash

Desktop app that turns active-shot MASW records into a 2D shear-wave velocity (Vs) section and shows how far the result can be trusted. Three methods are available: Common Zone, CMPCC and two-station CWTCC.

![The app with the Vs section of the demo line](docs/app-section.png)

## Requirements

| What | Needed |
| --- | --- |
| Computer | 64-bit Windows, macOS 14 or newer on an Apple chip, or 64-bit Intel/AMD Linux from about 2022 on (glibc 2.34, such as Ubuntu 22.04). Tested on Linux so far. |
| Python | 3.12 only. evodcinv needs NumPy 1.x, which has no ready-made build for Python 3.13 or newer. |
| uv | Any recent version. It prepares Python and the packages. |
| Disk and internet | About 1 GB of disk. Internet is needed for the setup only. |

These packages are used directly. uv installs them, and the smaller packages they need, in the versions fixed in `uv.lock`:

| Package | Version | Used for |
| --- | --- | --- |
| numpy | 1.26.4 | Calculations |
| scipy | 1.17.1 | Filters |
| obspy | 1.5.2 | Reading SEG-2, SEG-Y and SU files |
| pywavelets | 1.10.0 | Wavelet noise removal |
| disba | 0.7.0 | Theoretical dispersion curves |
| evodcinv | 2.2.2 | Inversion of the curves to Vs |
| pyside6-essentials | 6.12.1 | Windows and buttons |
| pyqtgraph | 0.14.0 | Interactive plots |
| matplotlib | 3.11.2 | Colour maps and README figures |

## Set up once with uv

[uv](https://docs.astral.sh/uv/) prepares everything the app needs before it can run. It does three things:

- **Python:** it finds Python 3.12, or downloads it if the computer has none. Another Python version on the computer is left alone.
- **Packages:** it installs the exact versions in `uv.lock`, so every computer calculates with the same packages.
- **Own folder:** it puts them in `.venv` inside this folder, so they cannot disturb other programs. To remove them, delete `.venv`.

1. Install uv:
   - **Windows:** `winget install --id=astral-sh.uv -e`, then open a new terminal
   - **macOS and Linux:** follow the [uv installation page](https://docs.astral.sh/uv/getting-started/installation/)
2. Open a terminal in the folder of SWDash and run:

   ```
   uv sync --locked --no-dev
   ```

Run the same command again after each update of SWDash.

## Run the app

- **Windows:** double-click `run.bat`
- **macOS and Linux:** run `./run.sh`

These two files only start the app. They install nothing and need neither uv nor the internet. If the setup is missing, they say so. To learn the app, choose **Open the demo line**.

## Choose a method

Pick **Common Zone**, **CMPCC** or **Two-station CWTCC** at the top right. Every page then shows that method only. Each method keeps its own images, picks and profiles, so you can switch without losing work.

| Method | How it makes one dispersion image |
| --- | --- |
| Common Zone | One image per shot for a fixed group of receivers, normalised and stacked |
| CMPCC | Trace pairs are correlated, grouped by midpoint, stacked by spacing, then transformed (Hayashi and Suzuki, 2004) |
| Two-station CWTCC | A curve is measured between single pairs of receivers in the time-frequency domain, and tomography turns all pairs into one curve per position (Ikeda and Tsuji, 2020) |

Two-station CWTCC is meant for ground that changes along the line. It takes several times longer than the others.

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

### Both lines with Two-station CWTCC

**Demo line.** The change at 48 m is sharper than with the other methods. Between 4 and 12 m from it, the typical (median) error of the phase velocity is 0.7%, against 3.0% with Common Zone and 5.0% with CMPCC. The demo line is calculated with the same straight-path rule that the tomography assumes, so expect less on real ground.

![2D Vs section of the demo line with Two-station CWTCC](docs/demo-cwtcc-section.png)

**Field line.** Automatic picks, not corrected. The true ground is not known. The image shows the pairs centred at the position, and the picks come from the tomography.

![Shot gather and dispersion curve of the field line with Two-station CWTCC](docs/field-cwtcc-dispersion.png)

![2D Vs section of the field line with Two-station CWTCC](docs/field-cwtcc-section.png)

`uv run docs/figures.py` draws the demo figures again, and `uv run docs/figures.py cwtcc` draws them with another method.

## Steps

1. **Geometry.** Import SEG-2, SEG-Y or SU files. Positions come from the headers, or are typed, pasted or filled evenly, including roll-along. The page shows the line map, the coverage and any position that disagrees with the arrivals.
2. **Preprocessing.** Clean the records, and see each one and its spectrum before and after. The original data stay in the project, so everything can be undone.
   - **Traces:** mark dead or reversed traces, find bad ones, compare, stack or subtract two records, join spreads, sort, and correct the trigger time or sample interval.
   - **Filters:** average removal, frequency filter, wavelet noise removal, F-K filter and gain (AGC), used on every record in this order.
   - **Mute:** by velocity for every record, or drawn by hand for one record.

   ![Filters on the preprocessing page](docs/app-preprocessing.png)

3. **Dispersion.** Make the images. Each position shows its input shot gather beside the dispersion curve; step through the shots with the arrows. With CMPCC and Two-station CWTCC you can also show the stacked correlations. Choose the colour map and the smoothing. Correct the picks by dragging, erase them, or track the ridge again from a clicked point.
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
| Filled picks | Wavelength between two receiver spacings and the zone length (Common Zone) or the largest pair spacing (CMPCC and Two-station CWTCC). Only these are inverted. |
| Band around a Vs profile | Middle 68% of the models that fit the curve within its error, sampled evenly |
| Depth limit | Half the longest wavelength used |
| Vs30 | Given only where the depth limit reaches 30 m |

## When to use the filters

All methods treat every frequency on its own and use only its phase. This decides which filters matter:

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
