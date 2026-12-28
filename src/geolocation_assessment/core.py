#! /usr/bin/env python
"""
geolocation_assessment — Assess horizontal geolocation accuracy between
a source and reference image using ASP's image_align, sparse_disp, and parallel_stereo.

Supports three matching modes:
  - sparse_ip:   sparse interest-point matching (image_align)
  - sparse_disp: sparse disparity correlation (sparse_disp)
  - dense_disp:  dense MGM correlation (parallel_stereo + image_align)
"""

import glob
import os
import sys
import subprocess
from shutil import which
from pathlib import Path
from typing import Literal, Annotated, Optional

import cyclopts
import rasterio
import rioxarray  # noqa: F401
from pyproj import CRS

from .warptool import memwarp_multi_fn
from .iotool import write_raster, fn_check


# ═══════════════════════════════════════════════════════════════
# Utilities
# ═══════════════════════════════════════════════════════════════

def _find_executable(name: str) -> str:
    """Locate an executable on PATH or exit with informative message."""
    path = which(name)
    if path is None:
        sys.exit(
            f"Unable to find executable '{name}'.\n"
            "Install ASP and ensure it is in your PATH:\n"
            "https://stereopipeline.readthedocs.io"
        )
    return path


def _run_cmd(cmd: list, msg: str = "") -> None:
    """Run a subprocess command, printing the call and raising on failure."""
    print(f"\n{'─'*60}")
    if msg:
        print(f"  {msg}")
    print(f"  {' '.join(str(c) for c in cmd)}")
    print(f"{'─'*60}\n")
    code = subprocess.call([str(c) for c in cmd], shell=False)
    if code != 0:
        sys.exit(f"Command failed (exit code {code}): {msg}")


def _check_level1b(src_fn: str, ref_fn: str, verbose: bool) -> bool:
    """
    Return True when neither image has a CRS (Level-1B / non-orthorectified scenes).

    Without a CRS nothing can be warped, so the inputs are used as they are: the user
    is expected to have ensured both images have the same dimensions and cover the
    same area. Results are then in pixel units.
    """
    with rasterio.open(src_fn) as s, rasterio.open(ref_fn) as r:
        src_crs, ref_crs = s.crs, r.crs
        src_shape, ref_shape = (s.height, s.width), (r.height, r.width)

    if src_crs is not None and ref_crs is not None:
        return False
    if (src_crs is None) != (ref_crs is None):
        sys.exit(
            "Only one of the two images has a CRS. Use two orthorectified (projected) "
            "images, or two Level-1B images without a CRS."
        )
    if src_shape != ref_shape:
        sys.exit(
            f"Images have no CRS and different dimensions (reference {ref_shape}, "
            f"source {src_shape}). For Level-1B scenes the images must have the same "
            "dimensions and cover the same area."
        )
    if verbose:
        print("\n══════════════════════════════════════════════════")
        print("  No CRS found: treating inputs as Level-1B scenes")
        print("  The images are not warped. This expects that you have")
        print("  ensured they have the same dimensions and cover the same area.")
        print("  Offsets are in pixels: dx = source - reference column,")
        print("  dy = source - reference row (positive down).")
        print("══════════════════════════════════════════════════")
    return True


def _needs_warp(src_fn: str, ref_fn: str) -> bool:
    """Check whether two rasters need warping (different CRS, res, or extent)."""
    src_da = rioxarray.open_rasterio(src_fn)
    ref_da = rioxarray.open_rasterio(ref_fn)

    precision = 1e-3
    if CRS(src_da.rio.crs).is_geographic:
        precision = 1e-8

    # CRS check
    if not CRS(src_da.rio.crs).equals(CRS(ref_da.rio.crs)):
        return True

    # Resolution check
    src_rx, src_ry = src_da.rio.resolution()
    ref_rx, ref_ry = ref_da.rio.resolution()
    if abs(abs(src_rx) - abs(ref_rx)) > precision or abs(abs(src_ry) - abs(ref_ry)) > precision:
        return True

    # Extent check
    src_bounds = src_da.rio.bounds()
    ref_bounds = ref_da.rio.bounds()
    for a, b in zip(src_bounds, ref_bounds):
        if abs(a - b) > precision:
            return True

    return False


