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
The software requires Ames Stereo Pipeline. You don't need to install it yourself: the first `pixi shell` or `pixi run` installs the ASP build pinned in [`asp-pin.txt`](asp-pin.txt) (about 0.4-0.7 GB download, about 2 GB unpacked) into `.asp/` in the repo, checks its sha256 checksum, and adds its `bin` directory to `PATH`. Later runs reuse it.
* The pinned build is currently the ASP **3.8.0 daily build of 2026-12-18**. ASP removes old daily builds, so unmodified copies of its Linux (x86_64) and macOS (arm64) tarballs are kept in this repo's [`asp-3.8.0-2026-12-18`](https://github.com/ShashankBice/geoloc_eval/releases/tag/asp-3.8.0-2026-12-18) release.
* Every checkout runs the build its own `asp-pin.txt` names. If `.asp/` holds a different build, or another ASP is on your `PATH` (for example, set in `~/.bashrc`), activation switches to the pinned build and takes the other ASP off `PATH` for the session.
* `GEOLOC_ASP_DIR=/path/to/StereoPipeline-x.y.z` uses a specific ASP install instead (results then no longer match the pin).
* `ASP_FORCE=1 pixi run install-asp` downloads and unpacks the pinned build again.
* `GEOLOC_ASP_AUTO_INSTALL=0` turns off the automatic download.

**Updating the pinned ASP build**
Do this only when a newer ASP changes something relevant to the workflow.
1. Download the tarballs for the new build from the [ASP releases](https://github.com/NeoGeographyToolkit/StereoPipeline/releases) (`x86_64-Linux` and `arm64-OSX`) and check them against the sha256 digests GitHub lists for them.
2. Upload them unmodified to a new release of this repo, e.g. `gh release create asp-<version>-<date> --prerelease --notes "..." StereoPipeline-*.tar.bz2`.
3. Put the new sha256 and URL for each platform in `asp-pin.txt`, update the version line above, and commit.

Without `asp-pin.txt`, `scripts/install_asp.sh` follows the ASP GitHub releases instead: `ASP_RELEASE=latest` (default, the daily build), `stable` (newest numbered release) or a tag such as `3.6.0`.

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
