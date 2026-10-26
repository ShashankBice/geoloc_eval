#! /usr/bin/env python
"""
pltlib — rioxarray port of pygeotools.lib.pltlib

Quick raster visualization using xr.DataArray objects with
standardized display settings (colorbar, scalebar, hillshade).

Dependencies: matplotlib, matplotlib-scalebar, numpy, rioxarray, xarray
"""

import numpy as np
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.colors as colors
import xarray as xr
import rioxarray  # noqa: F401

from .iotool import fn_getda, fn_getda_sub


# ═══════════════════════════════════════════════════════════════
# Global defaults
# ═══════════════════════════════════════════════════════════════

imshow_kwargs = {"interpolation": "none"}
cbar_kwargs = {"orientation": "vertical"}


# ═══════════════════════════════════════════════════════════════
# Colormap / colorbar utilities
# ═══════════════════════════════════════════════════════════════

class MidpointNormalize(colors.Normalize):
    """
    Normalize colorbar so diverging bars work from a prescribed midpoint.

    Usage:
        im = ax.imshow(arr, norm=MidpointNormalize(midpoint=0, vmin=-100, vmax=100))
    """
    def __init__(self, vmin=None, vmax=None, midpoint=None, clip=False):
        self.midpoint = midpoint
        colors.Normalize.__init__(self, vmin, vmax, clip)

    def __call__(self, value, clip=None):
        x, y = [self.vmin, self.midpoint, self.vmax], [0, 0.5, 1]
        return np.ma.masked_array(np.interp(value, x, y), np.isnan(value))


def get_clim(a, clim_perc=(2, 98)):
    """Compute percentile stretch for input array."""
    if isinstance(a, xr.DataArray):
        vals = a.values[np.isfinite(a.values)]
    elif isinstance(a, np.ma.MaskedArray):
        vals = a.compressed()
    else:
        vals = a[np.isfinite(a)]

    if vals.size == 0:
        return (0, 1)

    clim = (np.nanpercentile(vals, clim_perc[0]),
            np.nanpercentile(vals, clim_perc[1]))

    if clim[0] == clim[1]:
        clim = (clim[0] - 1, clim[0] + 1)

    return clim


def get_cbar_extend(a, clim=None):
    """Determine whether to add triangles to colorbar ends."""
    if isinstance(a, xr.DataArray):
        vals = a.values[np.isfinite(a.values)]
    elif isinstance(a, np.ma.MaskedArray):
        vals = a.compressed()
    else:
        vals = a[np.isfinite(a)]

    if vals.size == 0:
        return "neither"

    if clim is None:
        clim = get_clim(a)

    a_min, a_max = vals.min(), vals.max()
    if a_min >= clim[0] and a_max <= clim[1]:
        return "neither"
    elif a_min >= clim[0] and a_max > clim[1]:
        return "max"
    elif a_min < clim[0] and a_max <= clim[1]:
        return "min"
    return "both"


def cmap_setndv(cmap_name):
    """Get colormap with nodata set to opaque black (or gray for inferno)."""
    cmap = plt.get_cmap(cmap_name).copy()
    if "inferno" in cmap_name:
        cmap.set_bad("0.5", alpha=1)
    else:
        cmap.set_bad("k", alpha=1)
    return cmap


def hide_ticks(ax):
    """Turn off ticks and tick labels."""
    ax.get_xaxis().set_visible(False)
    ax.get_yaxis().set_visible(False)


def add_cbar(ax, mappable, label=None, arr=None, clim=None, fontsize=10, **kwargs):
    """Add colorbar to axes for a previously plotted mappable."""
    from mpl_toolkits.axes_grid1 import make_axes_locatable

    fig = ax.get_figure()
    divider = make_axes_locatable(ax)
    cax = divider.append_axes("right", size="2%", pad="1%")

    cb_kwargs = dict(cbar_kwargs)
    cb_kwargs.update(kwargs)

    if arr is not None and clim is not None:
        cb_kwargs["extend"] = get_cbar_extend(arr, clim=clim)

    cbar = fig.colorbar(mappable, cax=cax, **cb_kwargs)
    if label is not None:
        cbar.set_label(label, size=fontsize)
    cbar.ax.tick_params(labelsize=fontsize)
    cbar.set_alpha(1)
    #cbar.draw_all()
    return cbar