def _get_prefix(fn: str) -> str:
    """Get filename stem (without extension) for naming."""
    return Path(fn).stem


# ═══════════════════════════════════════════════════════════════
# Main function
# ═══════════════════════════════════════════════════════════════

def geolocation_assessment(
    reference: str,
    source: str,
    output: str = "/tmp/geolocation_assessment",
    mode: Literal["sparse_ip", "sparse_disp", "dense_disp"] = "sparse_ip",
    ip_detect_method: Literal[0, 1] = 1,
    metric: Literal["parabola_curvature", "cramer_rao", "peak_ratio", "snr"] = "cramer_rao",
    min_quality: float = 0.5,
    search_range: int = 30,
    visualize: Annotated[bool, cyclopts.Parameter(negative="")] = False,
    radial_clim: Annotated[Optional[tuple[float, float]], cyclopts.Parameter(negative="")] = None,
    overwrite: Annotated[bool, cyclopts.Parameter(negative="")] = False,
    verbose: Annotated[bool, cyclopts.Parameter(negative="")] = True,
) -> None:
    """
    Assess horizontal geolocation accuracy between a source and reference image.

    Co-registers both images to a common grid (intersection extent at source
    resolution), then performs sparse interest-point matching, sparse disparity
    correlation, or dense pixel-level correlation using ASP tools to measure
    sub-pixel displacement vectors.

    Level-1B (non-orthorectified) scenes without a CRS are matched as they are,
    with no warping: the user must ensure both images have the same dimensions
    and cover the same area. Offsets are then in pixels (dy positive down).

    Parameters
    ----------
    reference
        Path to the reference raster image.
    source
        Path to the source raster image.
    output
        Path to the output directory for results.
    mode
        Matching mode:
        - 'sparse_ip': sparse interest-point matching via image_align.
        - 'sparse_disp': sparse disparity matching via sparse_disp.
        - 'dense_disp': dense MGM correlation via parallel_stereo.
    ip_detect_method
        Interest point detection method (sparse_ip mode only): 0 = OBALoG, 1 = SIFT.
    metric
        Per-match metric (sparse_disp mode only), written to the 'metric' column and
        shown in the map view. Use it to weight the matches downstream:
        - 'parabola_curvature': sigma = 1/sqrt(peak sharpness) (small = good).
        - 'cramer_rao': sigma = sqrt((1-C)/peak sharpness) (small = good).
        - 'peak_ratio': competing peak / main peak, a uniqueness test (small = good).
        - 'snr': correlation signal-to-noise ratio (large = good).
    min_quality
        Keep only matches whose 'quality' (correlation peak, at most 1, large = good) is
        at least this value (sparse_disp mode only). 0 keeps every match. All matches
        stay in asp/run-all-matches-METRIC.gpkg, so changing this does not rerun ASP.
    search_range
        Initial x/y search range in pixels (sparse_disp mode only). The default of
        30 matches the dense_disp correlation search window (--corr-search -30 -30 30 30).
    visualize
        Also write two figures next to the match points: an error report
        (REF__SRC_MODE_error_report.png: circular error plot, dx/dy histograms,
        statistics) and a map view (REF__SRC_MODE_mapview.png: reference and
        source images, matches coloured by radial offset and by --metric for sparse_disp, or the
        L-R disparity difference for dense_disp).
    radial_clim
        Colour stretch (min max; metres, or pixels for Level-1B) for the radial offset in the map view.
        Defaults to the 2-98 percentile of this run; pass the same values across
        a batch so map views compare directly.
    overwrite
        Overwrite existing output files.
    verbose
        Print detailed progress information.
    """

    # ─── Validate inputs ───────────────────────────────────────
    if not fn_check(reference):
        sys.exit(f"Reference file not found: {reference}")
    if not fn_check(source):
        sys.exit(f"Source file not found: {source}")
    if not 0 <= min_quality <= 1:
        sys.exit(f"--min-quality must be between 0 and 1, got {min_quality}")
    
    # ─── Create output directory ───────────────────────────────
    outdir = Path(output)
    outdir.mkdir(parents=True, exist_ok=True)

    # ─── Derive output naming ─────────────────────────────────
    src_prefix = _get_prefix(source)
    ref_prefix = _get_prefix(reference)
    match_prefix = f"{ref_prefix}__{src_prefix}"

    # ─── Warp or symlink ──────────────────────────────────────
    level1b = _check_level1b(source, reference, verbose)

    src_warp_fn = outdir / f"{src_prefix}_warp.tif"
    ref_warp_fn = outdir / f"{ref_prefix}_warp.tif"

    if (not src_warp_fn.exists() or not ref_warp_fn.exists()) or overwrite:
        if not level1b and _needs_warp(source, reference):
            if verbose:
                print("\n══════════════════════════════════════════════════")
                print("  Co-registering source and reference to common grid")
                print("  Resolution: source | Extent: intersection")
                print("══════════════════════════════════════════════════")

            warped = memwarp_multi_fn(
                [source, reference],
                res="first",
                extent="intersection",
                t_srs="first",
                r="bilinear",
                verbose=verbose,
            )

            write_raster(warped[0], str(src_warp_fn), verbose=verbose)
            write_raster(warped[1], str(ref_warp_fn), verbose=verbose)
        else:
            # No warping needed — create symlinks
            if verbose:
                print("\n  Source and reference already on same grid — creating symlinks")

            # Remove existing symlinks/files if overwriting
            if src_warp_fn.exists() or src_warp_fn.is_symlink():
                src_warp_fn.unlink()
            if ref_warp_fn.exists() or ref_warp_fn.is_symlink():
                ref_warp_fn.unlink()

            src_warp_fn.symlink_to(Path(source).resolve())
            ref_warp_fn.symlink_to(Path(reference).resolve())

            if verbose:
                print(f"  {src_warp_fn} → {Path(source).resolve()}")
                print(f"  {ref_warp_fn} → {Path(reference).resolve()}")
    else:
        if verbose:
            print(f"\nWarped files already exist, skipping (use --overwrite to redo):")
            print(f"  {src_warp_fn}")
            print(f"  {ref_warp_fn}")

    # ─── Set up ASP output prefix ─────────────────────────────
    asp_outdir = outdir / "asp"
    asp_outdir.mkdir(parents=True, exist_ok=True)
    outprefix = str(asp_outdir / "run")

    # ─── Output gpkg name ─────────────────────────────────────
    output_gpkg = str(outdir / f"{match_prefix}_{mode}_match_points.gpkg")

    # ─── Execute matching ──────────────────────────────────────
    if mode == "sparse_ip":
        _run_sparse_ip(
            left=str(ref_warp_fn),
            right=str(src_warp_fn),
            outprefix=outprefix,
            output_gpkg=output_gpkg,
            ip_detect_method=ip_detect_method,
            pixel_only=level1b,
            overwrite=overwrite,
            verbose=verbose,
        )

    elif mode == "sparse_disp":
        filtered = _run_sparse_disp(
            left=str(ref_warp_fn),
            right=str(src_warp_fn),
            outprefix=outprefix,
            output_gpkg=output_gpkg,
            metric=metric,
            min_quality=min_quality,
            search_range=search_range,
            overwrite=overwrite,
            verbose=verbose,
        )

    elif mode == "dense_disp":
        _run_dense_disp(
            left=str(ref_warp_fn),
            right=str(src_warp_fn),
            outprefix=outprefix,
            output_gpkg=output_gpkg,
            pixel_only=level1b,
            overwrite=overwrite,
            verbose=verbose,
        )

    if visualize:
        _visualize(
            ref_fn=str(ref_warp_fn),
            src_fn=str(src_warp_fn),
            output_gpkg=output_gpkg,
            fig_prefix=str(outdir / f"{match_prefix}_{mode}"),
            names=(ref_prefix, src_prefix),
            mode=mode,
            metric=metric if mode == "sparse_disp" and filtered else None,
            pixel_units=level1b,
            lr_disp_diff_fn=f"{outprefix}-L-R-disp-diff.tif",
            radial_clim=radial_clim,
            overwrite=overwrite,
            verbose=verbose,
        )

    if verbose:
        print("\n══════════════════════════════════════════════════")
        print("  Geolocation assessment complete")
        print(f"  Results in: {outdir}")
        if os.path.exists(output_gpkg):
            print(f"  Match points: {output_gpkg}")
        print("══════════════════════════════════════════════════\n")



