#! /usr/bin/env python
"""
plotting — diagnostic figures for geolocation_assessment match points.

  error_report : KARIOS-style circular error plot (dx/dy scatter coloured by
                 point density, CE90 circle, dx/dy histograms, statistics box)
  map_view     : reference | source images, and the matches coloured by radial
                 offset and by per-match metric or quality, drawn over the reference image

dx, dy are source minus reference in map units (metres for projected CRS), or
in pixels (column, row; row positive down) for Level-1B scenes without a CRS.
"""

import os
from typing import Optional, Tuple

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap
from mpl_toolkits.axes_grid1.inset_locator import inset_axes
from scipy.interpolate import interpn
from scipy.stats import gaussian_kde

from . import pltlib
from .iotool import fn_getda_sub


# ═══════════════════════════════════════════════════════════════
# Statistics
# ═══════════════════════════════════════════════════════════════

def nmad(x):
    return 1.4826 * np.median(np.abs(x - np.median(x)))


def compute_ce90(dx, dy):
    radial = np.sqrt(dx**2 + dy**2)
    return np.percentile(radial, 90)


def _rmse(mean, std):
    return np.sqrt(mean * mean + std * std)


# ═══════════════════════════════════════════════════════════════
# Error report
# ═══════════════════════════════════════════════════════════════

def _hist_vector(axes: Axes, vect, v_max, orientation="vertical"):
    """
    Histogram with sqrt-rule bins + KDE overlay that follows
    the actual data shape within the visible range.
    """
    visible = vect[(vect >= -v_max) & (vect <= v_max)]

    hist, bins = np.histogram(visible, bins="sqrt", range=(-v_max, v_max))

    axes.hist(bins[:-1], bins, weights=hist, orientation=orientation,
              edgecolor="grey", color="grey", label="Count", alpha=0.4)

    # KDE curve — always follows the histogram shape
    npixtotal = np.sum(hist)
    bin_width = bins[1] - bins[0]
    mu = np.mean(visible)
    sigma = np.std(visible)

    kde = gaussian_kde(visible)
    x_val = np.linspace(-v_max, v_max, 300)
    y_val = kde(x_val) * npixtotal * bin_width

    if orientation == "horizontal":
        x_val, y_val = y_val, x_val

    axes.plot(x_val, y_val, linewidth=1.5,
              label=f"Normal (mean={mu:.2f}, sigma={sigma:.2f})")

    axes.grid()
    axes.legend(fontsize=7)