# ═══════════════════════════════════════════════════════════════
# Scalebar
# ═══════════════════════════════════════════════════════════════

def best_scalebar_location(a, length_pad=0.2, height_pad=0.1):
    """Determine best corner for scalebar based on valid pixel density."""
    if isinstance(a, xr.DataArray):
        arr = a.values
        valid = np.isfinite(arr)
    elif isinstance(a, np.ma.MaskedArray):
        valid = ~a.mask
    else:
        valid = np.isfinite(a)

    ny, nx = valid.shape[-2], valid.shape[-1]
    length = int(nx * length_pad)
    height = int(ny * height_pad)

    # Count valid pixels in each corner
    if valid.ndim == 3:
        valid = valid[0]  # take first band

    d = {
        "upper right": valid[0:height, -length:].sum(),
        "upper left": valid[0:height, 0:length].sum(),
        "lower right": valid[-height:, -length:].sum(),
        "lower left": valid[-height:, 0:length].sum(),
    }
    # Best location = corner with fewest valid pixels (least data obscured)
    return min(d, key=d.get)


def add_scalebar(ax, res, location="lower right", arr=None):
    """Add a scalebar to axes. `res` is pixel size in meters."""
    from matplotlib_scalebar.scalebar import ScaleBar

    if arr is not None:
        location = best_scalebar_location(arr)
    sb = ScaleBar(res, location=location, border_pad=0.5)
    ax.add_artist(sb)