# ═══════════════════════════════════════════════════════════════
# Visualization
# ═══════════════════════════════════════════════════════════════

def _visualize(
    ref_fn: str,
    src_fn: str,
    output_gpkg: str,
    fig_prefix: str,
    names: tuple[str, str],
    mode: str,
    lr_disp_diff_fn: str,
    radial_clim: Optional[tuple[float, float]],
    overwrite: bool,
    verbose: bool,
    pixel_units: bool = False,
    metric: Optional[str] = None,
) -> None:
    """Write the error report and map view figures for a set of match points."""

    if not os.path.exists(output_gpkg):
        print(f"\n  No match points to plot: {output_gpkg}")
        return

    report_fn = f"{fig_prefix}_error_report.png"
    mapview_fn = f"{fig_prefix}_mapview.png"
    # Figures older than the match points show another --min-quality or --metric: redraw them.
    current = all(os.path.exists(f) and os.path.getmtime(f) >= os.path.getmtime(output_gpkg)
                  for f in (report_fn, mapview_fn))
    if current and not overwrite:
        if verbose:
            print(f"\nFigures already exist: {report_fn}, {mapview_fn}")
            print("  Use --overwrite to regenerate.")
        return

    import geopandas as gpd
    from . import plotting

    gdf = gpd.read_file(output_gpkg)
    if len(gdf) < 10:
        print(f"\n  Too few match points to plot ({len(gdf)}): {output_gpkg}")
        return

    # Shared part of the two names (e.g. the scene id) on the first line, the
    # differing parts (e.g. band names) on the second.
    ref_name, src_name = names
    common = os.path.commonprefix([ref_name, src_name])
    if len(common) >= 8:
        ref_name, src_name = ref_name[len(common):], src_name[len(common):]
        title = f"{common.rstrip('_-.')}\n{src_name} relative to {ref_name}  |  {mode}"
    else:
        title = f"{src_name} relative to {ref_name}  |  {mode}"

    if verbose:
        print("\n══════════════════════════════════════════════════")
        print("  Plotting error report and map view")
        print("══════════════════════════════════════════════════")

    plotting.error_report(gdf, report_fn, title=title, pixel_units=pixel_units)
    unit = "px" if pixel_units else "m"
    clim_label = f"{radial_clim[0]:g}–{radial_clim[1]:g} {unit} (fixed)" if radial_clim else ""
    plotting.map_view(
        ref_fn, src_fn, gdf, mapview_fn, title=title,
        quality=plotting.match_quality(gdf, lr_disp_diff_fn, metric),
        radial_clim=radial_clim, clim_label=clim_label,
        ref_name=f"Reference: {ref_name}", src_name=f"Source: {src_name}",
        pixel_units=pixel_units,
    )
    if verbose:
        print(f"  Error report: {report_fn}")
        print(f"  Map view:     {mapview_fn}")


