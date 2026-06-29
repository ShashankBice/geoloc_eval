#! /usr/bin/env python
"""
geolocation_assessment — Assess horizontal geolocation accuracy between
a source and reference image using ASP's image_align, sparse_disp, and parallel_stereo.

Supports three matching modes:
  - sparse_ip:   sparse interest-point matching (image_align)
  - sparse_disp: sparse disparity correlation (sparse_disp)
  - dense_disp:  dense MGM correlation (parallel_stereo + image_align)
"""

import os
import sys
import subprocess
from shutil import which
from pathlib import Path
from typing import Literal, Annotated

import cyclopts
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
    uncertainty_mode: Literal[1, 2] = 2,
    overwrite: Annotated[bool, cyclopts.Parameter(negative="")] = False,
    verbose: Annotated[bool, cyclopts.Parameter(negative="")] = True,
) -> None:
    """
    Assess horizontal geolocation accuracy between a source and reference image.

    Co-registers both images to a common grid (intersection extent at source
    resolution), then performs sparse interest-point matching, sparse disparity
    correlation, or dense pixel-level correlation using ASP tools to measure
    sub-pixel displacement vectors.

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
    uncertainty_mode
        Uncertainty estimation mode (sparse_disp mode only): 1 (Peak-sharpness)- 2 (Cremer-Rao).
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
    
    # ─── Create output directory ───────────────────────────────
    outdir = Path(output)
    outdir.mkdir(parents=True, exist_ok=True)

    # ─── Derive output naming ─────────────────────────────────
    src_prefix = _get_prefix(source)
    ref_prefix = _get_prefix(reference)
    match_prefix = f"{ref_prefix}__{src_prefix}"

    # ─── Warp or symlink ──────────────────────────────────────
    src_warp_fn = outdir / f"{src_prefix}_warp.tif"
    ref_warp_fn = outdir / f"{ref_prefix}_warp.tif"

    if (not src_warp_fn.exists() or not ref_warp_fn.exists()) or overwrite:
        if _needs_warp(source, reference):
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
    # ─── Execute matching ──────────────────────────────────────
    if mode == "sparse_ip":
        _run_sparse_ip(
            left=str(ref_warp_fn),
            right=str(src_warp_fn),
            outprefix=outprefix,
            output_gpkg=output_gpkg,
            ip_detect_method=ip_detect_method,
            overwrite=overwrite,
            verbose=verbose,
        )

    elif mode == "sparse_disp":
        _run_sparse_disp(
            left=str(ref_warp_fn),
            right=str(src_warp_fn),
            outprefix=outprefix,
            output_gpkg=output_gpkg,
            uncertainty_mode=uncertainty_mode,
            overwrite=overwrite,
            verbose=verbose,
        )

    elif mode == "dense_disp":
        _run_dense_disp(
            left=str(ref_warp_fn),
            right=str(src_warp_fn),
            outprefix=outprefix,
            output_gpkg=output_gpkg,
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

    if verbose:
        print("\n══════════════════════════════════════════════════")
        print("  Geolocation assessment complete")
        print(f"  Results in: {outdir}")
        if os.path.exists(output_gpkg):
            print(f"  Match points: {output_gpkg}")
        print("══════════════════════════════════════════════════\n")



# ═══════════════════════════════════════════════════════════════
# Sparse IP matching
# ═══════════════════════════════════════════════════════════════

def _run_sparse_ip(
    left: str,
    right: str,
    outprefix: str,
    output_gpkg: str,
    ip_detect_method: int,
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
        "--match-points-geopackage", output_gpkg,
    ]

    _run_cmd(cmd, msg="Sparse IP matching: image_align")

    # Rename ASP output to desired gpkg name
    asp_gpkg = f"{outprefix}-dm.gpkg"
    if os.path.exists(asp_gpkg):
        os.replace(asp_gpkg, output_gpkg)
        if verbose:
            print(f"\n  Sparse IP matches written to: {output_gpkg}")
    else:
        if verbose:
            print(f"\n  Warning: expected output not found: {asp_gpkg}")

# ═══════════════════════════════════════════════════════════════
# Sparse disparity matching
# ═══════════════════════════════════════════════════════════════

def _run_sparse_disp(
    left: str,
    right: str,
    outprefix: str,
    output_gpkg: str,
    uncertainty_mode: int,
    overwrite: bool,
    verbose: bool,
) -> None:
    """Run sparse disparity matching via sparse_disp."""

    if os.path.exists(output_gpkg) and not overwrite:
        if verbose:
            print(f"\nSparse disparity matches already exist: {output_gpkg}")
            print("  Use --overwrite to regenerate.")
        return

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
        "--subpixel-mode", "1",
        "--uncertainty-mode", str(uncertainty_mode),
        "--save-match-file",
        "--match-points-geopackage", output_gpkg,
    ]

    _run_cmd(cmd, msg="Sparse disparity matching: sparse_disp")

    if os.path.exists(output_gpkg):
        if verbose:
            print(f"\n  Sparse disparity matches written to: {output_gpkg}")
    else:
        if verbose:
            print(f"\n  Warning: expected output not found: {output_gpkg}")


# ═══════════════════════════════════════════════════════════════
# Dense disparity matching
# ═══════════════════════════════════════════════════════════════

def _run_dense_disp(
    left: str,
    right: str,
    outprefix: str,
    output_gpkg: str,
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
            #"--stereo-algorithm", "asp_mgm",
            "--stereo-algorithm", "asp_bm",
            "--cost-mode", "2",
            "--corr-seed-mode", "0",
            "--corr-search", "-30", "-30", "30", "30",
            "--subpixel-mode", "1",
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
