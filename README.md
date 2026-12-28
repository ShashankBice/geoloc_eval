# geoloc_eval
Measure the horizontal geolocation accuracy of an orthoimage against a reference image, using the matching tools of the Ames Stereo Pipeline (ASP). 

The same measurement serves two purposes:
- **Image-to-image geolocation:** offsets of a source image relative to a reference, such as a basemap, another sensor, or another date.
- **Band-to-band registration:** offsets between two bands of the same multispectral image, by passing one band as the reference and another as the source (Figure 1).


## Overview

The software matches features between a reference image and a source image in one of three modes, chosen with `--mode`:

| Mode | Method | ASP tool |
|---|---|---|
| `sparse_ip` (default) | Interest-point matching with feature descriptors (OBALoG or SIFT) | `image_align` |
| `sparse_disp` | Area-based correlation at a sparse set of points, but full image resolution | `sparse_disp` |
| `dense_disp` | Area-based dense correlation (MGM) over the whole image, at full resolution | `parallel_stereo` |
 
![Radial offsets between two Planet SuperDove bands from the three matching modes](docs/figure1_method_comparison.png)
Figure 1: Geolocation offset (radial) between two Planet SuperDove bands (blue to green) using the three matching options over the Railroad Valley Playa. Left) Sparse interest point matching, middle) full scale image correlation but at a sparse set of points, right) full scale dense image correlation. Note that `sparse_disp` is a great compromise between speed and accuracy, and is the algorithm of choice for our software. None of the matches were filtered for this demonstration, to keep the results comparable. By default, `sparse_disp` removes most of the spurious matches over the low-texture Playa by their match quality (`--min-quality`, see Figure 3).

## Outputs
- **Match points (all modes):** a GeoPackage with the location of each match point on the reference image grid and its measured offset in the source image, as `dx` (east–west) and `dy` (north–south). Offsets are in meters, or in pixels for Level-1B images.
- **Offset grid (`dense_disp` only):** a three-band GeoTIFF. Bands 1 and 2 are the east–west and north–south offset grids.
- **Figures (with `--visualize`):** two standard figures written next to the match points:
  - an error report (`REF__SRC_MODE_error_report.png`): circular error plot, `dx`/`dy` histograms and statistics (Figure 2)
  - a map view (`REF__SRC_MODE_mapview.png`): the reference and source images, with matches colored by radial offset and, for `sparse_disp`, by the match metric chosen with `--metric` (Figure 3)

![Error report for the sparse_disp matches](docs/figure2_error_report.png)
Figure 2: Error report for the `sparse_disp` matches in Figure 1, after the default filter, `--min-quality 0.5` (5,468 of 6,607 matches).

![Map view of the sparse_disp matches](docs/figure3_mapview.png)
Figure 3: Map view of the same filtered matches. Top: reference (blue) and source (green) bands. Bottom: matches colored by radial offset (left) and by the match metric, here `cramer_rao` (right).

The GeoPackage can be opened in any GIS software (e.g., geopandas in Python, ArcGIS, QGIS) for further analysis.

## Match quality and match metric
In `sparse_disp` mode, each match in the GeoPackage has two values:

- **Match quality (`quality` column):** the height of the correlation peak (at most 1, larger is better). It is used to **filter** the matches: only those with `quality` of at least `--min-quality` (default 0.5) are kept. All matches, before filtering, are in `asp/run-all-matches-METRIC.gpkg` in the output directory, so rerunning with another `--min-quality` is quick.
- **Match metric (`metric` column):** the value chosen with `--metric`. It is not used for filtering; use it to **weight** the remaining matches in downstream analysis, for example by 1/`metric`² for `cramer_rao` or `parabola_curvature`. These two are relative weights, not calibrated errors in pixels.

Match quality measures how well the images correlate, so it does not remove everything unwanted; clouds, for example, can correlate well and need a separate mask.

Four metrics are currently available:

| Metric | Definition | Better when |
|---|---|---|
| `parabola_curvature` | sigma = 1/sqrt(peak sharpness) | smaller |
| `cramer_rao` (default) | sigma = sqrt((1 − C)/peak sharpness) | smaller |
| `peak_ratio` | competing peak / main peak (uniqueness test) | smaller |
| `snr` | correlation signal-to-noise ratio | larger |

We are testing the strengths and weaknesses of these metrics and exploring additional matching methods and metrics. We will add user guidance when these tests are complete, and extend the most useful metrics from `sparse_disp` to `dense_disp`.


## Install instructions
For installing the package, we use the pixi software. It can be installed using the command: 
```bash
curl -fsSL https://pixi.sh/install.sh | sh
```


Then clone and setup the package: 

```bash
git clone https://github.com/ShashankBice/geoloc_eval.git
cd geoloc_eval
pixi run setup    # installs the Python env + Ames Stereo Pipeline, then checks `stereo --version`
```

### Ames Stereo Pipeline

The package requires ASP, currently **ASP 3.9.0-alpha (daily build of 2026-12-23)**. You don't need to install it yourself: the first `pixi shell` or `pixi run` downloads it into `.asp/` in the repository (about 0.4–0.7 GB to download, about 2 GB unpacked) and adds it to `PATH`. Later runs reuse it. Prebuilt ASP is available for Linux (x86_64) and macOS (Apple silicon).