# ═══════════════════════════════════════════════════════════════
# Pixel-unit match points (Level-1B scenes without a CRS)
# ═══════════════════════════════════════════════════════════════
# image_align cannot write its GeoPackage without a georeference, so for Level-1B
# the dx/dy measurements are taken from what ASP already wrote (the clean match
# file, or the disparity map) and stored in the same layout, in pixel units.

def _write_pixel_gpkg(output_gpkg, ref_col, ref_row, src_col, src_row, **extra) -> None:
    """Write match points in pixel units (x = column, y = row, no CRS)."""
    import geopandas as gpd

    dx, dy = src_col - ref_col, src_row - ref_row
    gdf = gpd.GeoDataFrame(
        {
            "ref_x": ref_col, "ref_y": ref_row, "src_x": src_col, "src_y": src_row,
            "dx": dx, "dy": dy,
            "ref_col": ref_col, "ref_row": ref_row, "src_col": src_col, "src_row": src_row,
            **extra,
        },
        geometry=gpd.points_from_xy(src_col, src_row),
    )
    gdf.to_file(output_gpkg, layer="match_points", driver="GPKG")


def _read_match_file(match_fn: str):
    """Read an ASP binary .match file; return left and right (col, row) arrays."""
    import numpy as np

    def read_ip(f):
        x, y = np.frombuffer(f.read(8), dtype=np.float32)
        f.read(8 + 12 + 1 + 8)  # xi, yi; orientation, scale, interest; polarity; octave, scale_lvl
        ndesc, = np.frombuffer(f.read(8), dtype=np.uint64)
        f.read(int(ndesc) * 4)
        return x, y

    with open(match_fn, "rb") as f:
        n1, n2 = np.frombuffer(f.read(16), dtype=np.uint64)
        left = np.array([read_ip(f) for _ in range(int(n1))], dtype=float).reshape(-1, 2)
        right = np.array([read_ip(f) for _ in range(int(n2))], dtype=float).reshape(-1, 2)
    return left, right


