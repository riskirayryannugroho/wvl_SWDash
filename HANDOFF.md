# SWDash handoff

For the person, or the Claude session, that takes over this project. It says what has been prepared, how sure we are of it, what is open, and which references stand behind it.

State on 24 December 2026: version 0.3.1 plus the unreleased changes in the [change log](CHANGELOG.md).

## In short

SWDash is a desktop app that turns active-shot surface-wave records (MASW) into a 2D section of shear-wave velocity (Vs). It works from import to export on a calculated line and on one public field line. **It has not been checked against a borehole, a line of our own or another program.** Treat its results as a preview until that is done.

## What has been prepared

| Item | Where | What it is |
| --- | --- | --- |
| The app | `maswapp/`, started with `run.bat` or `run.sh` | Four pages: geometry, preprocessing, dispersion, Vs section |
| User guide | [README.md](README.md) | Setup, steps, example results, how each method works |
| Knowledge base | [docs/knowledge_base.md](docs/knowledge_base.md) | Decisions, methods, settings, test results, lessons, licences, how to extend the code |
| Change log | [CHANGELOG.md](CHANGELOG.md) | Every change to the app. Standing rule from Ray: write each change there as part of the same work |
| Tests | `tests/` | Calculation tests and tests that drive the real window |
| Figure script | `docs/figures.py` | Draws the README figures and prints the accuracy on the demo line |
| Reference list | [Annotated references](https://claude.ai/artifact/8egYZc2aJi1yES4NkKygFR) | Wider reading, with passive methods, codes and datasets. Opens only for Ray unless shared |
| First plan | [Platform baseline](https://claude.ai/artifact/7sP8CWkTBRenvGND6SKZKe) | Review of ZondST2D and prototype results. Partly out of date: its comparison of two methods was removed from the app |

The prototype in the project files (`masw-prototype/`) came before the app and is no longer needed to run it.

## The three methods

| Method | Based on | How close to the source |
| --- | --- | --- |
| Common Zone | Our own design from published steps: Park et al. (1998), Neducza (2007), Socco et al. (2009), Luo et al. (2009) | **The name is Geogiga's, and Geogiga calls its technique proprietary and does not publish it.** We cannot say how close ours is |
| CMPCC | Hayashi and Suzuki (2004), read in full | Same procedure. Seven differences are listed with reasons in the [knowledge base](docs/knowledge_base.md#cmpcc) |
| Two-station CWTCC | Ikeda and Tsuji (2020), read as the accepted manuscript | Same procedure. The differences are listed in the [knowledge base](docs/knowledge_base.md#two-station-cwtcc) |

All three use the same inversion: a global search with evodcinv, then even sampling of every model that fits, which gives the uncertainty band.

### CMPCC was revised on 24 December 2026

The app used to remove the amplitude of every trace before correlating. The paper keeps it, so the app now does too. *Remove amplitude first* on the dispersion page brings the old way back.

- **Demo line:** slightly smaller curve errors, mostly when there is much noise.
- **Field line:** the uncertainty of the picks fell at 16 of 19 positions (median from 15% to 7%) and rose at 3. The true ground is unknown, so this is not proof of better curves.
- **Not reproduced:** the paper reports better sideways resolution than conventional MASW. In our simplified simulation of its example, CMPCC was sharper only when the pair spacing was limited to 23 m.

### Added on 28 December 2026

- **Dispersion page:** a blue trace on the shot gather shows where the 1D profile will be.
- **Vs section page:** 1D Vs before and after inversion, the inversion drawn step by step, and a section that can be interpolated or smoothed. Since 29 December the smoothing is adjustable in each direction, and the section is at true scale (1:1) unless changed.

These change what is shown, not the results.

## How sure we are

| Statement | Basis |
| --- | --- |
| On the demo line the typical Vs error is 1.4% to 1.8%, and one cell in ten is off by more than 13% to 17% | Measured, with known ground. The line has no reflections, higher modes or near field, so real data are harder |
| CWTCC is the sharpest of the three beside a sudden change | Measured on the demo line only, which suits its assumptions |
| Results on the field line | Consistency between methods only. No borehole |
| Runs on Linux | Tested. Windows and macOS are **not tested** |

## What is open

**Needs Ray**

1. A line of our own with its field geometry, best one already processed in Geogiga or ZondST2D, or near a borehole.
2. The operating system the app will run on, the seismograph, its file format and the usual layout.
3. Whether sigpipe may be installed, to compare it with evodcinv.

**Assumed, never confirmed by Ray:** Rayleigh waves, and roughly the top 100 m.

**Suggested next steps**

1. Process one known line and compare it with the other program or the borehole.
2. Try the start files on Windows.
3. Test the inversion alone on the SWinvert benchmark, then the whole chain on InterPACIFIC.
4. Add a near-field warning.

**Before giving the app to anyone outside the company:** check the licences. The project was decided as internal use only. disba implements part of Computer Programs in Seismology, and we found no licence for that code.

## References

**How they were checked.** On 24 December 2026 every DOI below was looked up in Crossref or DataCite, and authors, title, journal, volume and pages were compared. All exist and match. The last column says how far the *content* was read:

- **Text:** the paper was opened, in full or in large part.
- **Summary:** an automatic summary of the paper's text.
- **Abstract:** the abstract only.
- **Record:** only the bibliographic record. What we say about its content is general knowledge, so open the paper before relying on it.

### Behind the calculations in the app

| Reference | Used for | Content read |
| --- | --- | --- |
| Hayashi, K., and Suzuki, H. (2004). CMP cross-correlation analysis of multi-channel surface-wave data. *Exploration Geophysics*, 35(1), 7–13. [10.1071/EG04007](https://doi.org/10.1071/EG04007) | CMPCC | Text, in full. Supplied by Ray |
| Ikeda, T., and Tsuji, T. (2020). Two-station continuous wavelet transform cross-coherence analysis for surface-wave tomography using active-source seismic data. *Geophysics*, 85(1), EN17–EN28. [10.1190/geo2019-0054.1](https://doi.org/10.1190/geo2019-0054.1) | Two-station CWTCC | Text (accepted manuscript). Supplied by Ray |
| Holschneider, M., Diallo, M. S., Kulesh, M., Ohrnberger, M., Lück, E., and Scherbaum, F. (2005). Characterization of dispersive surface waves using continuous wavelet transforms. *Geophysical Journal International*, 163(2), 463–478. [10.1111/j.1365-246X.2005.02787.x](https://doi.org/10.1111/j.1365-246X.2005.02787.x) | Wavelet step of CWTCC, through Ikeda and Tsuji | Abstract |
| Weiszfeld, E., and Plastria, F. (2009). On the point for which the sum of the distances to n given points is minimum. *Annals of Operations Research*, 167(1), 7–41. [10.1007/s10479-008-0352-z](https://doi.org/10.1007/s10479-008-0352-z). English version of Weiszfeld (1937) | Quick minimum in CWTCC | Record |
| Park, C. B., Miller, R. D., and Xia, J. (1998). Imaging dispersion curves of surface waves on multi-channel record. *SEG Technical Program Expanded Abstracts*, 1377–1380. [10.1190/1.1820161](https://doi.org/10.1190/1.1820161) | Dispersion image | Text |
| Park, C. B., Miller, R. D., and Xia, J. (1999). Multichannel analysis of surface waves. *Geophysics*, 64(3), 800–808. [10.1190/1.1444590](https://doi.org/10.1190/1.1444590) | MASW basics, near-field rule | Text |
| Neducza, B. (2007). Stacking of surface waves. *Geophysics*, 72(2), V51–V58. [10.1190/1.2431635](https://doi.org/10.1190/1.2431635) | Common Zone: stacking shots on the same receivers | Abstract |
| Socco, L. V., Boiero, D., Foti, S., and Wisén, R. (2009). Laterally constrained inversion of ground roll from seismic reflection records. *Geophysics*, 74(6), G35–G45. [10.1190/1.3223636](https://doi.org/10.1190/1.3223636) | Common Zone: moving receiver window | Summary |
| Luo, Y., Xia, J., Liu, J., Xu, Y., and Liu, Q. (2009). Research on the middle-of-receiver-spread assumption of the MASW method. *Soil Dynamics and Earthquake Engineering*, 29(1), 71–79. [10.1016/j.soildyn.2008.01.009](https://doi.org/10.1016/j.soildyn.2008.01.009) | Common Zone: profile at the centre of the receivers | Abstract |
| Foti, S., Hollender, F., Garofalo, F., et al. (2018). Guidelines for the good practice of surface wave analysis: a product of the InterPACIFIC project. *Bulletin of Earthquake Engineering*, 16(6), 2367–2420. [10.1007/s10518-017-0206-7](https://doi.org/10.1007/s10518-017-0206-7) | Field layout, depth limit, wavelength limits | Text |
| Luu, K., Noble, M., Gesret, A., Belayouni, N., and Roux, P.-F. (2018). A parallel competitive Particle Swarm Optimization for non-linear first arrival traveltime tomography and uncertainty quantification. *Computers & Geosciences*, 113, 81–93. [10.1016/j.cageo.2018.01.016](https://doi.org/10.1016/j.cageo.2018.01.016) | Search method inside evodcinv, named in the code of its library stochopy | Record |
| Dunkin, J. W. (1965). Computation of modal solutions in layered, elastic media at high frequencies. *Bulletin of the Seismological Society of America*, 55(2), 335–358. [10.1785/BSSA0550020335](https://doi.org/10.1785/BSSA0550020335) | Theoretical curves: default method of disba, named in its code | Record |
| Herrmann, R. B. (2013). Computer Programs in Seismology: an evolving tool for instruction and research. *Seismological Research Letters*, 84(6), 1081–1088. [10.1785/0220110096](https://doi.org/10.1785/0220110096) | The programs disba is adapted from | Text |
| Goodman, J., and Weare, J. (2010). Ensemble samplers with affine invariance. *Communications in Applied Mathematics and Computational Science*, 5(1), 65–80. [10.2140/camcos.2010.5.65](https://doi.org/10.2140/camcos.2010.5.65) | Uncertainty of Vs: even sampling | Summary |
| ter Braak, C. J. F. (2006). A Markov Chain Monte Carlo version of the genetic algorithm Differential Evolution: easy Bayesian computing for real parameter spaces. *Statistics and Computing*, 16(3), 239–249. [10.1007/s11222-006-8769-1](https://doi.org/10.1007/s11222-006-8769-1) | Uncertainty of Vs: every third step of the sampling | Record |

### Behind advice, limits and ideas, not in the calculations

| Reference | Used for | Content read |
| --- | --- | --- |
| Ikeda, T., Tsuji, T., and Matsuoka, T. (2013). Window-controlled CMP crosscorrelation analysis for surface waves in laterally heterogeneous media. *Geophysics*, 78(6), EN95–EN105. [10.1190/geo2013-0010.1](https://doi.org/10.1190/geo2013-0010.1) | Sharper CMPCC. Supports our limit on pair spacing | Abstract |
| Andajani, R. D., Ikeda, T., and Tsuji, T. (2019). Surface wave analysis for heterogeneous geological formations in geothermal fields: effect of wave propagation direction. *Exploration Geophysics*, 50(3), 255–268. [10.1080/08123985.2019.1597497](https://doi.org/10.1080/08123985.2019.1597497) | CMPCC by direction | Abstract |
| Hu, S., Zhao, Y., Socco, L. V., and Ge, S. (2021). Retrieving 2-D laterally varying structures from multistation surface wave dispersion curves using multiscale window analysis. *Geophysical Journal International*, 227(2), 1418–1438. [10.1093/gji/ggab282](https://doi.org/10.1093/gji/ggab282) | Several zone lengths | Summary |
| Bergamo, P., Boiero, D., and Socco, L. V. (2012). Retrieving 2D structures from surface-wave data by means of space-varying spatial windowing. *Geophysics*, 77(4), EN39–EN51. [10.1190/GEO2012-0031.1](https://doi.org/10.1190/GEO2012-0031.1) | Smooth receiver windows | Abstract |
| Mi, B., Xia, J., Shen, C., Wang, L., Hu, Y., and Cheng, F. (2017). Horizontal resolution of multichannel analysis of surface waves. *Geophysics*, 82(3), EN51–EN66. [10.1190/geo2016-0202.1](https://doi.org/10.1190/geo2016-0202.1) | Zone length | Abstract |
| Luo, Y., Xia, J., Liu, J., Xu, Y., and Liu, Q. (2008). Generation of a pseudo-2D shear-wave velocity section by inversion of a series of 1D dispersion curves. *Journal of Applied Geophysics*, 64(3–4), 115–124. [10.1016/j.jappgeo.2008.01.003](https://doi.org/10.1016/j.jappgeo.2008.01.003) | Spread length and resolution | Abstract |
| Pasquet, S., and Bodet, L. (2017). SWIP: an integrated workflow for surface-wave dispersion inversion and profiling. *Geophysics*, 82(6), WB47–WB61. [10.1190/geo2016-0625.1](https://doi.org/10.1190/geo2016-0625.1) | Window stacking with uncertainty | Abstract |
| Gosselin, J. M., Dosso, S. E., Askan, A., Wathelet, M., Savvaidis, A., and Cassidy, J. F. (2022). A review of inverse methods in seismic site characterization. *Journal of Seismology*, 26(4), 781–821. [10.1007/s10950-021-10047-8](https://doi.org/10.1007/s10950-021-10047-8) | Overview of inversion | Text |
| Vantassel, J. P., and Cox, B. R. (2021). SWinvert: a workflow for performing rigorous 1-D surface wave inversions. *Geophysical Journal International*, 224(2), 1141–1156. [10.1093/gji/ggaa426](https://doi.org/10.1093/gji/ggaa426) | Several layer counts | Text |
| Vantassel, J. P., and Cox, B. R. (2022). SWprocess: a workflow for developing robust estimates of surface wave dispersion uncertainty. *Journal of Seismology*, 26(4), 731–756. [10.1007/s10950-021-10035-y](https://doi.org/10.1007/s10950-021-10035-y) | Uncertainty of curves | Abstract |
| Vantassel, J. P., and Cox, B. R. (2021). A procedure for developing uncertainty-consistent Vs profiles from inversion of surface wave dispersion data. *Soil Dynamics and Earthquake Engineering*, 145, 106622. [10.1016/j.soildyn.2021.106622](https://doi.org/10.1016/j.soildyn.2021.106622) | Spread of Vs | Record |
| Cox, B. R., and Teague, D. P. (2016). Layering ratios: a systematic approach to the inversion of surface wave data in the absence of a priori information. *Geophysical Journal International*, 207(1), 422–438. [10.1093/gji/ggw282](https://doi.org/10.1093/gji/ggw282) | Choice of layers | Abstract |
| Foti, S., Comina, C., Boiero, D., and Socco, L. V. (2009). Non-uniqueness in surface-wave inversion and consequences on seismic site response analyses. *Soil Dynamics and Earthquake Engineering*, 29(6), 982–993. [10.1016/j.soildyn.2008.11.004](https://doi.org/10.1016/j.soildyn.2008.11.004) | Equally good profiles | Record |
| Xia, J., Miller, R. D., and Park, C. B. (1999). Estimation of near-surface shear-wave velocity by inversion of Rayleigh waves. *Geophysics*, 64(3), 691–700. [10.1190/1.1444578](https://doi.org/10.1190/1.1444578) | What the curve is sensitive to | Abstract |
| Garofalo, F., Foti, S., Hollender, F., et al. (2016). InterPACIFIC project: Comparison of invasive and non-invasive methods for seismic site characterization. Part II: Inter-comparison between surface-wave and borehole methods. *Soil Dynamics and Earthquake Engineering*, 82, 241–254. [10.1016/j.soildyn.2015.12.009](https://doi.org/10.1016/j.soildyn.2015.12.009) | Accuracy against boreholes | Record |
| Yoon, S., and Rix, G. J. (2009). Near-field effects on array-based surface wave methods with active sources. *Journal of Geotechnical and Geoenvironmental Engineering*, 135(3), 399–406. [10.1061/(ASCE)1090-0241(2009)135:3(399)](https://doi.org/10.1061/%28ASCE%291090-0241%282009%29135:3%28399%29) | Near-field warning | Abstract |
| O'Neill, A., and Matsuoka, T. (2005). Dominant higher surface-wave modes and possible inversion pitfalls. *Journal of Environmental and Engineering Geophysics*, 10(2), 185–201. [10.2113/JEEG10.2.185](https://doi.org/10.2113/JEEG10.2.185) | Limit: higher modes | Abstract |
| Xia, J., Miller, R. D., Park, C. B., and Tian, G. (2003). Inversion of high frequency surface waves with fundamental and higher modes. *Journal of Applied Geophysics*, 52(1), 45–57. [10.1016/S0926-9851(02)00239-2](https://doi.org/10.1016/S0926-9851%2802%2900239-2) | Higher modes | Record |
| Maraschini, M., Ernst, F., Foti, S., and Socco, L. V. (2010). A new misfit function for multimodal inversion of surface waves. *Geophysics*, 75(4), G31–G43. [10.1190/1.3436539](https://doi.org/10.1190/1.3436539) | Higher modes | Abstract |

### Software, manuals and data

| Source | Used for | What was checked |
| --- | --- | --- |
| ZondST2D manual, Zond Software, January 2023. Supplied by Ray | Preprocessing tools and geometry checks | The MASW and data-processing chapters were read in earlier work, the rest searched |
| [disba](https://github.com/keurfonluu/disba) 0.7.0 and [evodcinv](https://github.com/keurfonluu/evodcinv) 2.2.2, by Keurfon Luu | Theoretical curves and inversion in the app | Code and licence files (BSD 3-Clause) |
| [ObsPy](https://pypi.org/project/obspy/), [PyWavelets](https://pypi.org/project/PyWavelets/), [PySide6](https://pypi.org/project/PySide6/), [pyqtgraph](https://pypi.org/project/pyqtgraph/), NumPy, SciPy, Matplotlib | Reading files, filters, windows and plots | Installed packages. Versions are in `uv.lock` |
| [PAC](https://github.com/JoseCunhaTeixeira/PAC) | Its test line is our field line. No code of it is in the app | README and licence (AGPL v3) |
| [Geogiga Surface Plus](https://geogiga.com/products/surfaceplus/) and its [version 10.0 notes](https://mail.geogiga.com/files/releases/SeismicPro10.0_newfeatures.pdf) | The name Common Zone | Both pages, by automatic summary. Neither explains the calculation |
| [MASW2020 manual](https://iisee.kenken.go.jp/net/MASW_FREE_PROGRAM/MASW2020_Ubuntu_open4public/MASW2020_Instruction_Manual.pdf), Toshiaki Yokoi, 2020 | Possible check of our CMPCC, up to 24 channels | Automatic summary. Not run |
| [SeisImager/SW](https://www.geometrics.com/wp-content/uploads/2020/06/SeisImager-SW-Spec-Sheet_0723.pdf), [SurfSeis 6](https://www.kgs.ku.edu/software/surfseis/SS6_flyer_5.pdf), [Geopsy](https://geopsy.org/download.php) | Comparison only | Automatic summary. Not run |
| [InterPACIFIC](https://interpacific.geopsy.org/), [SWinvert benchmark](https://doi.org/10.17603/ds2-cpmr-v194), [USGS, 10 California stations](https://doi.org/10.5066/P9B7YB9O) | Possible test data | They exist. Not downloaded |

### What we could not confirm

- **Common Zone:** no publication describes Geogiga's calculation.
- **Vs before inversion:** drawn at a third of the wavelength, with the phase velocity as it is. Ikeda and Tsuji (2020) name a one-third wavelength transform for their starting model, but not whether the velocity is scaled. Taking it as it is, is our choice.
- **Density in the inversion:** evodcinv calls it the Nafe-Drake relation and names no paper, so none is given here.
- **Section figure in Hayashi and Suzuki (2004):** the text and the caption of Figure 9 name the two sections the other way round.
- **A published ASTM standard for MASW:** none was found, only [draft WK89536](https://www.astm.org/workitem-wk89536).
- **Our own choices** have no reference: the 12% limit in picking, the redrawing of shots for the uncertainty, the default spacings and bin width, the F-K filter design, and the limit on how far Vs may fall with depth. They rest on the tests in the knowledge base.
- **The annotated reference list** holds more papers than this page. Its DOIs were looked up too and all exist, but its arXiv entries and code links were not checked again.
