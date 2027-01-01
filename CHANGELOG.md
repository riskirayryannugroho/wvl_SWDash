# Change log

Every change to SWDash is written here, newest first. New changes go under **Unreleased** until the version number in `maswapp/__init__.py` is raised.

## Unreleased

### Added
- **One Ensemble**, a new method, first in the **Method** list. One shot gather, or a section of it, gives one dispersion curve and one Vs profile, and several of them join into a 2D section.
  - Dispersion page: drag the section on the gather, then press *Add this section*. *Add every record* adds one profile per record, for gathers prepared in other software with one file per profile.
  - A section starts as all traces on the longest side of the shot. If the shot is at an end or outside the receivers, that is the whole record.
  - The list of ensembles takes typed or pasted values for the first and last receiver and for the position of the profile. An empty position means the middle of the receivers used.
  - The page shows the deepest possible result while the section is dragged, and says when the nearest receiver is close to the source or the source is inside the section.
  - The uncertainty comes from redrawing the receivers, because there is only one shot. It cannot show an error that comes from the shot itself.
  - Two profiles at one position cannot both be in the section. The first is used, and the Vs section page lets you choose the other.
  - The exported tables name the record and the receivers behind each result.
- Import: SEG-Y and SU records without coordinates use the source-receiver distances in their headers, if these are evenly spaced. The app says so, because only One Ensemble can work with them as they are.
- **Two-station CWTCC**, a third method in the **Method** list, after Ikeda and Tsuji (2020). It measures a dispersion curve between single pairs of receivers with a wavelet transform, and turns all pairs into one curve per position by tomography. It keeps its own images, picks and profiles like the other methods.
  - Two settings of its own: *Smallest pair spacing* and *Sideways smoothing*.
  - Positions reach closer to the ends of the line than with the other methods.
  - Where it differs from the paper is listed in the knowledge base.
- README: how each of the three methods works, step by step, with the references.
- `docs/figures.py` can draw the demo line with any method, for example `uv run docs/figures.py cwtcc`.
- Dispersion page: **a blue trace on the input shot gather shows where the 1D profile will be**. A dashed blue line marks the exact position, because it can fall between two receivers.
- Vs section page: **1D Vs before inversion**, read straight off the picks at a third of the wavelength and drawn dashed. *Before inversion* and *After inversion* switch the two on and off. Positions can now be shown before they are inverted; their triangles are hollow.
- Vs section page: **the inversion is drawn step by step**. The 1D graph and the fit follow the best model so far, then the spread of the models that fit. The chosen position comes first, then the others.
- Vs section page: **Vertical scale**. The section is drawn at true scale (1:1) by default, so a metre of depth is as long as a metre along the line. Raise it to enlarge the depths, or tick *Stretch to fill the window* for the earlier look. `section.png` follows it.
- Vs section page: **Smooth section**, off by default, beside *Interpolate between profiles*. *Sideways* and *In depth* set the blur in metres, and 0 switches a direction off. It starts light: half the distance between profiles sideways, and 0.3 m in depth. Both change the display and `section.png` only. The title of the section says which are on.
- `HANDOFF.md`: what has been prepared, what is open, and every reference used, with how far each was checked.
- `docs/figures.py` also prints how far the picks of the demo line are from the true curves.
- Knowledge base in `docs/knowledge_base.md`: decisions, methods, settings, test results, lessons, open questions and references. The README links to it.

### Changed
- Colours: dispersion images start in viridis, and the Vs section in rainbow (jet). Both can still be changed, and a colour map chosen earlier on a computer is kept.
- Dispersion page: limits, uncertainty bars and the forward and reverse curves have a white edge, so they show on dark colours.
- Vs section page: the depth setting now reads *Depth (0 = automatic)*, because it depends on the method. Its effect is the same.
- Vs section page: the table takes the height that the section leaves free.
- **CMPCC keeps the amplitudes when it correlates and stacks**, as Hayashi and Suzuki (2004) do, after a comparison with the full paper. Clear, strong pairs now count more than weak ones. New CMPCC results differ from older ones, and Two-station CWTCC changes slightly because it uses the CMPCC curve.
  - The new setting *Remove amplitude first* brings the old way back. Older projects with CMPCC or Two-station CWTCC results open with it on, so their images and picks stay valid.
  - What still differs from the paper, and why, is listed in the README and the knowledge base.
- README figures of the field line with CMPCC, and of both lines with Two-station CWTCC, are drawn again.
- **Common Zone is now called Moving Zone.** Only the name changed: settings, results and saved projects stay as they are. Entries of older versions below keep the old name.
- Documents: references to commercial software are removed.
- References: every DOI was checked against Crossref or DataCite. Shortened titles are completed, and sources that the app relied on without naming them are added.
- Cancel stops images and inversion sooner: no further position is started once it is pressed. Those already being calculated still finish.
- Calculations use one thread per worker process. More threads only waited for each other.
- New project file format (6). Older projects still open and stay up to date.

## 0.3.1 (2026-12-23)

### Added
- README: requirements (computer, Python, packages with versions) and why uv is needed.

### Changed
- Setup and running are separate steps. `uv sync --locked --no-dev` prepares Python and the packages. `run.bat` and `run.sh` only start the app, and say so when the setup is missing.

## 0.3.0 (2026-12-23)

### Added
- This change log.
- **Preprocessing** page after Geometry, in place of Shot gathers, with these trace tools:
  - Frequency filter (low pass, high pass, band pass, band reject) with the spectrum before and after; its corners can be dragged.
  - Average removal in a window, wavelet noise removal, F-K filter by velocity, and AGC.
  - Mute drawn by hand for one record, beside the mute by velocity.
  - Two records laid over each other, with their correlation and a time shift, to stack or subtract them.
  - Joining of records with one source position and different receivers.
  - Trigger correction and sample interval, for one record or all.
  - Sorting and removing of records.
- `settings.json` in the export lists the preprocessing.

### Changed
- The band-pass on the record page used to change the display only. The frequency filter now acts on the data, and **Show: Original** gives the untouched record.
- New project file format. Older projects still open and stay up to date.
- PyWavelets is a new library; uv installs it at the next start.

## 0.2.0 (2026-12-23)

### Added
- **Method** list at the top right: Common Zone or CMPCC. Every page shows the chosen method only, and each method keeps its own images, picks and profiles.
- Dispersion page: the input shot gather beside its dispersion curve, with the traces used drawn dark and arrows to step through the shots. CMPCC can also show the stacked correlations.
- Vs section page: click a column, or tick it in the table, to show or hide its 1D profile, up to eight at once.
- Vs section page: untick **In section** to leave a profile out of the section.

### Changed
- uv installs Python and the libraries. `pyproject.toml` and `uv.lock` replace `requirements.txt`, and `run.bat` and `run.sh` start the app through uv.
- New project file format. Older projects still open, but their images are marked out of date and must be made again.
- README and its figures show one method at a time.

### Removed
- Side-by-side views of the two methods, and the plot of their velocity difference in %.

## 0.1.0 (2026-12-23)

### Added
- First version: geometry, shot gathers, dispersion images by Common Zone and CMPCC with picking, inversion, 2D Vs section, project files and export.
- Demo line with a known true ground.
- Colour map choice for the dispersion image and the Vs section.
- Smoothing of the dispersion image (display) and of the dispersion curve (goes into the inversion).
- Interpolation between profiles in the Vs section, for display only.
- Example results in the README, and the script that draws them.

### Fixed
- The uncertainty band of the Vs profiles was far too narrow. On the demo line the 68% band held the true Vs in about 5% of the cells, and now in 72%.