def _disparity_to_pixel_gpkg(disparity_fn, lr_diff_fn, output_gpkg, num_samples=30000, seed=0) -> None:
    """Sample valid pixels of a parallel_stereo F.tif (dx, dy, valid) into pixel-unit matches."""
    import numpy as np

    with rasterio.open(disparity_fn) as src:
        valid = src.read(3) > 0
        rows, cols = np.nonzero(valid)
        if len(rows) > num_samples:
            pick = np.random.default_rng(seed).choice(len(rows), num_samples, replace=False)
            rows, cols = rows[pick], cols[pick]
        ddx = src.read(1)[rows, cols].astype(float)
        ddy = src.read(2)[rows, cols].astype(float)
    extra = {}
    if os.path.exists(lr_diff_fn):
        with rasterio.open(lr_diff_fn) as src:
            lr = src.read(1)[rows, cols].astype(float)
            if src.nodata is not None:
                lr[lr == src.nodata] = np.nan
        extra["sigma"] = lr
    ref_col, ref_row = cols.astype(float), rows.astype(float)
    _write_pixel_gpkg(output_gpkg, ref_col, ref_row, ref_col + ddx, ref_row + ddy, **extra)


# ═══════════════════════════════════════════════════════════════
# Sparse IP matching
# ═══════════════════════════════════════════════════════════════