- Inside `pixi shell` or `pixi run`, this ASP is always the one used, even if another ASP is on your `PATH` (for example, set in `~/.bashrc`).
- `GEOLOC_ASP_DIR=/path/to/StereoPipeline-x.y.z` uses a different ASP install instead. Results may then differ from those of the supported version.
- `ASP_FORCE=1 pixi run install-asp` downloads and unpacks ASP again, e.g., if `.asp/` is damaged.
- `GEOLOC_ASP_AUTO_INSTALL=0` turns off the automatic download.

## Usage
Each time you open a new shell, go to the `geoloc_eval` directory and run:

```bash
pixi shell
```

The package is then ready to use, and you can change to the directory where your data is.

### Examples

Geolocation of an ortho against a reference image:
```bash
geoloc-eval reference.tif source.tif --mode sparse_disp --output results --visualize
```

Band-to-band registration within one multispectral image (here band 2 vs band 4); extract each band to its own file first:
```bash
gdal_translate -b 2 scene.tif band2.tif
gdal_translate -b 4 scene.tif band4.tif
geoloc-eval band2.tif band4.tif --mode sparse_disp --output b2_b4 --visualize
```

### Runtime options 
```console
geoloc-eval --help
Usage: geoloc-eval REFERENCE SOURCE [ARGS]

Assess horizontal geolocation accuracy between a source and reference image.

╭─ Commands ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╮
│ --help (-h)  Display this message and exit.                                                                                              │
│ --version    Display application version.                                                                                                │
╰──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ Parameters ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╮
│ *  REFERENCE --reference                Path to the reference raster image. [required]                                                   │
│ *  SOURCE --source                      Path to the source raster image. [required]                                                      │
│    OUTPUT --output                      Path to the output directory for results. [default: /tmp/geoloc_eval]                            │
│    MODE --mode                          Matching mode:                                                                                   │
│                                                                                                                                          │
│                                          • 'sparse_ip': sparse interest-point matching via image_align.                                  │
│                                          • 'sparse_disp': sparse disparity matching via sparse_disp.                                     │
│                                          • 'dense_disp': dense MGM correlation via parallel_stereo. [choices: sparse_ip, sparse_disp,    │
│                                         dense_disp] [default: sparse_ip]                                                                 │
│    IP-DETECT-METHOD --ip-detect-method  Interest point detection method (sparse_ip mode only): 0 = OBALoG, 1 = SIFT. [choices: 0, 1]     │
│                                         [default: 1]                                                                                     │
│    METRIC --metric                      Per-match metric (sparse_disp mode only), written to the 'metric' column and shown in the map    │
│                                         view. Use it to weight the matches downstream:                                                   │
│                                                                                                                                          │
│                                          • 'parabola_curvature': sigma = 1/sqrt(peak sharpness) (small = good).                          │
│                                          • 'cramer_rao': sigma = sqrt((1-C)/peak sharpness) (small = good).                              │
│                                          • 'peak_ratio': competing peak / main peak, a uniqueness test (small = good).                   │
│                                          • 'snr': correlation signal-to-noise ratio (large = good). [choices: parabola_curvature,        │
│                                         cramer_rao, peak_ratio, snr] [default: cramer_rao]                                               │
│    MIN-QUALITY --min-quality            Keep only matches whose 'quality' (correlation peak, at most 1, large = good) is at least this   │
│                                         value (sparse_disp mode only). 0 keeps every match. All matches stay in                          │
│                                         asp/run-all-matches-METRIC.gpkg, so changing this does not rerun ASP. [default: 0.5]             │
│    SEARCH-RANGE --search-range          Initial x/y search range in pixels (sparse_disp mode only). The default of 30 matches the        │
│                                         dense_disp correlation search window (--corr-search -30 -30 30 30). [default: 30]                │
│    VISUALIZE --visualize                Also write two figures next to the match points: an error report                                 │
│                                         (REF__SRC_MODE_error_report.png: circular error plot, dx/dy histograms, statistics) and a map    │
│                                         view (REF__SRC_MODE_mapview.png: reference and source images, matches coloured by radial offset  │
│                                         and by --metric for sparse_disp, or the L-R disparity difference for dense_disp). [default:      │
│                                         False]                                                                                           │
│    RADIAL-CLIM --radial-clim            Colour stretch (min max; metres, or pixels for Level-1B) for the radial offset in the map view.  │
│                                         Defaults to the 2-98 percentile of this run; pass the same values across a batch so map views    │
│                                         compare directly.                                                                                │
│    OVERWRITE --overwrite                Overwrite existing output files. [default: False]                                                │
│    VERBOSE --verbose                    Print detailed progress information. [default: True]                                             │
╰──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
```

## Development notes

`geoloc_eval` is developed together with the [Ames Stereo Pipeline (ASP)](https://github.com/NeoGeographyToolkit/StereoPipeline), in collaboration with the NASA Ames team (Dr. Oleg Alexandrov et al.). We add new matching functions and algorithm updates directly to ASP. When an update is relevant to this package, we pin that ASP version here, update the package to use it, and make a new `geoloc_eval` release. Each release is therefore tied to the ASP version it was tested with.

This project is under active development. It is not meant to replace existing geolocation assessment software, but to complement those. Comparing results from different approaches lets us verify them, and shows in which scenario one approach works better than another. For this reason, our main plots closely follow those of [KARIOS](https://github.com/telespazio-tim/karios), so that results from the two packages can be compared directly.

## Credits and acknowledgements

The image processing functions are modernized versions (using rioxarray, rasterio and geopandas instead of GDAL/OGR directly) of functions in [pygeotools](https://github.com/dshean/pygeotools), developed by [Dr. David Shean](https://github.com/dshean).

Funding for this work is provided by the NASA Sustainable Land Imaging – Commercial (SLI-C) project.