def _get_res_meters(da):
    """Get approximate pixel resolution in meters from a DataArray."""
    crs = da.rio.crs
    rx, ry = da.rio.resolution()
    res = (abs(rx) + abs(ry)) / 2.0

    if crs is not None and crs.is_geographic:
        # Approximate degrees → meters at center latitude
        y_center = float(da.y.values[len(da.y) // 2])
        res = res * 111320 * np.cos(np.radians(y_center))

    return res


# ═══════════════════════════════════════════════════════════════
# Hillshade
# ═══════════════════════════════════════════════════════════════

def hillshade(da, azimuth=315, altitude=45):
    """
    Compute hillshade from a DEM DataArray.

    Parameters
    ----------
    da : xr.DataArray
        Input DEM (2D)
    azimuth : float
        Sun azimuth in degrees
    altitude : float
        Sun altitude in degrees

    Returns
    -------
    np.ndarray
        Hillshade array (0-255 range)
    """
    arr = da.values.astype(float)
    if arr.ndim == 3:
        arr = arr[0]

    rx, ry = da.rio.resolution()
    dx = abs(rx)
    dy = abs(ry)

    # Gradient
    dzdx = np.gradient(arr, dx, axis=1)
    dzdy = np.gradient(arr, dy, axis=0)

    # Convert to radians
    az_rad = np.radians(360 - azimuth + 90)
    alt_rad = np.radians(altitude)

    slope = np.arctan(np.sqrt(dzdx**2 + dzdy**2))
    aspect = np.arctan2(-dzdy, dzdx)

    hs = np.sin(alt_rad) * np.cos(slope) + \
         np.cos(alt_rad) * np.sin(slope) * np.cos(az_rad - aspect)

    # Scale to 0-255
    hs = np.clip(hs * 255, 0, 255)
    # Preserve NaN
    hs[np.isnan(arr)] = np.nan
    return hs


# ═══════════════════════════════════════════════════════════════
# Main viewer functions
# ═══════════════════════════════════════════════════════════════

def iv(
    a,
    ax=None,
    clim=None,
    clim_perc=(2, 98),
    cmap="inferno",
    label=None,
    title=None,
    da=None,
    res=None,
    show_hillshade=False,
    scalebar=True,
    cbar=True,
):
    """
    Quick image viewer with standardized display settings.

    Parameters
    ----------
    a : xr.DataArray, np.ndarray, or np.ma.MaskedArray
        Array to display
    ax : matplotlib.axes.Axes, optional
        Existing axes (creates new figure if None)
    clim : tuple of float, optional
        (vmin, vmax) color limits
    clim_perc : tuple of float
        Percentile stretch if clim not provided
    cmap : str
        Colormap name
    label : str, optional
        Colorbar label
    title : str, optional
        Axes title
    da : xr.DataArray, optional
        DataArray with spatial metadata (used for scalebar/hillshade if `a` is raw array)
    res : float, optional
        Pixel resolution in meters (for scalebar; auto-detected from da if not provided)
    show_hillshade : bool
        Overlay data on hillshade background
    scalebar : bool
        Add scalebar

    Returns
    -------
    matplotlib.axes.Axes
    """
    if ax is None:
        f, ax = plt.subplots()
    ax.set_aspect("equal")

    # If a is a DataArray, extract metadata
    if isinstance(a, xr.DataArray):
        da = a
        arr = a.values
    elif isinstance(a, np.ma.MaskedArray):
        arr = a.astype(float).filled(np.nan)
    else:
        arr = np.asarray(a, dtype=float)

    # Squeeze band dimension if present
    if arr.ndim == 3 and arr.shape[0] == 1:
        arr = arr[0]

    if clim is None:
        clim = get_clim(arr, clim_perc)
    # Compute geographic extent for imshow
    img_extent = None
    if da is not None:
        left, bottom, right, top = da.rio.bounds()
        img_extent = [left, right, bottom, top]  # imshow expects [xmin, xmax, ymin, ymax]
    cm = cmap_setndv(cmap)
    alpha = 1.0

    # Hillshade background
    if show_hillshade and da is not None:
        hs = hillshade(da)
        hs_cm = cmap_setndv("gray")
        cm.set_bad(alpha=0)
        hs_clim = get_clim(hs, (2, 98))
        ax.imshow(hs, cmap=hs_cm, clim=hs_clim,extent=img_extent, **imshow_kwargs)
        alpha = 0.5

    # Scalebar
    if scalebar:
        if res is None and da is not None:
            # Axes are in map units (extent above), so the scalebar needs metres
            # per map unit, not metres per pixel.
            res = _get_res_meters(da) / ((abs(da.rio.resolution()[0]) + abs(da.rio.resolution()[1])) / 2.0)
        if res is not None:
            sb_loc = best_scalebar_location(arr)
            add_scalebar(ax, res, location=sb_loc)

    # Plot
    imgplot = ax.imshow(arr, cmap=cm, clim=clim, alpha=alpha,extent=img_extent, **imshow_kwargs)

    # Colorbar
    if cbar:
        extend = get_cbar_extend(arr, clim=clim)
        cbar = add_cbar(ax, imgplot, label=label, extend=extend)

    hide_ticks(ax)
    if title is not None:
        ax.set_title(title)
    plt.tight_layout()
    return ax


def iv_fn(fn, full=False, return_da=False, **kwargs):
    """
    Quick view from filename.

    Parameters
    ----------
    fn : str
        Raster filename
    full : bool
        Load at full resolution (default: subsample to maxdim=1024)
    return_da : bool
        Also return the DataArray
    **kwargs
        Passed to iv()

    Returns
    -------
    ax or (ax, da)
    """
    if full:
        da = fn_getda(fn)
    else:
        da = fn_getda_sub(fn)

    ax = iv(da, da=da, **kwargs)

    if return_da:
        return ax, da
    return ax


def iv_da(da, full=False, return_da=False, **kwargs):
    """
    Quick view from an xr.DataArray.

    Parameters
    ----------
    da : xr.DataArray
        Input DataArray with .rio metadata
    full : bool
        If False and array is large, display subsampled version
    return_da : bool
        Also return the (possibly subsampled) DataArray
    **kwargs
        Passed to iv()

    Returns
    -------
    ax or (ax, da)
    """
    if not full:
        # Subsample if large
        ny, nx = da.shape[-2], da.shape[-1]
        maxdim = 1024
        if max(ny, nx) > maxdim:
            scale = max(ny, nx) / maxdim
            new_ny = int(round(ny / scale))
            new_nx = int(round(nx / scale))
            da = da.interp(
                y=np.linspace(da.y.values[0], da.y.values[-1], new_ny),
                x=np.linspace(da.x.values[0], da.x.values[-1], new_nx),
                method="nearest",
            )

    ax = iv(da, da=da, **kwargs)

    if return_da:
        return ax, da
    return ax
