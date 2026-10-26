# geolocation_assessment
Determine geolocation accuracy of an orthoimage against a known reference using the Ames Stereo Pipeline matching functionalities
## Install instruction
For installing the package, we use the pixi software. It can be installed using the command: `curl -fsSL https://pixi.sh/install.sh | sh`


**Ames Stereo Pipeline Setup**
* The software requires Ames Stereo Pipeline to be installed. The easiest way to do that is to get the Ames Stereo Pipeline pre-compiled executable, and add the path to it's bin directory in the bashrc file, so that the corresponding exectuables can be called from this program.

  
**Steps for installing and using the package**
* git clone https://github.com/ShashankBice/geolocation_assessment.git
* cd geolocation_assessment
* pixi install
  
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
