#! /usr/bin/env python
"""
rioxarray-based equivalent of warplib.memwarp_multi_fn (https://github.com/dshean/pygeotools)
## the original warplib was designed to work with pygeotools raster objects and written by Dr. David Shean(https://github.com/dshean). All credits to him for the original work. This is a port to work with xarray DataArray objects and rioxarray.
Co-registers multiple rasters to a common grid (CRS, resolution, extent) in memory.
"""

import numpy as np
import rioxarray  # noqa: F401
import xarray as xr
from pyproj import CRS
from shapely.geometry import box
from shapely.ops import unary_union
from rasterio.enums import Resampling

from .iotool import fn_getda_multi


# ──────────────────────────────────────────────
# Resampling parser
# ──────────────────────────────────────────────
RESAMPLING_MAP = {
    "near": Resampling.nearest,
    "bilinear": Resampling.bilinear,
    "cubic": Resampling.cubic,
    "cubicspline": Resampling.cubic_spline,
    "lanczos": Resampling.lanczos,
    "average": Resampling.average,
    "mode": Resampling.mode,
}


def parse_resampling(r: str = "cubic") -> Resampling:
    if r not in RESAMPLING_MAP:
        raise ValueError(
            f"Invalid resampling method '{r}'. "
            f"Choose from: {list(RESAMPLING_MAP.keys())}"
        )
    return RESAMPLING_MAP[r]


# ──────────────────────────────────────────────
# CRS / resolution / extent parsers
# ──────────────────────────────────────────────
def parse_t_srs(t_srs, da_list=None):
    """
    Resolve target CRS from flexible input.

    Parameters
    ----------
    t_srs : str, CRS, xr.DataArray, or {'first','last'}
    da_list : list of xr.DataArray, optional

    Returns
    -------
    pyproj.CRS
    """
    if t_srs is None or t_srs == "first":
        return da_list[0].rio.crs
    if t_srs == "last":
        return da_list[-1].rio.crs
    if isinstance(t_srs, CRS):
        return t_srs
    if isinstance(t_srs, xr.DataArray):
        return t_srs.rio.crs
    # str  → "EPSG:4326", proj4, WKT, etc.
    return CRS.from_user_input(t_srs)


def parse_res(res, da_list=None, t_srs=None):
    """
    Resolve target resolution (in t_srs units) from flexible input.

    Returns
    -------
    float or None   (None ⇒ keep source resolution per-dataset)
    """
    if t_srs is None and da_list is not None:
        t_srs = da_list[0].rio.crs

    def _get_res(da, t_srs):
        """Get the square (mean absolute) resolution of da in t_srs units."""
        if da.rio.crs == t_srs:
            rx, ry = da.rio.resolution()
            return (abs(rx) + abs(ry)) / 2.0
        # quick reproject of a tiny dummy isn't needed;
        # approximate via transform of the extent diagonal
        tmp = da.rio.reproject(t_srs)
        rx, ry = tmp.rio.resolution()
        return (abs(rx) + abs(ry)) / 2.0

    if isinstance(res, (int, float)):
        return float(res)

    if isinstance(res, xr.DataArray):
        return _get_res(res, t_srs)

    # string keywords
    res_values = [_get_res(da, t_srs) for da in da_list]

    keyword_map = {
        "first": lambda rv: rv[0],
        "last": lambda rv: rv[-1],
        "min": lambda rv: min(rv),
        "max": lambda rv: max(rv),
        "mean": lambda rv: float(np.mean(rv)),
        "med": lambda rv: float(np.median(rv)),
        "common_scale_factor": lambda rv: np.sqrt(max(rv) / min(rv)) * min(rv),
    }

    if res in keyword_map:
        return keyword_map[res](res_values)
    if res == "source":
        return None

    return float(res)


def _bounds_in_crs(da, target_crs):
    """Return (xmin, ymin, xmax, ymax) of da reprojected to target_crs."""
    if da.rio.crs == target_crs:
        l, b, r, t = da.rio.bounds()
        return (l, b, r, t)
    # Transform the four corners via shapely/pyproj
    from pyproj import Transformer
    l, b, r, t = da.rio.bounds()
    transformer = Transformer.from_crs(da.rio.crs, target_crs, always_xy=True)
    xs, ys = transformer.transform([l, r, l, r], [b, b, t, t])
    return (min(xs), min(ys), max(xs), max(ys))