def error_report(gdf, out_fn: str, title: str = "", cmap: str = "inferno",
                 figsize_scale: float = 8, plot_limit: Optional[float] = None,
                 nbins_density: int = 50, pixel_units: bool = False) -> float:
    """
    KARIOS-style CircularErrorPlot layout:
        3×2 GridSpec
        row 0: header (spans both cols)
        row 1: dx_hist | text_box
        row 2: scatter | dy_hist
    Colorbar via inset_axes anchored to scatter (left side).

    Parameters
    ----------
    gdf : GeoDataFrame with 'dx' and 'dy' columns
    out_fn : output figure filename
    title : header text
    cmap : colormap for scatter density
    figsize_scale : base figure size scaling factor
    plot_limit : symmetric axis limit for scatter and histograms; defaults to 2 * CE90
    nbins_density : bins for the 2D density estimate
    pixel_units : dx/dy are column/row offsets in pixels (Level-1B), not metres E/N

    Returns
    -------
    float
        CE90
    """
    dx = gdf["dx"].values
    dy = gdf["dy"].values
    n = len(dx)
    if pixel_units:
        u, x_name, y_name = "px", "Column displacement (pixel)", "Row displacement (pixel, down)"
    else:
        u, x_name, y_name = "m", "Easting displacement (meter)", "Northing displacement (meter)"

    med_dx, med_dy = np.median(dx), np.median(dy)
    nmad_dx, nmad_dy = nmad(dx), nmad(dy)
    mean_dx, mean_dy = np.mean(dx), np.mean(dy)
    std_dx, std_dy = np.std(dx), np.std(dy)
    rmse_dx = _rmse(mean_dx, std_dx)
    rmse_dy = _rmse(mean_dy, std_dy)
    rmse_global = _rmse(rmse_dx, rmse_dy)
    ce90 = compute_ce90(dx, dy)
    ce95 = np.percentile(np.sqrt(dx**2 + dy**2), 95)

    if plot_limit is None:
        plot_limit = 2 * ce90

    fig = plt.figure(figsize=(figsize_scale * 5 / 3, figsize_scale * 1.2))
    grid = fig.add_gridspec(3, 2, width_ratios=(4, 4), height_ratios=(0.3, 3, 3),
                            left=0.20, right=0.95, bottom=0.05, top=0.93,
                            wspace=0.15, hspace=0.25)

    ax_header  = fig.add_subplot(grid[0, :])
    ax_col     = fig.add_subplot(grid[1, 0])
    ax_text    = fig.add_subplot(grid[1, 1])
    ax_scatter = fig.add_subplot(grid[2, 0], sharex=ax_col)
    ax_row     = fig.add_subplot(grid[2, 1], sharey=ax_scatter)

    ax_col.tick_params(axis="x", labelbottom=False)
    ax_row.tick_params(axis="y", labelleft=False)

    ax_header.axis("off")
    ax_header.text(0.5, 0.5, title, ha="center", va="center", fontsize=12,
                   transform=ax_header.transAxes)

    # Density computed within the visible window only
    vis_mask = ((dx >= -plot_limit) & (dx <= plot_limit) &
                (dy >= -plot_limit) & (dy <= plot_limit))
    dx_vis = dx[vis_mask]
    dy_vis = dy[vis_mask]

    data, x_e, y_e = np.histogram2d(dx_vis, dy_vis, bins=nbins_density,
                                    range=[[-plot_limit, plot_limit], [-plot_limit, plot_limit]])
    z = interpn((0.5 * (x_e[1:] + x_e[:-1]), 0.5 * (y_e[1:] + y_e[:-1])), data,
                np.vstack([dx_vis, dy_vis]).T, method="splinef2d", bounds_error=False)

    # Densest points plot on top
    idx = z.argsort()
    scatter_plot = ax_scatter.scatter(dx_vis[idx], dy_vis[idx], c=z[idx], cmap=cmap, s=5)

    theta = np.linspace(0, 2 * np.pi, 200)
    ax_scatter.plot(ce90 * np.cos(theta), ce90 * np.sin(theta), "-", linewidth=1.5)

    ax_scatter.set_xlabel(x_name)
    ax_scatter.set_ylabel(y_name)
    ax_scatter.set_xlim([-plot_limit, plot_limit])
    ax_scatter.set_ylim([-plot_limit, plot_limit])
    ax_scatter.grid()
    ax_scatter.set_title("Circular Error Plot @ 90 percentile", fontsize=11)

    cax = inset_axes(ax_scatter, width="3%", height="100%", loc="upper left",
                     bbox_to_anchor=(-0.2, 0, 1, 1), bbox_transform=ax_scatter.transAxes,
                     borderpad=0)
    fig.colorbar(scatter_plot, cax=cax, ticklocation="left",
                 label="Match point density (count per bin)")

    _hist_vector(ax_col, dx, v_max=plot_limit, orientation="vertical")
    _hist_vector(ax_row, dy, v_max=plot_limit, orientation="horizontal")

    ax_text.axis("off")
    d = 3 if pixel_units else 2
    text_list = [
        f"Total Number of Match Points : {n}",
        "",
        f"{x_name}:",
        f"  Min : {np.min(dx):.{d}f} {u}",
        f"  Max : {np.max(dx):.{d}f} {u}",
        f"  Mean : {mean_dx:.{d}f} {u}",
        f"  Sigma : {std_dx:.{d}f} {u}",
        f"  RMSE : {rmse_dx:.{d}f} {u}",
        "",
        f"{y_name}:",
        f"  Min : {np.min(dy):.{d}f} {u}",
        f"  Max : {np.max(dy):.{d}f} {u}",
        f"  Mean : {mean_dy:.{d}f} {u}",
        f"  Sigma : {std_dy:.{d}f} {u}",
        f"  RMSE : {rmse_dy:.{d}f} {u}",
        "",
        f"Global RMSE : {rmse_global:.{d}f} {u}",
        f"CE @90 the percentile : {ce90:.{d}f} {u}",
        f"CE @95 the percentile : {ce95:.{d}f} {u}",
        "",
        "Median / NMAD:",
        f"  {'col' if pixel_units else 'E-W'} (dx): {med_dx:.3f} ± {nmad_dx:.3f} {u}",
        f"  {'row' if pixel_units else 'N-S'} (dy): {med_dy:.3f} ± {nmad_dy:.3f} {u}",
    ]
    ax_text.text(x=0, y=1, s="\n".join(text_list), transform=ax_text.transAxes,
                 fontsize=10, family="monospace", va="top", ha="left")

    fig.savefig(out_fn, dpi=150)
    plt.close(fig)
    return ce90


