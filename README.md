# geolocation_assessment
Determine geolocation accuracy of an orthoimage against a known reference using the Ames Stereo Pipeline matching functionalities
## Install instruction
For installing the package, we use the pixi software. It can be installed using the command: `curl -fsSL https://pixi.sh/install.sh | sh`


**Steps for installing and using the package**
```bash
git clone https://github.com/ShashankBice/geolocation_assessment.git
cd geolocation_assessment
pixi run setup    # installs the Python env + Ames Stereo Pipeline, then checks `stereo --version`
```

**Ames Stereo Pipeline (ASP) setup**
The software requires Ames Stereo Pipeline, currently **ASP 3.8.0 (daily build of 2026-12-18)**. You don't need to install it yourself: the first `pixi shell` or `pixi run` downloads it (about 0.4-0.7 GB, about 2 GB unpacked) into `.asp/` in the repo and adds it to `PATH`. Later runs reuse it. Prebuilt ASP is available for Linux (x86_64) and macOS (Apple silicon).
* Inside `pixi shell` / `pixi run`, this ASP is always the one used, even if you have another ASP on your `PATH` (for example, set in `~/.bashrc`).
* `GEOLOC_ASP_DIR=/path/to/StereoPipeline-x.y.z` uses a different ASP install instead; results may then differ from the supported version.
* `ASP_FORCE=1 pixi run install-asp` downloads and unpacks it again, e.g. if `.asp/` got damaged.
* `GEOLOC_ASP_AUTO_INSTALL=0` turns off the automatic download.

**Steps for using the package**
* Go to the local geolocation_assessment directory each time a new shell is loaded and run `pixi shell`
* The package is ready to be used, and feel free to change directory to go to where the data exists.

## Runtime options 
```console
geolocation-assessment --help
Usage: geolocation-assessment REFERENCE SOURCE [ARGS]

Assess horizontal geolocation accuracy between a source and reference image.

╭─ Commands ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╮
│ --help (-h)  Display this message and exit.                                                                                                                                                                                                              │
│ --version    Display application version.                                                                                                                                                                                                                │
╰──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ Parameters ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╮
│ *  REFERENCE --reference                Path to the reference raster image. [required]                                                                                                                                                                   │
│ *  SOURCE --source                      Path to the source raster image. [required]                                                                                                                                                                      │
│    OUTPUT --output                      Path to the output directory for results. [default: /tmp/geolocation_assessment]                                                                                                                                 │
│    MODE --mode                          Matching mode:                                                                                                                                                                                                   │
│                                                                                                                                                                                                                                                          │
│                                          • 'sparse_ip': sparse interest-point matching via image_align.                                                                                                                                                  │
│                                          • 'sparse_disp': sparse disparity matching via sparse_disp.                                                                                                                                                     │
│                                          • 'dense_disp': dense MGM correlation via parallel_stereo. [choices: sparse_ip, sparse_disp, dense_disp] [default: sparse_ip]                                                                                   │
│    IP-DETECT-METHOD --ip-detect-method  Interest point detection method (sparse_ip mode only): 0 = OBALoG, 1 = SIFT. [choices: 0, 1] [default: 1]                                                                                                        │
│    METRIC --metric                      Per-match quality metric (sparse_disp mode only):                                                                                                                                                                │
│                                                                                                                                                                                                                                                          │
│                                          • 'parabola_curvature': sigma = 1/sqrt(peak sharpness) (small = good).                                                                                                                                          │
│                                          • 'cramer_rao': sigma = sqrt((1-C)/peak sharpness) (small = good).                                                                                                                                              │
│                                          • 'peak_ratio': competing peak / main peak, a uniqueness test (small = good).                                                                                                                                   │
│                                          • 'snr': correlation signal-to-noise ratio (large = good). [choices: parabola_curvature, cramer_rao, peak_ratio, snr] [default: cramer_rao]                                                                     │
│    SEARCH-RANGE --search-range          Initial x/y search range in pixels (sparse_disp mode only). The default of 30 matches the dense_disp correlation search window (--corr-search -30 -30 30 30). [default: 30]                                      │
│    VISUALIZE --visualize                Also write two figures next to the match points: an error report (REF__SRC_MODE_error_report.png: circular error plot, dx/dy histograms, statistics) and a map view (REF__SRC_MODE_mapview.png: reference and    │
│                                         source images, matches coloured by radial offset and by match quality). [default: False]                                                                                                                         │
│    RADIAL-CLIM --radial-clim            Colour stretch (min max; metres, or pixels for Level-1B) for the radial offset in the map view. Defaults to the 2-98 percentile of this run; pass the same values across a batch so map views compare directly.  │
│    OVERWRITE --overwrite                Overwrite existing output files. [default: False]                                                                                                                                                                │
│    VERBOSE --verbose                    Print detailed progress information. [default: True]                                                                                                                                                             │
╰──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
