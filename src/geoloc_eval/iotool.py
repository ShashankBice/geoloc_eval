#! /usr/bin/env python
"""
iolib — rioxarray/rasterio port of pygeotools.lib.iolib
## the original iolib was designed to work with pygeotools raster objects and written by Dr. David Shean(https://github.com/dshean). All credits to him for the original work. This is a port to work with xarray DataArray objects and rioxarray.

Designed to work with xr.DataArray objects produced by the warplib port.
Supports GeoTIFF and COG output.

Dependencies: rioxarray, rasterio, xarray, numpy
"""

import os
import warnings
from typing import Optional, Union, List

import numpy as np
import xarray as xr
import rioxarray  # noqa: F401 — registers .rio accessor
import rasterio
from rasterio.transform import Affine
from pyproj import CRS


# ═══════════════════════════════════════════════════════════════
# File utilities
# ═══════════════════════════════════════════════════════════════

def fn_check(fn: str) -> bool:
    """Check whether a file exists."""
    return os.path.exists(fn)


def fn_list_check(fn_list: List[str]) -> bool:
    """Verify all files in a list exist."""
    status = True
    for fn in fn_list:
        if not fn_check(fn):
            print(f"Unable to find: {fn}")
            status = False
    return status


# ═══════════════════════════════════════════════════════════════
# Reading rasters → xr.DataArray
# ═══════════════════════════════════════════════════════════════

def fn_getda(fn: str, bnum: int = 1, masked: bool = True) -> xr.DataArray:
    """Open a raster file and return a single-band xr.DataArray.

    Parameters
    ----------
    fn : str
        Input filename
    bnum : int
        Band number (1-indexed)
    masked : bool
        If True, nodata pixels become NaN

    Returns
    -------
    xr.DataArray
        2D DataArray (y, x) with CRS/transform via .rio
    """
    da = rioxarray.open_rasterio(fn, masked=masked)
    if "band" in da.dims:
        da = da.sel(band=bnum, drop=True)
    return da


def fn_getda_multi(fn: str, masked: bool = True) -> xr.DataArray:
    """Open a multi-band raster, keeping the band dimension.

    Returns
    -------
    xr.DataArray
        3D DataArray (band, y, x)
    """
    return rioxarray.open_rasterio(fn, masked=masked)


def fn_getma(fn: str, bnum: int = 1) -> np.ma.MaskedArray:
    """Get a NumPy masked array from filename (backward compat).

    Parameters
    ----------
    fn : str
        Input filename
    bnum : int
        Band number (1-indexed)

    Returns
    -------
    np.ma.MaskedArray
    """
    da = fn_getda(fn, bnum=bnum, masked=True)
    arr = da.values
    ndv = da.rio.nodata if da.rio.nodata is not None else da.rio.encoded_nodata
    if ndv is not None and not np.isnan(ndv):
        mask = np.isclose(arr, ndv) | np.isnan(arr)
    else:
        mask = np.isnan(arr)
    return np.ma.MaskedArray(arr, mask=mask, fill_value=ndv if ndv is not None else 0)


# ═══════════════════════════════════════════════════════════════
# Subsampled reading
# ═══════════════════════════════════════════════════════════════

def fn_getda_sub(
    fn: str,
    bnum: int = 1,
    scale: Optional[float] = None,
    maxdim: int = 1024,
    masked: bool = True,
) -> xr.DataArray:
    """Load a subsampled DataArray.

    Parameters
    ----------
    fn : str
        Input filename
    bnum : int
        Band number (1-indexed)
    scale : float, optional
        Downsampling factor
    maxdim : int
        Max dimension along either axis (used if scale is None)
    masked : bool
        Mask nodata values

    Returns
    -------
    xr.DataArray
        Subsampled 2D DataArray
    """
    with rasterio.open(fn) as src:
        ns, nl = src.width, src.height

        if scale is None:
            scale = max(ns / float(maxdim), nl / float(maxdim))

        if scale <= 1:
            return fn_getda(fn, bnum=bnum, masked=masked)

        out_ns = int(round(ns / scale))
        out_nl = int(round(nl / scale))

        data = src.read(bnum, out_shape=(out_nl, out_ns))
        ndv = src.nodata
        new_transform = src.transform * src.transform.scale(ns / out_ns, nl / out_nl)
        src_crs = src.crs

    # Build coordinate arrays
    xs = np.array([new_transform.c + (col + 0.5) * new_transform.a for col in range(out_ns)])
    ys = np.array([new_transform.f + (row + 0.5) * new_transform.e for row in range(out_nl)])

    da = xr.DataArray(data, dims=["y", "x"], coords={"y": ys, "x": xs})
    if src_crs is not None:  # Level-1B images have no CRS
        da = da.rio.write_crs(src_crs)
    da = da.rio.write_transform(new_transform)

    if ndv is not None:
        da = da.rio.write_nodata(ndv)
        if masked:
            da = da.where(da != ndv)

    return da


