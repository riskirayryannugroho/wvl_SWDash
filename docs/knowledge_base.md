# SWDash knowledge base

What the project knows: why the app works the way it does, what was decided, what was tested, and what is still open. It is written so that a person or a new Claude session can continue without reading the project chats.

This page describes version 0.3.1 with the unreleased changes in the change log, on 24 December 2026. [HANDOFF.md](../HANDOFF.md) is the short version of it, the [README](../README.md) explains how to use the app, and the [change log](../CHANGELOG.md) lists what changed. When one of them disagrees with this page, trust the code first, and correct this page.

1. [Decisions](#1-decisions)
2. [Processing chain](#2-processing-chain)
3. [Methods](#3-methods)
4. [Settings](#4-settings)
5. [Test results](#5-test-results)
6. [Lessons](#6-lessons)
7. [Limits and open questions](#7-limits-and-open-questions)
8. [Ideas for later](#8-ideas-for-later)
9. [Other software](#9-other-software)
10. [Licences](#10-licences)
11. [Test data](#11-test-data)
12. [Working on the code](#12-working-on-the-code)
13. [References](#13-references)
14. [Terms](#14-terms)

## 1. Decisions

Made by Ray on 22 to 24 December 2026.

| Topic | Decision |
| --- | --- |
| Data | Active shots only in the first version |
| Release | Internal use only. Giving the app to anyone outside reopens the [licence question](#10-licences) |
| Build | Our own app that reuses libraries. PAC, an open-source MASW app, stays an independent check |
| Interface | Desktop app in PySide6 |
| Packages | Python and all libraries are managed by uv. Setup is a separate step from running |
| Moving Zone | One dispersion image per shot for a fixed group of receivers, then stacked |
| CMPCC | The procedure of Hayashi and Suzuki (2004). Revised against the full paper on 24 December 2026, at Ray's request |
| Two-station CWTCC | The method of Ikeda and Tsuji (2020), added as a third option |
| One Ensemble | One shot gather or a section of it gives one curve and one profile. Also for normal shot gathers prepared outside the app, one file per profile (Ray, 1 January 2027) |
| Colours | Viridis for dispersion images, rainbow (jet) for the Vs section (Ray, 1 January 2027) |
| Choice of method | One Ensemble, Moving Zone, CMPCC and Two-station CWTCC are options, in this order (Ray, 1 January 2027). The app shows one at a time and does not compare them |
| Dispersion page | The input shot gather stands beside its dispersion curve |
| Preprocessing | A step after import and geometry, with the trace tools that suit active-shot MASW |
| Vs section page | Each 1D profile is shown or hidden by clicking. The 1D Vs before and after inversion can be switched on and off, and the inversion is drawn step by step (Ray, 28 December 2026). The section is at true scale (1:1) unless changed (Ray, 29 December 2026) |
| Smoothing | The dispersion image and the picked curve can be smoothed. The Vs section can be interpolated and smoothed for display, each with its own switch. There is no smoothing in the inversion for now |
| Change log | Every change to the app is written in `CHANGELOG.md`, as part of the same work |

**Assumed, not confirmed by Ray:** Rayleigh waves, and roughly the top 100 m.

**Replaced:** the first plan treated comparing the two methods as the platform's main advantage. That comparison was removed in version 0.2.0. Older project documents still describe it.

## 2. Processing chain

| Step | What happens | Code in `maswapp/core` |
| --- | --- | --- |
| 1. Import | Reads SEG-2, SEG-Y and SU. Positions come from the headers when they look usable | `importers.py` |
| 2. Geometry | Positions along one line, roll-along, coverage, and a check of positions against arrivals | `geometry.py` |
| 3. Preprocess | Dead and reversed traces, stacking and joining of records, timing, filters, mute | `preprocess.py`, `geometry.py`, `line.py` |
| 4. Image | The chosen method gives one image per position. Two-station CWTCC solves the whole line at once and gives the picks too | `methods.py`, `imaging.py`, `twostation.py` |
| 5. Pick | Automatic ridge tracking with an uncertainty, then correction by hand | `methods.py`, `ui/dispersion.py` |
| 6. Smooth | Optional smoothing of the picked curve | `smooth.py` |
| 7. Invert | Finds the 1D Vs models that fit the curve | `inversion.py`, `sample.py` |
| 8. Section | Joins the profiles, applies the depth limit, exports | `section.py` |

## 3. Methods

### Preprocessing

The filters and the mute never change the recorded data. They are settings of the project, so they can be switched off at any time. All are off by default. They run in this order:

1. Take the mean off each trace and correct its polarity (always).
2. Remove the average in a moving window.
3. Frequency filter: low pass, high pass, band pass or band reject.
4. Wavelet noise removal.
5. F-K filter: keep waves that travel away from the source between two velocities.
6. AGC, which evens out the amplitude in time.
7. Mute, by velocity for every record or drawn by hand for one.

All methods measure velocity from the phase. In CMPCC the amplitude also sets how much each pair counts, and Two-station CWTCC uses the arrival time to keep other waves out. This decides what helps:

- **Start with bad traces and the mute.** Add a filter only if the pick uncertainty goes down.
- **Average removal and the frequency filter** change the curve very little inside the pass band. Frequencies that are cut out are lost for picking.
- **The F-K filter** can make noise look like a wave inside the velocity range. See the [field result](#field-line-the-true-ground-is-not-known).
- **AGC** lifts noise as well as signal, and seldom helps.
- **A mute that is too narrow** harms the low frequencies.
- **Joining spreads of one source** is sound only when the source and the trigger repeat well. A time difference between the hits becomes a false phase.

Every filter is symmetric in time, so it adds no phase shift of its own. Keep this rule for new filters. The design of the F-K filter is ours.

Left out on purpose: first-arrival picking, amplitude collection and reflection tools, which serve other methods, and gain per trace, which does not change the phase. It would change the weights in CMPCC, where *Remove amplitude first* does that job.

### One Ensemble

1. Take one record: all traces on the longest side of the shot (Ray, 1 January 2027), or those between two chosen receivers. Equal sides: the one with more live receivers.
2. Make the phase-shift image, and pick the curve.
3. Place the profile at the middle of the receivers used, or at a typed position.

Park et al. (1999) make a curve and a Vs profile from a single gather, so the method is well established. It is the same calculation as one shot of Moving Zone, which a test checks.

- **Longest wavelength:** the range of distances from the source. With the source inside the section this is less than the section length.
- **Uncertainty:** 40 redraws of the receivers, which is our own choice. It misses errors that come from the shot, such as the near field or sideways change.
- **Limits that do not apply:** *Smallest offset*, *Largest offset* and *Least number of shots*, because the user chooses the traces. The page warns when the nearest receiver is under 3 spacings from the source (Foti et al., 2018, advise 3 to 5).
- **Prepared gathers:** only normal shot gathers. Correlated gathers such as CMPCC would need the trace position read as a pair spacing, which is not built. Finished dispersion curves cannot be imported yet either.

### Moving Zone

1. Divide the line into zones of a chosen length and step. Zones may overlap.
2. For each zone, take every shot outside it whose nearest offset is allowed.
3. Make one image per shot from the zone's receivers, and normalise it at each frequency so that a strong shot cannot dominate.
4. Stack the images and pick the curve.
5. Invert it, and place the profile at the zone centre.

This method is our own design. The closest published methods are Socco et al. (2009), who add up the f-k spectra of several shots in a moving receiver window, and Neducza (2007), who adds up f-k spectra of shots on the same receivers. The app adds up phase-shift images instead, each scaled to a peak of 1. Luo et al. (2009) support placing the profile at the centre of the receivers.

**Trade-off:** a long zone reaches lower frequencies and greater depth, but blurs sideways change.

### CMPCC

After Hayashi and Suzuki (2004). The step numbers are those of the paper.

1. In each shot, correlate every pair of receivers on the same side of the source. A 24-trace gather gives up to 276 pairs.
2. Group the pairs from all shots by midpoint, within a bin width.
3. In each group, add up pairs with the same spacing. The source phase cancels in the correlation, so shots with different source signals can be added. Pairs with different spacings are never added here.
4. Order the sums by spacing. The result is the CMPCC gather, which looks like a shot gather.
5. Transform the gather into an image, as for a shot gather.
6. Pick the curve, invert it, and place the profile at the midpoint.

The app adds spectra where the paper adds time traces. The two are the same sum, and a test (`test_cmpcc_follows_the_paper`) compares them.

**Revised on 24 December 2026.** Until then the app removed the amplitude of every trace before correlating, so that all pairs counted the same. The paper does not do that. Now the amplitudes are kept, and a strong, clear pair counts more. The setting *Remove amplitude first* (`whiten`) brings the old way back. Projects made before the change open with it on, so their images and picks stay valid.

**What still differs from the paper, and why**

| Step | Paper | App | Why |
| --- | --- | --- | --- |
| Midpoint | Pairs with a common midpoint. No bin width is given | A bin, 2 receiver spacings wide by default | With even receivers one exact midpoint gives only every other spacing. Figures 8 and 10 of the paper show every spacing at 1 m receivers, so neighbouring midpoints must have been joined there too (our reading). A width of 1 receiver spacing does that. Twice as much lowered the largest errors on noisy data from 13% to 10% (table below) and cost no detail |
| Largest spacing | Every pair, up to 47 m with 48 receivers | 23 receiver spacings by default | Longer pairs blur sideways change: 4 to 12 m beside the change of the demo line the error rose from 3.8% to 11% |
| Offset | Every pair. The nearest offset in the field was 1 m | Limits on the nearest and largest offset | Near-field and body waves |
| Shots | Off one end | Either side of the pair, never between its receivers | Uses fixed spreads with shots along them |
| Amplitude in the transform | Not stated. The paper refers to Park et al. (1999) | Removed from the finished gather, as in Park et al. (1998) | Each spacing counts the same in the image |
| Picking | Largest amplitude at each frequency | Follows the ridge, never under two receiver spacings of wavelength | On noisy data one pick in ten was off by over 30% with the paper's rule, and by over 13% with ours |
| Vs inversion | Non-linear least squares with 15 layers; only Vs changes | The app's own inversion | One inversion for all methods, and it gives an uncertainty |

**What the change did**

| Curve error on the demo ground (median, and exceeded by one value in ten; over 12 m from the change; spacings up to 23 m; 4 noise seeds) | Amplitude removed (before) | Amplitude kept (now) |
| --- | --- | --- |
| Demo noise, bin 1 receiver spacing | 0.5%, 1.7% | 0.4%, 1.5% |
| Demo noise, bin 2 receiver spacings | 0.4%, 1.5% | 0.4%, 1.3% |
| Over three times the demo noise, bin 1 | 2.4%, 21% | 2.2%, 13% |
| Over three times the demo noise, bin 2 | 1.8%, 11% | 1.8%, 10% |

Beside the change nothing improved. On the field line the median uncertainty of a position fell from 15% to 7%, and it fell at 16 of 19 positions. **It rose at 3**: near 65 m it went from 5% to 12%, because a faster wave between 30 and 41 Hz became stronger. The true ground is not known there, so a smaller uncertainty does not prove a better curve.

**What the paper reports:** better sideways resolution than conventional MASW in a finite-difference model with a step, and on a field line in Hokkaido that agrees with ram soundings (N-values). We have not reproduced the gain, see [section 5](#cmpcc-against-the-example-of-the-paper). The text and the caption of its Figure 9 name the two sections the other way round, so do not quote that figure without checking.

**Weak points:** midpoints near the ends of the line have fewer pairs and shots. A loud bad trace or a strong wave of another kind can lead the sum, so mark bad traces first.

### Two-station CWTCC

After Ikeda and Tsuji (2020). CWTCC stands for continuous wavelet transform cross-coherence. The code is `twostation.py`, and its comments give the equation numbers of the paper.

1. For every pair of receivers with a suitable spacing, stack the cross-coherences of all shots. A shot counts when its nearest offset is at least the spacing of the pair.
2. Transform the stack into time and frequency with a complex Morlet wavelet.
3. Follow the time of the largest amplitude along frequency. This is the group velocity, and it places a time window on the surface wave.
4. In that window, find the phase velocity whose predicted phase fits best. Whole cycles stay open, so a CMPCC curve at the same midpoint decides between the possible velocities.
5. Keep wavelengths between a third of the pair spacing and twice the pair spacing.
6. At each frequency, tomography along the line turns the travel times of all pairs into a velocity for every cell of one receiver spacing.
7. Invert the curve at each position, as with the other methods.

**What differs from the paper**

| Step | Paper | App | Why |
| --- | --- | --- | --- |
| Pair spacings | 50 to 60 m only | From 6 receiver spacings to the largest pair spacing, each for its own wavelengths | Covers a wide band of frequencies |
| Group velocity | Followed from a clear frequency | The same, but only 0.5 to 1.2 times the CMPCC velocity is searched | On the field line some pairs followed another wave |
| Whole cycles | CMPCC velocity at one chosen frequency | Median over all usable frequencies | Needs no choice by hand |
| Tomography | Least squares | Pairs that disagree with the others count less | The same strays bent the field result |
| Smoothing weight | Not given | Half the largest pair spacing | Chosen on the demo line |
| Weight of a pair | Matrix with 1/error | 1/error squared | The usual form of weighted least squares |
| Vs inversion | Linearised, 25 layers | The app's own inversion | One inversion for all methods |

**What the image means:** it shows how well the pairs centred at the position agree with each velocity. The picks come from the tomography, so they can leave the ridge where the ground changes sideways. *Snap to the ridge* and *Track from here* follow the image, not the tomography.

**Weak points:** it leans on the CMPCC curve for the whole cycles, so a wrong CMPCC curve can shift a pair by one cycle. It needs shots at offsets of at least the pair spacing. The smoothing of the tomography also lowers the uncertainty, so do not compare uncertainties between methods.

### Image and picking

- The image is the phase-shift transform of Park et al. (1998), used for Moving Zone, CMPCC and One Ensemble.
- Picking starts at the clearest frequency and follows the ridge both ways, with at most 12% change of velocity per frequency step.
- **Uncertainty** is the spread of the automatic picks when whole shots are redrawn at random (40 times by default). It does not change when a pick is moved by hand.
- **Wavelength limits:** only picks between two receiver spacings and the zone length (or the largest pair spacing) are inverted. Shorter waves alias.

### Smoothing

- **Image:** a light Gaussian blur for viewing, snapping and tracking. Automatic picks always use the original image.
- **Curve:** penalised least squares on slowness, along log frequency, weighted by the uncertainty. Light is 0.5 octave and Strong is 1 octave. The smoothed line is what gets inverted, and the picks are kept.
- **Section:** linear interpolation between profiles, and a Gaussian blur. The blur has its own standard deviation along the line and in depth. They start at half the profile distance and 0.3 m, which is our own choice. The first version used a full profile distance and a tenth of the depth, which Ray found too strong, above all in depth. Each has its own switch, and both are for display only. The blur also evens out the fading, and it hides sharp steps.

### Inversion

1. evodcinv searches globally (competitive particle swarm, Luu et al., 2018) for layered models, using disba for the theoretical curves (the matrix of Dunkin, 1965, adapted from Computer Programs in Seismology, Herrmann, 2013). Each layer has its own thickness, Vs and Poisson's ratio (0.30 to 0.45). Density follows from Vp by the Nafe-Drake relation built into evodcinv, whose code names no paper for it.
2. Models that fit within the error are accepted. If none does, models within 1.5 times the best misfit are accepted.
3. `sample.py` then samples everything that fits evenly, with the stretch moves of Goodman and Weare (2010) and, every third step, differential moves in the manner of ter Braak (2006). The result is 400 models.
4. The profile shown is the median, and the band is the middle 68% of those models.

Vs may fall by at most 10% from one layer to the next by default. Raise *Largest Vs drop with depth* where a soft layer lies under a stiff one, because the default can hide it.

**Vs before inversion:** each phase velocity of the curve to invert, drawn at a third of its wavelength. Ikeda and Tsuji (2020) build their starting model with a one-third wavelength transform and do not say whether they scale the velocity. We use the phase velocity as it is. The profile is a rough guide to compare with; our search starts from random models.

**Live view:** evodcinv has no hook for its progress, so the engine counts and copies models in the misfit functions it hands over. The results are the same with and without it, which a test checks. The best model so far is drawn first, then the spread of the walkers of `sample.py`.

**Depth limit:** half the longest wavelength used. This follows the InterPACIFIC guidelines (Foti et al., 2018).

**Vs30:** given only where the depth limit reaches 30 m. That needs usable wavelengths of about 60 m, so the zone length or largest pair spacing must be at least 60 m as well.

## 4. Settings

The app suggests starting values from the geometry (`suggest` in `geometry.py`). They are a place to begin, not values to trust.

| Setting | How the app suggests it | Demo line, 1 m spacing | Field line, 1.5 m spacing |
| --- | --- | --- | --- |
| Zone length, largest pair spacing | 23 receiver spacings, less on short lines | 23 m | 34.5 m |
| Distance between profiles | About a sixth of the length above | 4 m | 6 m |
| Midpoint bin width | 2 receiver spacings | 2 m | 3 m |
| Smallest pair spacing (CWTCC) | 6 receiver spacings | 6 m | 9 m |
| Sideways smoothing (CWTCC) | Half the largest pair spacing | 11.5 m | 17.2 m |
| Smallest offset | 3 receiver spacings, or 4 (at least 4 m) when they are under 1.5 m | 4 m | 4.5 m |
| Largest offset | 2 zone lengths | 46 m | 69 m |

**Closer profiles do not mean finer detail.** Real sideways detail depends on the zone length or the pair spacings. Two to four receiver spacings between profiles is a reasonable start.

**What the guidelines say about the field layout**

| Item | Value | Source |
| --- | --- | --- |
| Array length | At least the longest wavelength wanted, about 2 times the target depth | Foti et al. (2018) |
| Receiver spacing | 0.5 to 4 m | Foti et al. (2018) |
| Receivers | 24 at least, 48 common | Foti et al. (2018) |
| Nearest offset | 3 to 5 receiver spacings | Foti et al. (2018) |
| Nearest offset, near-field rule | Over 0.5 times the longest wavelength; about 0.3 was enough in their field test | Park et al. (1999) |

The two offset rules can conflict on short arrays. The app does not warn about the near field yet.

## 5. Test results

### Demo line: the true ground is known

26 shots and 96 receivers at 1 m, with a change at 48 m. It holds the fundamental mode and noise only, so real data are harder.

| | Left of 48 m | Right of 48 m |
| --- | --- | --- |
| Top layer | 180 m/s, 4 m thick | 140 m/s, 7 m thick |
| Second layer | 280 m/s, 8 m thick | 240 m/s, 8 m thick |
| Below | 450 m/s | 450 m/s |

Suggested settings and no filters, run on 24 December 2026 after the change of CMPCC. `docs/figures.py` prints these numbers. Cells within 12 m of the change or below the depth limit are left out.

| | Moving Zone | CMPCC | Two-station CWTCC |
| --- | --- | --- | --- |
| Typical (median) Vs error | 1.4% | 1.4% | 1.8% |
| One cell in ten is off by more than | 13% | 17% | 15% |
| Cells where the 68% band holds the true Vs | 72% | 73% | 73% |

Before the change CMPCC gave 1.6%, 16% and 73%, and CWTCC 1.3%, 13% and 76%. The curve errors of CWTCC changed by 0.1% at most, so the difference in its Vs shows how strongly the inversion reacts to tiny changes of the curve.

### Demo line: Two-station CWTCC against the other methods

The same run, on the stretch from 12 to 84 m. The first version of this table was measured in a way that was not written down, so its numbers were replaced. They told the same story.

| Error (median, and exceeded by one value in ten) | Moving Zone | CMPCC | Two-station CWTCC |
| --- | --- | --- | --- |
| Phase velocity, over 12 m from the change | 0.4%, 1.4% | 0.4%, 1.6% | 0.3%, 1.1% |
| Phase velocity, 4 to 12 m from it | 2.2%, 6.9% | 3.9%, 10.4% | 0.8%, 1.6% |
| Phase velocity, under 4 m from it | 6.2%, 11.6% | 7.9%, 13.9% | 2.7%, 4.2% |
| Vs, over 12 m from the change | 1.3%, 13% | 1.2%, 16% | 1.5%, 15% |
| Vs, 4 to 12 m from it (4 profiles only) | 3.2%, 23% | 4.7%, 24% | 2.1%, 15% |

**Read this with care.** The demo line adds up the local wavenumber along a straight path, which is exactly what the tomography assumes. It has no reflections from the change, no higher modes and no near field. The paper reports the same gain with full elastic modelling, which we have not repeated.

### Demo line: One Ensemble

24 receivers of each record, starting about 5 m after the source, as a moving spread would give (`uv run docs/figures.py single`):

| Error (median, and exceeded by one value in ten) | One Ensemble | Moving Zone |
| --- | --- | --- |
| Phase velocity, over 12 m from the change | 0.7%, 4.8% | 0.4%, 1.4% |
| Phase velocity, 4 to 12 m from it | 2.6%, 8.3% | 2.2%, 6.9% |
| Phase velocity, under 4 m from it | 10.5%, 36% | 6.2%, 11.6% |
| Vs, away from the change | 1.9%, 12% | 1.4%, 13% |
| Band holds the true Vs | 75% of 194 cells | 72% of 223 cells |

Stacking shots mainly removes the large errors of the picks. The Vs errors are close, but the two rows cover different positions.

### CMPCC against the example of the paper

The three-layer step of Hayashi and Suzuki (2004, Figure 5) with 48 receivers at 1 m, moving with the source. Layer depths were read off the figure (about 2 and 10 m on one side, 2 and 5 m on the other). The waves come from our simple simulation, not from finite differences as in the paper. Errors of the picks between 8 and 20 Hz, where the two sides differ, 5 noise seeds:

| Error (median, and exceeded by one value in ten) | Within 12 m of the step | Farther away |
| --- | --- | --- |
| One spread of 48 receivers (conventional MASW) | 4.5%, 11% | 0.3%, 2.4% |
| Moving Zone, 47 m | 4.4%, 14% | 0.2%, 2.2% |
| CMPCC, spacings up to 47 m as in the paper | 6.0%, 13% | 0.4%, 3.6% |
| CMPCC, spacings up to 23 m | 3.0%, 12% | 0.2%, 1.2% |

So here CMPCC was sharper only with shorter spacings. This does not disprove the paper, because our simulation has no reflections, scattering or higher modes.

### Prototype: what happens beside a sharp change

Measured before the app, on a similar line with 25 shots.

| Curve error | Moving Zone | CMPCC |
| --- | --- | --- |
| Away from the change | 0.3% | 0.4% |
| 4 m from it, with 24 m zone or spacing | 7 to 8% | 10 to 11% |
| 4 m from it, with 12 m zone or spacing | 3 to 4% | 5 to 6% |

- CMPCC was **not** sharper than Moving Zone here, although Hayashi and Suzuki report better resolution than conventional analysis.
- The uncertainty stayed near 0.5% beside the change. **A small uncertainty does not prove that a profile is right.**
- Forward and reverse shots showed no difference at the change. The simulation treats both directions alike, so only field data can show whether that check helps.
- Halving the zone halved the error beside the change, but roughly doubled the noise error elsewhere.

### Field line: the true ground is not known

The public test line of PAC, with 25 hammer shots and 96 receivers at 1.5 m. In the prototype the two methods agreed within 2 to 5% between about 35 and 77 m, and less well towards the ends. In the app, with uncorrected automatic picks, they differ by 3 to 8% between 47 and 107 m, by 19% near 41 m, and by 38 to 49% near 113 to 119 m (median per position, after the change of CMPCC). With no borehole, this shows consistency and not accuracy.

Filters on the same line, tried while version 0.3.0 was built:

- **F-K filter:** the picks became less certain at more than half of the positions checked.
- **Band pass wider than the image band:** no change.

**Two-station CWTCC on the field line** (suggested settings, automatic picks):

- The curves are much smoother along frequency than those of the other two methods, and cover 4.5 to 136.5 m instead of 17 to 125 m.
- Between about 52 and 83 m it differs from Moving Zone by 1 to 6% (median per position).
- Near 112 m it differs from Moving Zone by 29% but from CMPCC by 8%, so there the Moving Zone picks look wrong. Near 118 m both differ, by 21% and 17%.
- Changing CMPCC on 24 December 2026 moved these curves by under 2.5%, except by 5 to 8% at the first two positions.
- Automatic picks still need a check at the first position (4.5 m) above 45 Hz, and everywhere below 10 Hz.
- Before the two changes against strays, some pairs followed another wave and the curves jumped, most of all at 20 to 50 m and 110 to 130 m.

**Calculation time** with 4 cores: images 27 s for the demo line and 47 s for the field line, against 3 to 7 s for the other methods.

**Not tested yet:** a line of our own, a site with a borehole, and the start files on Windows and macOS.

## 6. Lessons

| Found | What the app does about it |
| --- | --- |
| Models from a global search crowd around the best one. The 68% band held the true Vs in only about 5% of cells | Samples all fitting models evenly. Do not use bands from before this fix |
| The search accepted a false fast top layer that still fitted the curve | Limits how far Vs may fall with depth |
| Several threads in each worker process made the tomography many times slower | Allows one thread per process |
| Aliased energy captured the first automatic picks | Never picks waves shorter than two receiver spacings |
| One channel on the field line was bad in 14 of 25 shots | Finds suspect traces by comparing neighbours |
| evodcinv 2.2.2 fails with NumPy 2 | Fixes Python at 3.12 and NumPy below 2 |
| swprocess installs PyQt5, beside the app's PySide6 | Leaves swprocess out. The imaging is our own code |
| evodcinv's progress bar needs a console, which a desktop start may not have | Sends its output elsewhere |
| Removing the amplitude before CMPCC lets noisy pairs count as much as clear ones | Keeps the amplitude, as the paper does. *Remove amplitude first* is there to compare |
| The F-K filter made picks less certain at more than half of the positions checked on the field line | Leaves it off by default. Compare the pick uncertainty with and without it |
| Imaging and inversion block the window | Runs them in separate processes, started the same way on every system |

## 7. Limits and open questions

**Limits of this version**

- Fundamental-mode Rayleigh waves only. Where a higher mode dominates, the picks can be wrong (O'Neill and Matsuoka, 2005).
- Each position is inverted alone, so neighbouring profiles can jump.
- Offsets are measured along the line. Elevation only shifts the drawing.
- There is no near-field warning.

**Waiting for Ray**

- [ ] May sigpipe, PAC's processing library, be installed and compared with evodcinv as the inversion engine?
- [ ] Which operating system will run the app?
- [ ] Can we have one real line with its field geometry? A line near a borehole, or already processed in another program, would be the strongest test.
- [ ] Which seismograph and file format are used, and what is the usual layout?

## 8. Ideas for later

None of these is decided.

| Idea | Note |
| --- | --- |
| Link neighbouring profiles in the inversion | A version is parked on the branch `smooth-inversion`. It was made before 0.2.0, so it lacks the choice of method and the preprocessing, and must be brought up to date first. It follows Socco et al. (2009), who say it does not suit abrupt sideways change |
| Several zone lengths together | Hu et al. (2021). The prototype results support it |
| Narrower CMPCC window | Ikeda et al. (2013) weight pairs by their number, which peaks near the midpoint, and leave out long spacings. A limit in wavelengths is in the code (`max_waves`) but unused |
| CMPCC by direction of the shot | Andajani et al. (2019). `cmpcc_gathers` already returns the side of each shot |
| Full elastic test of the CMPCC paper | Repeat the numerical example of Hayashi and Suzuki (2004) with a finite-difference code, to test the claimed resolution |
| Higher modes | Xia et al. (2003), Maraschini et al. (2010) |
| Several layer counts per curve | Cox and Teague (2016), Vantassel and Cox (2021) |
| Drag the Vs profile and see the curve follow | Helps to see which part of the curve sets which depth |
| Shading by trust | One layer that joins pick spread, wavelength limits, shot count and inversion spread |
| Passive data, Love waves, refraction | Outside the first version |

## 9. Other software

Open or free programs only. Mostly read from their manuals and web pages, not run. "Not found" does not prove that a feature is missing.

| Software | What matters for us |
| --- | --- |
| [PAC](https://github.com/JoseCunhaTeixeira/PAC) | Closest open-source tool. Moves a receiver window along the line and stacks one image per shot, with Bayesian inversion. Can check our Moving Zone results. CMPCC is not in its README (checked 24 December 2026) |
| [MASW2020](https://iisee.kenken.go.jp/net/MASW_FREE_PROGRAM/MASW2020_Ubuntu_open4public/MASW2020_Instruction_Manual.pdf) | Free program by Toshiaki Yokoi of Japan's Building Research Institute, with CMPCC. The manual lists Hayashi and Suzuki (2004) and states no licence. Can check our CMPCC results. Reads up to 24 channels |
| [Geopsy with Dinver](https://geopsy.org/download.php) | Widely used inversion with the neighbourhood algorithm. A possible second engine |

## 10. Licences

This is a reading of the licences, not legal advice.

| Code | Licence | In the app |
| --- | --- | --- |
| disba, evodcinv | BSD 3-Clause | Yes |
| swprocess, Geopsy | GPL v3 | No |
| PAC | AGPL v3 | No. Only its test line was used |
| sigpipe | MIT, with one BSD part | No |

- Internal use sets few duties. Giving clients results or reports is normally fine.
- disba's README says it implements a subset of Computer Programs in Seismology. No licence was found for that code. Settle this before giving the app to anyone outside.
- The other libraries, PySide6 (LGPL) among them, also need a check before any release.

## 11. Test data

| Data | Use | Status |
| --- | --- | --- |
| Demo line (`core/synth.py`) | Known answer, and the automatic tests | In the app |
| [PAC test line](https://github.com/JoseCunhaTeixeira/PAC), `data/records/test_active_profile` | Real SEG-2 shots | Used, not copied here because of its licence |
| [InterPACIFIC](https://interpacific.geopsy.org/): Mirandola, Grenoble, Cadarache | Active and passive records. Garofalo et al. (2016) compare the results with boreholes. The best public next test | Not downloaded |
| [SWinvert synthetics](https://doi.org/10.17603/ds2-cpmr-v194) | 12 layered models with known answers, for the inversion alone | Not downloaded |
| [USGS, 10 California stations](https://doi.org/10.5066/P9B7YB9O) | SEG-2 import and varied sites | Not downloaded |

## 12. Working on the code

- Set up once, and again after each update, with `uv sync --locked --no-dev`. The [README](../README.md#set-up-once-with-uv) explains it.
- `run.bat` and `./run.sh` only start the app. They install nothing, and say so when the setup is missing.
- Run the tests with `uv run pytest`, and the demo figures with `uv run docs/figures.py`. The last one also prints the accuracy on the demo line.
- `maswapp/core` holds the calculations and never imports Qt. `maswapp/ui` holds the pages.
- **To add a method,** give it a name in `METHODS`, `TITLES`, `LENGTH` and `OWN` in `project.py`, and a branch in `make_images()` in `tasks.py`, `receivers_used()` in `geometry.py` and the dispersion page.
- **To add an inversion engine,** write a function like `evodcinv_engine` in `inversion.py` and add it to `ENGINES`. Call its `report` now and then to feed the live view.
- **When an engine's results change,** raise the number in `key()` in `inversion.py`. Saved profiles then show as out of date.
- **To add a filter,** put its settings in `Preprocess` in `project.py`, list them in `active()` so that images made without it show as out of date, and apply it in `run()` in `preprocess.py`.
- **When the project file changes,** raise `FORMAT` in `project.py` and keep the older formats readable. Format 6 is in use, and formats 1 to 5 still open.
- **After any change to imaging, picking or inversion,** compare the demo accuracy with [section 5](#5-test-results).
- **With every change,** write it in `CHANGELOG.md` under *Unreleased*. Correct this page when a decision, a test result or a limit changes.

## 13. References

On 24 December 2026 every DOI below was looked up in Crossref or DataCite, and its authors, title, journal, volume and pages were compared with this list. Shortened titles were completed.

**Read** says how far the content was checked. *Text*: the paper was opened, in full or in large part. *Summary*: an automatic summary of its text. *Abstract*: the abstract only. *Record*: only the bibliographic record, so the note rests on the title and general knowledge. Check the original before copying a formula or a number.

### Used in the app

| Reference | Used for | Read |
| --- | --- | --- |
| Park, Miller and Xia (1998). [Imaging dispersion curves of surface waves on multi-channel record](https://doi.org/10.1190/1.1820161). SEG Expanded Abstracts, 1377–1380 | Dispersion image | Text |
| Park, Miller and Xia (1999). [Multichannel analysis of surface waves](https://doi.org/10.1190/1.1444590). Geophysics, 64(3), 800–808 | MASW basics, offsets | Text |
| Hayashi and Suzuki (2004). [CMP cross-correlation analysis of multi-channel surface-wave data](https://doi.org/10.1071/EG04007). Exploration Geophysics, 35(1), 7–13. Supplied by Ray | CMPCC | Text, in full |
| Ikeda and Tsuji (2020). [Two-station continuous wavelet transform cross-coherence analysis for surface-wave tomography using active-source seismic data](https://doi.org/10.1190/geo2019-0054.1). Geophysics, 85(1), EN17–EN28. Read as the accepted manuscript, supplied by Ray | Two-station CWTCC | Text |
| Holschneider et al. (2005). [Characterization of dispersive surface waves using continuous wavelet transforms](https://doi.org/10.1111/j.1365-246X.2005.02787.x). Geophysical Journal International, 163(2), 463–478 | Wavelet propagator behind CWTCC, as Ikeda and Tsuji describe it | Abstract |
| Socco, Boiero, Foti and Wisén (2009). [Laterally constrained inversion of ground roll from seismic reflection records](https://doi.org/10.1190/1.3223636). Geophysics, 74(6), G35–G45 | Moving Zone, lateral constraint | Summary |
| Neducza (2007). [Stacking of surface waves](https://doi.org/10.1190/1.2431635). Geophysics, 72(2), V51–V58 | Stacking images | Abstract |
| Luo, Xia, Liu, Xu and Liu (2009). [Research on the middle-of-receiver-spread assumption of the MASW method](https://doi.org/10.1016/j.soildyn.2008.01.009). Soil Dynamics and Earthquake Engineering, 29(1), 71–79 | Position of the profile | Abstract |
| Foti et al. (2018). [Guidelines for the good practice of surface wave analysis](https://doi.org/10.1007/s10518-017-0206-7). Bulletin of Earthquake Engineering, 16(6), 2367–2420 | Layout, depth limit, wavelength limits | Text |
| Goodman and Weare (2010). [Ensemble samplers with affine invariance](https://doi.org/10.2140/camcos.2010.5.65). Communications in Applied Mathematics and Computational Science, 5(1), 65–80 | Even sampling of the models (stretch move) | Summary |
| ter Braak (2006). [A Markov Chain Monte Carlo version of the genetic algorithm Differential Evolution: easy Bayesian computing for real parameter spaces](https://doi.org/10.1007/s11222-006-8769-1). Statistics and Computing, 16(3), 239–249 | Even sampling of the models (differential move) | Record |
| Luu, Noble, Gesret, Belayouni and Roux (2018). [A parallel competitive Particle Swarm Optimization for non-linear first arrival traveltime tomography and uncertainty quantification](https://doi.org/10.1016/j.cageo.2018.01.016). Computers & Geosciences, 113, 81–93 | The search in evodcinv. Named in the code of its library stochopy | Record |
| Dunkin (1965). [Computation of modal solutions in layered, elastic media at high frequencies](https://doi.org/10.1785/BSSA0550020335). Bulletin of the Seismological Society of America, 55(2), 335–358 | Theoretical curves: the default method of disba, named in its code | Record |
| Herrmann (2013). [Computer Programs in Seismology: an evolving tool for instruction and research](https://doi.org/10.1785/0220110096). Seismological Research Letters, 84(6), 1081–1088 | The programs that disba is adapted from | Text |
| Weiszfeld (1937), in English as Weiszfeld and Plastria (2009). [On the point for which the sum of the distances to n given points is minimum](https://doi.org/10.1007/s10479-008-0352-z). Annals of Operations Research, 167(1), 7–41 | Quick minimum of the phase misfit in CWTCC | Record |

### Sideways resolution

| Reference | Useful for | Read |
| --- | --- | --- |
| Ikeda, Tsuji and Matsuoka (2013). [Window-controlled CMP crosscorrelation analysis for surface waves in laterally heterogeneous media](https://doi.org/10.1190/geo2013-0010.1). Geophysics, 78(6), EN95–EN105 | Sharper CMPCC | Abstract |
| Andajani, Ikeda and Tsuji (2019). [Surface wave analysis for heterogeneous geological formations in geothermal fields: effect of wave propagation direction](https://doi.org/10.1080/08123985.2019.1597497). Exploration Geophysics, 50(3), 255–268 | Choosing CMPCC pairs by direction | Abstract |
| Hu, Zhao, Socco and Ge (2021). [Retrieving 2-D laterally varying structures from multistation surface wave dispersion curves using multiscale window analysis](https://doi.org/10.1093/gji/ggab282). Geophysical Journal International, 227(2), 1418–1438 | Several zone lengths | Summary |
| Bergamo, Boiero and Socco (2012). [Retrieving 2D structures from surface-wave data by means of space-varying spatial windowing](https://doi.org/10.1190/GEO2012-0031.1). Geophysics, 77(4), EN39–EN51 | Smooth receiver windows | Abstract |
| Mi et al. (2017). [Horizontal resolution of multichannel analysis of surface waves](https://doi.org/10.1190/geo2016-0202.1). Geophysics, 82(3), EN51–EN66 | Choosing the zone length | Abstract |
| Luo et al. (2008). [Generation of a pseudo-2D shear-wave velocity section by inversion of a series of 1D dispersion curves](https://doi.org/10.1016/j.jappgeo.2008.01.003). Journal of Applied Geophysics, 64(3–4), 115–124 | Spread length and resolution | Abstract |
| Pasquet and Bodet (2017). [SWIP: an integrated workflow for surface-wave dispersion inversion and profiling](https://doi.org/10.1190/geo2016-0625.1). Geophysics, 82(6), WB47–WB61 | Window stacking with uncertainty | Abstract |

### Uncertainty and inversion

| Reference | Useful for | Read |
| --- | --- | --- |
| Gosselin et al. (2022). [A review of inverse methods in seismic site characterization](https://doi.org/10.1007/s10950-021-10047-8). Journal of Seismology, 26(4), 781–821 | Overview of the theory; start here | Text |
| Vantassel and Cox (2021). [SWinvert: a workflow for performing rigorous 1-D surface wave inversions](https://doi.org/10.1093/gji/ggaa426). Geophysical Journal International, 224(2), 1141–1156 | A full recipe: 3, 4, 5 and 7 layers, at least 3 runs each | Text |
| Vantassel and Cox (2022). [SWprocess: a workflow for developing robust estimates of surface wave dispersion uncertainty](https://doi.org/10.1007/s10950-021-10035-y). Journal of Seismology, 26(4), 731–756 | Curve uncertainty | Abstract |
| Vantassel and Cox (2021). [A procedure for developing uncertainty-consistent Vs profiles from inversion of surface wave dispersion data](https://doi.org/10.1016/j.soildyn.2021.106622). Soil Dynamics and Earthquake Engineering, 145, 106622 | Vs spread that matches the data | Record |
| Cox and Teague (2016). [Layering ratios: a systematic approach to the inversion of surface wave data in the absence of a priori information](https://doi.org/10.1093/gji/ggw282). Geophysical Journal International, 207(1), 422–438 | Choosing layers without a borehole | Abstract |
| Foti, Comina, Boiero and Socco (2009). [Non-uniqueness in surface-wave inversion and consequences on seismic site response analyses](https://doi.org/10.1016/j.soildyn.2008.11.004). Soil Dynamics and Earthquake Engineering, 29(6), 982–993 | What equally good profiles mean for design | Record |
| Xia, Miller and Park (1999). [Estimation of near-surface shear-wave velocity by inversion of Rayleigh waves](https://doi.org/10.1190/1.1444578). Geophysics, 64(3), 691–700 | Vs matters most, then thickness | Abstract |
| Garofalo et al. (2016). [InterPACIFIC project: Comparison of invasive and non-invasive methods for seismic site characterization. Part II: Inter-comparison between surface-wave and borehole methods](https://doi.org/10.1016/j.soildyn.2015.12.009). Soil Dynamics and Earthquake Engineering, 82, 241–254 | Surface waves against boreholes | Record |

### Near field and higher modes

| Reference | Useful for | Read |
| --- | --- | --- |
| Yoon and Rix (2009). [Near-field effects on array-based surface wave methods with active sources](https://doi.org/10.1061/%28ASCE%291090-0241%282009%29135:3%28399%29). Journal of Geotechnical and Geoenvironmental Engineering, 135(3), 399–406 | A near-field warning | Abstract |
| O'Neill and Matsuoka (2005). [Dominant higher surface-wave modes and possible inversion pitfalls](https://doi.org/10.2113/JEEG10.2.185). Journal of Environmental and Engineering Geophysics, 10(2), 185–201 | When the fundamental mode misleads | Abstract |
| Xia, Miller, Park and Tian (2003). [Inversion of high frequency surface waves with fundamental and higher modes](https://doi.org/10.1016/S0926-9851%2802%2900239-2). Journal of Applied Geophysics, 52(1), 45–57 | Inverting several modes | Record |
| Maraschini, Ernst, Foti and Socco (2010). [A new misfit function for multimodal inversion of surface waves](https://doi.org/10.1190/1.3436539). Geophysics, 75(4), G31–G43 | Several modes without labelling them | Abstract |

**Known gaps:** no published ASTM standard for MASW was found, only [draft WK89536](https://www.astm.org/workitem-wk89536). Japanese guidelines, Love waves and attenuation were not covered.

**Longer project documents,** which open only for Ray unless shared:

- [Annotated references](https://claude.ai/artifact/8egYZc2aJi1yES4NkKygFR): the full reading list, with passive methods, more codes and more datasets.

## 14. Terms

| Term | Meaning |
| --- | --- |
| MASW | Multichannel analysis of surface waves |
| Vs, Vp | Shear-wave and compressional-wave velocity |
| Vs30 | Travel-time average of Vs over the top 30 m |
| Dispersion curve | Phase velocity of the surface wave at each frequency |
| Ensemble | One shot gather, or a chosen section of it |
| Fundamental mode | The slowest surface wave that can exist at a frequency; faster ones are higher modes |
| CMPCC | Common-midpoint cross-correlation |
| CWTCC | Continuous wavelet transform cross-coherence, measured between two stations |
| Cross-coherence | Cross-correlation with the amplitude removed, so that only the phase differences remain |
| Tomography | Finding the velocity of each cell of ground from travel times along many paths |
| Group velocity | Speed of the energy of a wave; the phase velocity is the speed of its crests |
| Offset | Distance from the source to a receiver |
| Spacing | Distance between the two receivers of a pair, or between neighbouring receivers |
| Near field | The area close to the source where the surface wave is not yet fully formed |
| Aliasing | False energy from waves too short for the receiver spacing |
| Misfit | Difference between measured and calculated curve, in units of the error; 1 means the fit matches the error |
| F-K filter | Filter by frequency and wavenumber, which together give the velocity of a wave |
| AGC | Automatic gain control: divides each trace by its average strength in a moving window |
| Roll-along | Moving the receivers along the line between shots |