# ═══════════════════════════════════════════════════════════════
# Map view
# ═══════════════════════════════════════════════════════════════

# sparse_disp --metric: label, colormap. Black is always a weak match, pale copper a strong one.
METRICS = {
    "cramer_rao": ("cramer_rao (small = good)", "copper_r"),
    "parabola_curvature": ("parabola_curvature (small = good)", "copper_r"),
    "peak_ratio": ("peak_ratio (small = good)", "copper_r"),
    "snr": ("snr (large = good)", "copper"),
}


def match_quality(gdf, lr_disp_diff_fn: Optional[str] = None, metric: Optional[str] = None):
    """
    Per-match values for the last panel of map_view(), mode dependent.

    Returns (values, cmap, label, clim), or None when nothing informative exists.
      sparse_disp: 'metric' column if `metric` names the sparse_disp --metric it holds,
                   otherwise the 'quality' column, the correlation peak (large = good)
      dense_disp : left-right disparity difference (px, small = good) sampled from
                   the parallel_stereo L-R-disp-diff raster at each match
      otherwise  : 'sigma' column if present, as written by image_align (meaning depends on the mode)
    """
    if metric is not None and "metric" in gdf:
        vals = gdf["metric"].values
        label, cmap = METRICS[metric]
        return vals, cmap, f"Match metric: {label}", pltlib.get_clim(vals, (2, 98))
    if "quality" in gdf:
        return gdf["quality"].values, "viridis", "Correlation peak (quality, large = good)", (0, 1)
    if lr_disp_diff_fn and os.path.exists(lr_disp_diff_fn):
        import rasterio
        with rasterio.open(lr_disp_diff_fn) as src:
            arr = src.read(1).astype(float)
            if src.nodata is not None:
                arr[arr == src.nodata] = np.nan
        rows = np.clip(np.round(gdf["ref_row"].values).astype(int), 0, arr.shape[0] - 1)
        cols = np.clip(np.round(gdf["ref_col"].values).astype(int), 0, arr.shape[1] - 1)
        return arr[rows, cols], "copper_r", "L-R disparity difference (px, small = good)", (0, 1)
    if "sigma" in gdf:
        vals = gdf["sigma"].values
        return vals, "copper_r", "sigma column (image_align)", pltlib.get_clim(vals, (2, 98))
    return None


def _read_sub_pixels(fn: str, maxdim: int = 1500):
    """Subsampled band as a float array (nodata -> NaN) and the subsampling factor."""
    import rasterio
    with rasterio.open(fn) as src:
        scale = max(1.0, max(src.width, src.height) / maxdim)
        shape = (int(round(src.height / scale)), int(round(src.width / scale)))
        arr = src.read(1, out_shape=shape).astype(float)
        if src.nodata is not None:
            arr[arr == src.nodata] = np.nan
    return arr, src.width / shape[1]