def _run_sparse_ip(
    left: str,
    right: str,
    outprefix: str,
    output_gpkg: str,
    ip_detect_method: int,
    pixel_only: bool,
    overwrite: bool,
    verbose: bool,
) -> None:
    """Run sparse interest-point matching via image_align."""

    if os.path.exists(output_gpkg) and not overwrite:
        if verbose:
            print(f"\nSparse IP matches already exist: {output_gpkg}")
            print("  Use --overwrite to regenerate.")
        return

    if verbose:
        print("\n══════════════════════════════════════════════════")
        print("  Running sparse IP matching (image_align)")
        print("══════════════════════════════════════════════════")

    image_align_bin = _find_executable("image_align")

    cmd = [
        image_align_bin,
        left,
        right,
        "--output-prefix", outprefix,
        "--ip-detect-method", str(ip_detect_method),
        "--ip-per-tile", "200",
        "--ip-per-image", "0",
        "--matches-per-tile", "100",
        "--individually-normalize",
    ]
    if pixel_only:
        # image_align needs an output; without a georeference it cannot be the GeoPackage,
        # so write the source aligned onto the reference instead.
        cmd += ["-o", f"{outprefix}-aligned.tif"]
    else:
        cmd += ["--match-points-geopackage", output_gpkg]

    _run_cmd(cmd, msg="Sparse IP matching: image_align")

    if pixel_only:
        left_name, right_name = Path(left).stem, Path(right).stem
        match_fn = f"{outprefix}-{left_name}__{right_name}-clean.match"
        if not os.path.exists(match_fn):
            sys.exit(f"Expected match file not found: {match_fn}")
        ref_px, src_px = _read_match_file(match_fn)
        _write_pixel_gpkg(output_gpkg, ref_px[:, 0], ref_px[:, 1], src_px[:, 0], src_px[:, 1])

    if verbose:
        if os.path.exists(output_gpkg):
            print(f"\n  Sparse IP matches written to: {output_gpkg}")
        else:
            print(f"\n  Warning: expected output not found: {output_gpkg}")

# ═══════════════════════════════════════════════════════════════
# Sparse disparity matching
# ═══════════════════════════════════════════════════════════════

def _run_sparse_disp(
    left: str,
    right: str,
    outprefix: str,
    output_gpkg: str,
    metric: str,
    min_quality: float,
    search_range: int,
    overwrite: bool,
    verbose: bool,
) -> bool:
    """
    Run sparse disparity matching via sparse_disp, then drop low-quality matches.

    Returns False if an output from before --min-quality was kept as it is.
    """

    # ASP writes every match here; output_gpkg gets those with quality >= min_quality.
    # Renamed from partial_gpkg once ASP succeeds, so a killed run is not reused.
    all_gpkg = f"{outprefix}-all-matches-{metric}.gpkg"
    partial_gpkg = f"{outprefix}-partial-{metric}.gpkg"

    if os.path.exists(all_gpkg) and not overwrite:
        if verbose:
            print(f"\nSparse disparity matches already exist: {all_gpkg}")
            print("  Use --overwrite to regenerate.")
        _filter_matches(all_gpkg, output_gpkg, min_quality, verbose)
        return True
    if os.path.exists(output_gpkg) and not overwrite and not glob.glob(f"{glob.escape(outprefix)}-all-matches-*.gpkg"):
        print(f"\n  Warning: keeping {output_gpkg}, written before --min-quality existed:")
        print("  it is not filtered, and may hold another --metric. Use --overwrite to replace it.")
        return False

    if verbose:
        print("\n══════════════════════════════════════════════════")
        print("  Running sparse disparity matching (sparse_disp)")
        print("══════════════════════════════════════════════════")

    sparse_disp_bin = _find_executable("sparse_disp")

    cmd = [
        sparse_disp_bin,
        left,
        right,
        outprefix,
        "--coarse", "100",
        "--fine", "100",
        "--subpixel-mode", "22",
        "--left-right-tol", "1",
        "--metric", metric,
        "--save-match-file",
        "--match-points-geopackage", partial_gpkg,
        "-x", str(search_range),
        "-y", str(search_range),
    ]

    _run_cmd(cmd, msg="Sparse disparity matching: sparse_disp")

    if os.path.exists(partial_gpkg):
        os.replace(partial_gpkg, all_gpkg)
        _filter_matches(all_gpkg, output_gpkg, min_quality, verbose)
    else:
        if verbose:
            print(f"\n  Warning: expected output not found: {partial_gpkg}")
    return True