def parse_extent(extent, da_list=None, t_srs=None):
    """
    Resolve target extent [xmin, ymin, xmax, ymax] from flexible input.

    Returns
    -------
    tuple of float or None   (None ⇒ keep source extent per-dataset)
    """
    if t_srs is None and da_list is not None:
        t_srs = da_list[0].rio.crs

    if isinstance(extent, (list, tuple, np.ndarray)) and len(extent) == 4:
        return tuple(float(v) for v in extent)

    if isinstance(extent, xr.DataArray):
        return _bounds_in_crs(extent, t_srs)

    if extent == "source" or extent is None:
        return None

    boxes = [box(*_bounds_in_crs(da, t_srs)) for da in da_list]

    if extent == "first":
        return _bounds_in_crs(da_list[0], t_srs)
    if extent == "last":
        return _bounds_in_crs(da_list[-1], t_srs)

    if extent == "intersection":
        geom = boxes[0]
        for b in boxes[1:]:
            geom = geom.intersection(b)
        if geom.is_empty:
            raise ValueError("Input rasters do not intersect.")
        return geom.bounds  # (xmin, ymin, xmax, ymax)

    if extent == "union":
        geom = unary_union(boxes)
        return geom.bounds

    # Last resort: space-separated string
    return tuple(float(v) for v in extent.split())


# ──────────────────────────────────────────────
# Core warp function (single DataArray)
# ──────────────────────────────────────────────
def warp_da(
    da,
    res=None,
    extent=None,
    t_srs=None,
    r="cubic",
    dst_ndv=0,
):
    """
    Warp a single xr.DataArray to the target grid.

    Parameters
    ----------
    da : xr.DataArray  (opened with rioxarray)
    res : float or None
    extent : (xmin, ymin, xmax, ymax) or None
    t_srs : pyproj.CRS
    r : str  – resampling algorithm name
    dst_ndv : numeric – output nodata value

    Returns
    -------
    xr.DataArray  – warped, in memory
    """
    resampling = parse_resampling(r)

    if t_srs is None:
        t_srs = da.rio.crs

    # ---- build reproject kwargs ----
    reproject_kw = dict(
        dst_crs=t_srs,
        resampling=resampling,
        nodata=dst_ndv,
    )
    if res is not None:
        reproject_kw["resolution"] = res

    # If an explicit extent is provided, set the transform + shape
    if extent is not None:
        xmin, ymin, xmax, ymax = extent
        if res is None:
            # fall back to source resolution in target CRS
            rx, ry = da.rio.resolution()
            res = (abs(rx) + abs(ry)) / 2.0
        import rasterio.transform as riot

        width = int(round((xmax - xmin) / res))
        height = int(round((ymax - ymin) / res))
        dst_transform = riot.from_bounds(xmin, ymin, xmax, ymax, width, height)

        reproject_kw["transform"] = dst_transform
        reproject_kw["shape"] = (height, width)
        # remove resolution key since we're specifying transform+shape
        reproject_kw.pop("resolution", None)

    warped = da.rio.reproject(**reproject_kw)
    return warped