# ═══════════════════════════════════════════════════════════════
# NoData utilities
# ═══════════════════════════════════════════════════════════════

def get_ndv(src: Union[str, xr.DataArray]) -> float:
    """Get NoData value from filename or DataArray.

    Implements the original heuristic:
    1. Check explicit nodata tag
    2. If None, inspect upper-left and lower-right corners
    3. Default to 0

    Parameters
    ----------
    src : str or xr.DataArray

    Returns
    -------
    float
    """
    if isinstance(src, str):
        with rasterio.open(src) as ds:
            ndv = ds.nodata
            if ndv is not None:
                return float(ndv)
            # Heuristic
            ul = float(ds.read(1, window=rasterio.windows.Window(0, 0, 1, 1)))
            lr = float(ds.read(1, window=rasterio.windows.Window(ds.width - 1, ds.height - 1, 1, 1)))
            if np.isnan(ul) or ul == lr:
                return ul
            return 0.0

    elif isinstance(src, xr.DataArray):
        ndv = src.rio.nodata
        if ndv is None:
            ndv = src.rio.encoded_nodata
        if ndv is not None:
            return float(ndv)
        # Heuristic
        arr = src.values
        ul = float(arr[0, 0]) if arr.ndim == 2 else float(arr[0, 0, 0])
        lr = float(arr[-1, -1]) if arr.ndim == 2 else float(arr[0, -1, -1])
        if np.isnan(ul) or ul == lr:
            return ul
        return 0.0

    else:
        warnings.warn("Unrecognized source type; returning ndv=0")
        return 0.0


# ═══════════════════════════════════════════════════════════════
# Writing rasters — the core function
# ═══════════════════════════════════════════════════════════════