def _filter_matches(all_gpkg: str, output_gpkg: str, min_quality: float, verbose: bool) -> None:
    """Write the matches with quality >= min_quality to output_gpkg, unless it already holds them."""
    import geopandas as gpd

    matches = gpd.read_file(all_gpkg)
    kept = matches[matches["quality"] >= min_quality] if min_quality > 0 else matches
    if verbose:
        print(f"\n  Quality >= {min_quality:g}: kept {len(kept)} of {len(matches)} matches")
    if len(kept) == 0:
        print(f"  Warning: no match has quality >= {min_quality:g}; try a lower --min-quality")

    if os.path.exists(output_gpkg):
        old = gpd.read_file(output_gpkg)
        columns = ["id", "dx", "dy", "metric", "quality"]
        if len(old) == len(kept) and (old[columns].values == kept[columns].values).all():
            return
        os.remove(output_gpkg)
    kept.to_file(output_gpkg, layer="matches", driver="GPKG")
    if verbose:
        print(f"  Sparse disparity matches written to: {output_gpkg}")


# ═══════════════════════════════════════════════════════════════
# Dense disparity matching
# ═══════════════════════════════════════════════════════════════

def _run_dense_disp(
    left: str,
    right: str,
    outprefix: str,
    output_gpkg: str,
    pixel_only: bool,
    overwrite: bool,
    verbose: bool,
) -> None:
    """Run dense correlation via parallel_stereo, then extract matches via image_align."""


    disparity_fn = f"{outprefix}-F.tif"
    disp_agreement_fn = f"{outprefix}-L-R-disp-diff.tif"
    dm_outprefix = f"{outprefix}_dm"

    # ── Step 1: Dense correlation with parallel_stereo ─────────
    if (not os.path.exists(disparity_fn)) or overwrite:
        if verbose:
            print("\n══════════════════════════════════════════════════")
            print("  Running dense correlation (parallel_stereo)")
            print("══════════════════════════════════════════════════")

        parallel_stereo_bin = _find_executable("parallel_stereo")

        cmd = [
            parallel_stereo_bin,
            "--correlator-mode",
            left,
            right,
            outprefix,
            "--stereo-algorithm", "asp_mgm",
            #"--stereo-algorithm", "asp_bm",
            "--cost-mode", "4",
            "--corr-seed-mode", "0",
            "--corr-search", "-30", "-30", "30", "30",
            "--subpixel-mode", "9",
            "--save-left-right-disparity-difference", 
            "--individually-normalize",
        ]

        _run_cmd(cmd, msg="Dense correlation: parallel_stereo")
    else:
        if verbose:
            print(f"\n  Disparity map already exists: {disparity_fn}")
            print("  Use --overwrite to regenerate.")

    # ── Step 2: Extract matches from disparity via image_align ─
    if (not os.path.exists(output_gpkg)) or overwrite:
        if not os.path.exists(disparity_fn):
            sys.exit(
                f"Disparity map not found: {disparity_fn}\n"
                "Dense correlation may have failed."
            )

        if pixel_only:
            if verbose:
                print("\n══════════════════════════════════════════════════")
                print("  Sampling dense matches from the disparity map (pixel units)")
                print("══════════════════════════════════════════════════")
            _disparity_to_pixel_gpkg(disparity_fn, disp_agreement_fn, output_gpkg)
            if verbose:
                print(f"\n  Dense matches written to: {output_gpkg}")
            return

        if verbose:
            print("\n══════════════════════════════════════════════════")
            print("  Extracting dense matches (image_align)")
            print("══════════════════════════════════════════════════")

        image_align_bin = _find_executable("image_align")

        disparity_params_str = f"{disparity_fn} 30000 {disp_agreement_fn}"

        cmd = [
            image_align_bin,
            left,
            right,
            "--disparity-params", disparity_params_str,
            "--output-prefix", dm_outprefix,
            "--match-points-geopackage", output_gpkg,
            "--individually-normalize",
        ]

        _run_cmd(cmd, msg="Dense match extraction: image_align")

    else:
        if verbose:
            print(f"\n  Dense matches already exist: {output_gpkg}")
            print("  Use --overwrite to regenerate.")

    if verbose and os.path.exists(output_gpkg):
        print(f"\n  Dense matches written to: {output_gpkg}")