# ──────────────────────────────────────────────
# Multi-warp: the rioxarray equivalent of
# warplib.memwarp_multi_fn
# ──────────────────────────────────────────────
def memwarp_multi_fn(
    src_fn_list,
    res="first",
    extent="intersection",
    t_srs="first",
    r="cubic",
    dst_ndv=0,
    verbose=True,
):
    """
    Open a list of raster files and co-register them to a common grid in memory.

    Parameters
    ----------
    src_fn_list : list of str (file paths)
    res : float | str | xr.DataArray
        Target resolution. Keywords: 'first','last','min','max','mean','med','source'
    extent : tuple | str | xr.DataArray
        Target extent. Keywords: 'first','last','intersection','union','source'
    t_srs : str | CRS | xr.DataArray
        Target CRS.  Keywords: 'first','last', or any CRS input
    r : str
        Resampling algorithm ('near','bilinear','cubic','cubicspline','lanczos','average','mode')
    dst_ndv : numeric
        Output nodata value
    verbose : bool

    Returns
    -------
    list of xr.DataArray  – all on the same grid
    """
    # 1. Open -----------------------------------------------------------
    da_list = [fn_getda_multi(fn, masked=False) for fn in src_fn_list]

    # 2. Parse targets --------------------------------------------------
    target_crs = parse_t_srs(t_srs, da_list)
    target_res = parse_res(res, da_list, target_crs)
    target_extent = parse_extent(extent, da_list, target_crs)

    if verbose:
        print(f"\nWarping all inputs to the following:")
        print(f"  Resolution : {target_res}")
        print(f"  Extent     : {target_extent}")
        print(f"  CRS        : {target_crs.to_proj4()}")
        print(f"  Resampling : {r}\n")

    # 3. Warp each ------------------------------------------------------
    out_list = []
    for i, da in enumerate(da_list):
        if verbose:
            print(f"  {i + 1} of {len(da_list)}: {src_fn_list[i]}")

        # --- short-circuit check (skip warp if already matching) ---
        needs_warp = False
        precision = 1e-3
        if CRS(da.rio.crs).is_geographic:
            precision = 1e-8

        # CRS check
        if not CRS(da.rio.crs).equals(target_crs):
            needs_warp = True

        # Resolution check
        if not needs_warp and target_res is not None:
            rx, ry = da.rio.resolution()
            src_res = (abs(rx) + abs(ry)) / 2.0
            if abs(src_res - target_res) > precision:
                needs_warp = True

        # Extent check
        if not needs_warp and target_extent is not None:
            src_bounds = da.rio.bounds()  # (left, bottom, right, top)
            for a, b in zip(src_bounds, target_extent):
                if abs(a - b) > precision:
                    needs_warp = True
                    break

        if needs_warp:
            warped = warp_da(
                da,
                res=target_res,
                extent=target_extent,
                t_srs=target_crs,
                r=r,
                dst_ndv=dst_ndv,
            )
            out_list.append(warped)
        else:
            if verbose:
                print("    → already on target grid, skipping warp")
            out_list.append(da)

    return out_list


# ──────────────────────────────────────────────
# Convenience: accept DataArrays directly
# (analogous to warplib.memwarp_multi)
# ──────────────────────────────────────────────
def memwarp_multi(
    da_list,
    res="first",
    extent="intersection",
    t_srs="first",
    r="cubic",
    dst_ndv=0,
    verbose=True,
):
    """Co-register a list of already-opened xr.DataArrays to a common grid."""
    target_crs = parse_t_srs(t_srs, da_list)
    target_res = parse_res(res, da_list, target_crs)
    target_extent = parse_extent(extent, da_list, target_crs)

    if verbose:
        print(f"\nWarping all inputs to the following:")
        print(f"  Resolution : {target_res}")
        print(f"  Extent     : {target_extent}")
        print(f"  CRS        : {target_crs.to_proj4()}")
        print(f"  Resampling : {r}\n")

    out_list = []
    for i, da in enumerate(da_list):
        needs_warp = False
        precision = 1e-3
        if CRS(da.rio.crs).is_geographic:
            precision = 1e-8

        if not CRS(da.rio.crs).equals(target_crs):
            needs_warp = True
        if not needs_warp and target_res is not None:
            rx, ry = da.rio.resolution()
            src_res = (abs(rx) + abs(ry)) / 2.0
            if abs(src_res - target_res) > precision:
                needs_warp = True
        if not needs_warp and target_extent is not None:
            src_bounds = da.rio.bounds()
            for a, b in zip(src_bounds, target_extent):
                if abs(a - b) > precision:
                    needs_warp = True
                    break

        if needs_warp:
            out_list.append(
                warp_da(da, target_res, target_extent, target_crs, r, dst_ndv)
            )
        else:
            out_list.append(da)

    return out_list