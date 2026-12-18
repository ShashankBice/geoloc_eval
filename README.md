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
The software requires Ames Stereo Pipeline. You don't need to install it yourself: the first `pixi shell` or `pixi run` downloads the latest stable prebuilt ASP release from [GitHub](https://github.com/NeoGeographyToolkit/StereoPipeline/releases), or the newest daily build if the stable release does not run on your system (e.g. ASP 3.7.0 needs GLIBC 2.29, newer than RHEL 8) (about 0.7 GB, about 2 GB unpacked) into `.asp/` in the repo and adds its `bin` directory to `PATH`. Later runs reuse it.
* If ASP is already on your `PATH` (for example, set in `~/.bashrc`), that copy is used and nothing is downloaded. Run `pixi run install-asp` to get a copy local to the repo instead.
* `GEOLOC_ASP_DIR=/path/to/StereoPipeline-x.y.z` uses a specific ASP install.
* `ASP_RELEASE=daily pixi run install-asp` gets the newest daily build; `ASP_RELEASE=3.6.0` gets a specific release; add `ASP_FORCE=1` to reinstall.
* `GEOLOC_ASP_AUTO_INSTALL=0` turns off the automatic download.
* Prebuilt ASP is available for Linux (x86_64, aarch64) and macOS (arm64, x86_64).
  
**Steps for using the package**
* Go to the local geolocation_assessment directory each time a new shell is loaded and run `pixi shell`
* The package is ready to be used, and feel free to change directory to go to where the data exists.

## Runtime options 
```console
geolocation-assessment --help 
Usage: geolocation-assessment REFERENCE SOURCE [ARGS]

Assess horizontal geolocation accuracy between a source and reference image.

╭─ Commands ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╮
│ --help (-h)  Display this message and exit.                                                                                              │
│ --version    Display application version.                                                                                                │
╰──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ Parameters ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╮
│ *  REFERENCE --reference                Path to the reference raster image. [required]                                                   │
│ *  SOURCE --source                      Path to the source raster image. [required]                                                      │
│    OUTPUT --output                      Path to the output directory for results. [default: /tmp/geolocation_assessment]                 │
│    MODE --mode                          Matching mode:                                                                                   │
│                                                                                                                                          │
│                                          • 'sparse_ip': sparse interest-point matching via image_align.                                  │
│                                          • 'sparse_disp': sparse disparity matching via sparse_disp.                                     │
│                                          • 'dense_disp': dense MGM correlation via parallel_stereo. [choices: sparse_ip, sparse_disp,    │
│                                         dense_disp] [default: sparse_ip]                                                                 │
│    IP-DETECT-METHOD --ip-detect-method  Interest point detection method (sparse_ip mode only): 0 = OBALoG, 1 = SIFT. [choices: 0, 1]     │
│                                         [default: 1]                                                                                     │
│    METRIC --metric                      Per-match quality metric (sparse_disp mode only):                                                │
│                                                                                                                                          │
│                                          • 'parabola_curvature': sigma = 1/sqrt(peak sharpness) (small = good).                          │
│                                          • 'cramer_rao': sigma = sqrt((1-C)/peak sharpness) (small = good).                              │
│                                          • 'peak_ratio': competing peak / main peak (small = good).                                      │
│                                          • 'snr': correlation signal-to-noise ratio (large = good).                                      │
│                                         [choices: parabola_curvature, cramer_rao, peak_ratio, snr]                                       │
│                                         [default: cramer_rao]                                                                            │
│    OVERWRITE --overwrite                Overwrite existing output files. [default: False]                                                │
│    VERBOSE --verbose                    Print detailed progress information. [default: True]                                             │
╰──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