def write_raster(
    a: Union[np.ndarray, np.ma.MaskedArray, xr.DataArray],
    dst_fn: str,
    src_da: Optional[xr.DataArray] = None,
    ndv: Optional[float] = None,
    transform: Optional[Affine] = None,
    crs: Optional[Union[str, CRS]] = None,
    driver: str = "GTiff",
    sparse: bool = False,
    compress: Optional[str] = None,
    overviews: bool = False,
    overview_levels: Optional[List[int]] = None,
    overview_resampling: str = "average",
    verbose: bool = True,
):
    """Write an array to disk as GeoTIFF or COG.

    Parameters
    ----------
    a : np.ndarray, np.ma.MaskedArray, or xr.DataArray
        Input array. If xr.DataArray with .rio metadata, spatial info
        is extracted automatically.
    dst_fn : str
        Output filename
    src_da : xr.DataArray, optional
        Reference DataArray to copy CRS/transform/nodata from.
        Only used when `a` is a raw numpy array.
    ndv : float, optional
        Output NoData value. If None, inferred from input.
    transform : rasterio.Affine, optional
        Output affine transform. Overrides src_da.
    crs : str or CRS, optional
        Output CRS. Overrides src_da.
    driver : str
        'GTiff' (default) or 'COG'
    sparse : bool
        Use PACKBITS compression (better for mostly-nodata data)
    compress : str, optional
        Compression override ('lzw', 'deflate', 'zstd', 'packbits')
    overviews : bool
        Build internal overviews (GTiff only; COG does this automatically)
    overview_levels : list of int, optional
        Decimation levels (default: [2, 4, 8, 16, 32])
    overview_resampling : str
        Resampling for overviews
    verbose : bool
        Print output filename

    Examples
    --------
    # Write xr.DataArray directly (most common usage with warplib port)
    >>> write_raster(da, 'output.tif')

    # Write as COG
    >>> write_raster(da, 'output.tif', driver='COG')

    # Write numpy array using reference DataArray for spatial info
    >>> write_raster(diff_array, 'dh.tif', src_da=warped[0], ndv=-9999)

    # Sparse output
    >>> write_raster(da, 'sparse.tif', sparse=True)
    """
    if verbose:
        print(f"Writing: {dst_fn}")

    # ─── Resolve array + metadata ──────────────────────────────
    out_transform, out_crs, out_ndv = None, None, None

    if isinstance(a, xr.DataArray):
        out_transform = a.rio.transform()
        out_crs = a.rio.crs
        out_ndv = a.rio.nodata if a.rio.nodata is not None else a.rio.encoded_nodata
        arr = a.values.copy()
    elif isinstance(a, np.ma.MaskedArray):
        out_ndv = float(a.fill_value)
        arr = a.filled()
    elif isinstance(a, np.ndarray):
        arr = a.copy()
    else:
        raise TypeError(f"Unsupported input type: {type(a)}")

    # Apply explicit overrides
    if ndv is not None:
        out_ndv = ndv
    if transform is not None:
        out_transform = transform
    if crs is not None:
        out_crs = CRS.from_user_input(crs) if isinstance(crs, str) else crs

    # Fall back to src_da
    if src_da is not None:
        if out_transform is None:
            out_transform = src_da.rio.transform()
        if out_crs is None:
            out_crs = src_da.rio.crs
        if out_ndv is None:
            out_ndv = src_da.rio.nodata if src_da.rio.nodata is not None else src_da.rio.encoded_nodata

    # ─── Validate ──────────────────────────────────────────────
    if out_transform is None:
        raise ValueError("Cannot determine transform. Provide `transform`, `src_da`, or an xr.DataArray with .rio metadata.")
    if out_crs is None:
        raise ValueError("Cannot determine CRS. Provide `crs`, `src_da`, or an xr.DataArray with .rio metadata.")

    # Default ndv
    if out_ndv is None:
        out_ndv = np.nan if np.issubdtype(arr.dtype, np.floating) else 0

    # ─── Shape handling ────────────────────────────────────────
    if arr.ndim == 2:
        arr = arr[np.newaxis, :, :]  # → (1, H, W)
    count, height, width = arr.shape

    # Bool → uint8
    if arr.dtype == np.bool_:
        arr = arr.astype(np.uint8)
        out_ndv = 0

    # Fill NaN with ndv for float arrays (rasterio needs filled arrays)
    if np.issubdtype(arr.dtype, np.floating) and not np.isnan(out_ndv):
        arr = np.where(np.isnan(arr), out_ndv, arr)

    # ─── Determine compression ─────────────────────────────────
    if compress is not None:
        out_compress = compress
    elif sparse:
        out_compress = "packbits"
    else:
        out_compress = "lzw"

    # ─── Build profile and write ───────────────────────────────
    if driver.upper() == "COG":
        profile = {
            "driver": "COG",
            "dtype": arr.dtype,
            "width": width,
            "height": height,
            "count": count,
            "crs": out_crs,
            "transform": out_transform,
            "nodata": out_ndv,
            "compress": out_compress,
        }
        # COG driver handles tiling, overviews, byte ordering internally
        with rasterio.open(dst_fn, "w", **profile) as dst:
            dst.write(arr)

    else:
        # Standard GTiff
        profile = {
            "driver": "GTiff",
            "dtype": arr.dtype,
            "width": width,
            "height": height,
            "count": count,
            "crs": out_crs,
            "transform": out_transform,
            "nodata": out_ndv,
            "compress": out_compress,
            "tiled": True,
            "blockxsize": 256,
            "blockysize": 256,
            "bigtiff": "IF_SAFER",
        }

        # Predictor for better compression
        if out_compress in ("lzw", "deflate", "zstd"):
            if np.issubdtype(arr.dtype, np.floating):
                profile["predictor"] = 3
            elif np.issubdtype(arr.dtype, np.integer):
                profile["predictor"] = 2

        with rasterio.open(dst_fn, "w", **profile) as dst:
            dst.write(arr)

            # Optional overviews (COG doesn't need this)
            if overviews:
                if overview_levels is None:
                    overview_levels = [2, 4, 8, 16, 32]
                min_dim = min(height, width)
                overview_levels = [l for l in overview_levels if min_dim // l >= 1]

                from rasterio.enums import Resampling
                rs_map = {
                    "nearest": Resampling.nearest,
                    "average": Resampling.average,
                    "cubic": Resampling.cubic,
                    "bilinear": Resampling.bilinear,
                    "mode": Resampling.mode,
                }
                dst.build_overviews(overview_levels, rs_map.get(overview_resampling, Resampling.average))
                dst.update_tags(ns="rio_overview")
                if verbose:
                    print(f"  Overviews: {overview_levels}")


# ═══════════════════════════════════════════════════════════════
# Convenience alias
# ═══════════════════════════════════════════════════════════════

# For muscle-memory compatibility
writeGTiff = write_raster


# ═══════════════════════════════════════════════════════════════
# Replace nodata in existing file
# ═══════════════════════════════════════════════════════════════

def replace_ndv(src_fn: str, new_ndv: float, dst_fn: Optional[str] = None):
    """Replace the nodata value in a raster file.

    Parameters
    ----------
    src_fn : str
        Input filename
    new_ndv : float
        New NoData value
    dst_fn : str, optional
        Output filename. If None, overwrites src_fn.
    """
    if dst_fn is None:
        dst_fn = src_fn

    with rasterio.open(src_fn) as src:
        profile = src.profile.copy()
        old_ndv = src.nodata
        data = src.read()

    if old_ndv is not None:
        mask = np.isnan(data) if np.isnan(old_ndv) else np.isclose(data, old_ndv)
        data[mask] = new_ndv

    profile["nodata"] = new_ndv
    with rasterio.open(dst_fn, "w", **profile) as dst:
        dst.write(data)