# Grey levels (0 = black, 1 = white) of the basemap under the match points: a narrow
# middle range, so that both ends of the points' colormaps stand out from it.
BASEMAP_GREY = (0.35, 0.65)
RADIAL_CMAP = "YlOrRd"  # radial offset: pale yellow = small, dark red = large


def _basemap_cmap():
    """Grey colormap limited to BASEMAP_GREY, with nodata in white."""
    cmap = LinearSegmentedColormap.from_list("basemap", [str(g) for g in BASEMAP_GREY])
    cmap.set_bad("white", alpha=1)
    return cmap


def _points(ax, bg, gdf, values, cmap, label, clim, title, xy_scale=None):
    """
    Reference image in grey with the matches coloured by `values` on top.
    xy_scale: None for map coordinates; the subsampling factor for pixel-space images.
    """
    pltlib.iv(bg, ax=ax, cmap="gray", cbar=False, title=title)
    ax.images[-1].set_cmap(_basemap_cmap())
    order = np.argsort(np.nan_to_num(values, nan=-np.inf))  # largest values drawn last
    if cmap in ("viridis", "copper"):  # large = good: draw the worst (smallest) last
        order = order[::-1]
    x, y = gdf["ref_x"].values, gdf["ref_y"].values
    if xy_scale is not None:
        # pixel centres of the subsampled image
        x, y = gdf["ref_col"].values / xy_scale - 0.5, gdf["ref_row"].values / xy_scale - 0.5
    sc = ax.scatter(x[order], y[order], c=values[order],
                    cmap=cmap, vmin=clim[0], vmax=clim[1], s=3 if len(gdf) > 8000 else 5,
                    linewidths=0)
    pltlib.add_cbar(ax, sc, label=label, arr=values, clim=clim,
                    extend=pltlib.get_cbar_extend(values, clim=clim))


def map_view(ref_fn: str, src_fn: str, gdf, out_fn: str, title: str = "",
             quality=None, radial_clim: Optional[Tuple[float, float]] = None,
             clim_label: str = "", ref_name: str = "Reference", src_name: str = "Source",
             pixel_units: bool = False) -> None:
    """
    Four-panel map view: reference image, source image, matches coloured by radial
    offset, and matches coloured by quality (from match_quality()).

    radial_clim fixes the radial-offset colour stretch (use the same value across a
    batch to compare figures); by default it is the 2-98 percentile of this figure.
    pixel_units draws Level-1B images in pixel space (no CRS, no scalebar).
    """
    xy_scale = None
    if pixel_units:
        ref, xy_scale = _read_sub_pixels(ref_fn)
        src, _ = _read_sub_pixels(src_fn)
    else:
        ref = fn_getda_sub(ref_fn, maxdim=1500)
        src = fn_getda_sub(src_fn, maxdim=1500)
    unit = "px" if pixel_units else "m"
    radial = np.hypot(gdf["dx"].values, gdf["dy"].values)
    if radial_clim is None:
        radial_clim, clim_label = pltlib.get_clim(radial, (2, 98)), "2–98 % of this figure"

    fig, axes = plt.subplots(2, 2, figsize=(16, 13 * ref.shape[0] / ref.shape[1] + 1.5))
    pltlib.iv(ref, ax=axes[0, 0], cmap="gray", label="DN", title=ref_name)
    pltlib.iv(src, ax=axes[0, 1], cmap="gray", label="DN", title=src_name)
    _points(axes[1, 0], ref, gdf, radial, RADIAL_CMAP, f"Radial offset ({unit})\nstretch: {clim_label}",
            radial_clim, f"Radial offset, n = {len(gdf)}", xy_scale)
    if quality is not None:
        values, cmap, label, clim = quality
        _points(axes[1, 1], ref, gdf, values, cmap, label, clim,
                f"{'Match metric' if label.startswith('Match metric') else 'Match quality'}, "
                f"median = {np.nanmedian(values):.3g}", xy_scale)
    else:
        axes[1, 1].axis("off")
        axes[1, 1].text(0.5, 0.5, "No per-match quality available", ha="center", va="center",
                        transform=axes[1, 1].transAxes)
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(out_fn, dpi=130)
    plt.close(fig)
