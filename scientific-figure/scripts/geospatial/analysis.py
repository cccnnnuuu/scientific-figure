"""Exact grid/polygon intersections and native-grid WGS84 marginal statistics."""
import csv
from pathlib import Path

import numpy as np
import pyproj
import shapely as sh
import xarray as xr

from ._vendor import plot_function as pf

_GEOD = pyproj.Geod(ellps="WGS84")
_GRID = 1.e-12  # degrees; merge binary rounding at coincident boundaries


def area(geometry):
    """Geodesic m², including holes even when ring winding is inconsistent."""
    if geometry.is_empty:
        return 0.
    if geometry.geom_type == "Polygon":
        def ring_area(ring):
            return abs(_GEOD.polygon_area_perimeter(*ring.xy)[0])
        return ring_area(geometry.exterior) - sum(map(ring_area, geometry.interiors))
    return sum(area(g) for g in getattr(geometry, "geoms", ()))


def _crop_axis(coord, low, high, limit):
    """Crop using cell edges, retaining at least two centers for cartographic axes."""
    x = np.asarray(coord, dtype=float)
    if x.ndim != 1 or x.size < 2 or not np.isfinite(x).all():
        raise ValueError(f"Need at least two finite {coord.name} centers.")
    step = (x[-1] - x[0]) / (len(x)-1)
    if (step <= 0 or np.any(np.diff(x) <= 0)
            or not np.allclose(np.diff(x), step, rtol=1.e-4, atol=1.e-8)):
        raise ValueError(f"Expected increasing, regularly spaced {coord.name}.")
    edges = np.r_[x[0]-step/2, (x[:-1]+x[1:])/2, x[-1]+step/2]
    edges = np.clip(edges, -limit, limit).round(12)
    if (x[0] < -limit or x[-1] > limit or low < edges[0]-_GRID or
            high > edges[-1]+_GRID or not np.all(np.diff(edges) > 0)):
        raise ValueError(f"Grid must cover the complete boundary on {coord.name}.")
    start = np.clip(edges.searchsorted(round(low, 12), side="right")-1, 0, x.size-2)
    stop = max(edges.searchsorted(round(high, 12)), start+2)
    return slice(start, stop), edges[start:stop+1], float(step)


def _intersections(plain, x, y):
    """Keep native cells inside the region. Only intersect the boundary cells."""
    nx = len(x)-1
    areas = np.zeros((len(y)-1, nx), dtype=float)
    # A complete cell's WGS84 area depends on latitude, not longitude.
    dx = (x[-1]-x[0])/nx
    uniform = np.allclose(np.diff(x), dx, atol=2*_GRID, rtol=1e-10)
    full = np.array([_GEOD.polygon_area_perimeter(
        [0., dx, dx, 0.], [a, a, b, b])[0] for a, b in zip(y, y[1:])])
    sh.prepare(plain)
    ids, pieces = [], []
    block = 16384
    for start in range(0, areas.size, block):
        idx = np.arange(start, min(areas.size, start+block))
        row, col = np.divmod(idx, nx)
        cells = sh.box(x[col], y[row], x[col+1], y[row+1])
        hit = sh.intersects(plain, cells)
        if not hit.any():
            continue
        idx, cells = idx[hit], cells[hit]
        inside = sh.covers(plain, cells)
        cells[~inside] = sh.intersection(plain, cells[~inside], grid_size=_GRID)
        positive = sh.area(cells) > 0
        idx, cells, inside = idx[positive], cells[positive], inside[positive]
        if not idx.size:
            continue
        if not uniform:
            inside[:] = False
        areas.flat[idx[inside]] = full[idx[inside] // nx]
        areas.flat[idx[~inside]] = [area(g) for g in cells[~inside]]
        ids.append(idx)
        pieces.append(cells)
    if not ids:
        raise ValueError("No positive-area intersection between the grid and the region.")
    ids, pieces = np.concatenate(ids), np.concatenate(pieces)
    if not np.isclose(sh.area(pieces).sum(), plain.area, rtol=1e-8, atol=_GRID):
        raise ValueError("Clipped cells do not tile the complete study region.")
    if not np.all(np.isfinite(areas)) or np.any(areas.flat[ids] <= 0):
        raise ValueError("Invalid WGS84 overlap area. Check boundary precision and extent.")
    return ids, pieces, areas


def analyse(field, plain):
    """Compute statistics on the native support. ids index field.values.ravel()."""
    if (plain.geom_type not in ("Polygon", "MultiPolygon") or plain.is_empty
            or not plain.is_valid):
        raise ValueError("Expected a valid nonempty WGS84 polygon or multipolygon.")
    if field.dims != ("lat", "lon") or not {"lat", "lon"}.issubset(field.coords):
        raise ValueError("Expected a two-dimensional field with (lat, lon) coordinates.")
    west, south, east, north = plain.bounds
    cols, x, dx = _crop_axis(field.lon, west, east, 180.)
    rows, y, dy = _crop_axis(field.lat, south, north, 90.)
    field = field.isel(lat=rows, lon=cols)
    ids, pieces, a = _intersections(plain, x, y)
    values = np.asarray(field.values, dtype=float)
    valid = (a > 0) & np.isfinite(values)
    if not valid.any():
        raise ValueError(f"No valid observations in the region for {field.name}.")
    field = field.copy(data=np.where(valid, values, np.nan))
    weights = xr.DataArray(a, dims=field.dims, coords={"lat": field.lat, "lon": field.lon},
                           name="overlap_area", attrs={"units": "m2"})
    observed = values[valid]
    total = float(a[valid].sum())
    avg = float(np.average(observed, weights=a[valid]))
    profiles = {}
    for dim in ("lon", "lat"):
        p = pf.spatial_profile(field, coordinate=dim, statistic="mean",
                               weights=weights, spread="std")
        w = p.weight_sum
        restored = float((w*p.center).sum()/w.sum())
        if (not np.isclose(float(w.sum()), total, rtol=1e-10)
                or not np.isclose(restored, avg, rtol=1.e-10, atol=1.e-12*np.abs(observed).max())):
            raise ArithmeticError(f"Weighted {dim} profile failed the regional mean check.")
        profiles[dim] = p
    # Adding vertices at cell edges slightly changes the geodesic interpretation
    # of an edge. Use a single tessellation for both sides of the coverage ratio.
    covered = float(a[a > 0].sum())
    detail = dict(valid_cells=int(valid.sum()), missing_cells=int(ids.size-valid.sum()),
                  coverage_percent=100*(total/covered), mean=avg,
                  min=float(observed.min()), max=float(observed.max()),
                  valid_area_km2=total/1.e6, plain_area_km2=float(area(plain))/1.e6,
                  intersect_area_km2=covered/1.e6, native_dx=dx, native_dy=dy)
    return dict(field=field, weights=weights, profiles=profiles, ids=ids,
                polygons=pieces, detail=detail)


def write_marginals(items, path, period="", unit=""):
    """One row per coordinate. Empty bands have zero area, zero count and blank statistics."""
    with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(["period", "product", "unit", "axis", "degree", "weighted_mean", "sd",
                      "mean_minus_sd", "mean_plus_sd", "n_obs", "effective_area_m2"])
        for item in items:
            field = item["field"]
            for axis, p in item["profiles"].items():
                for pos, val, lo, hi, n, w in zip(p[axis].values, p.center.values,
                                                  p.lower.values, p.upper.values,
                                                  p["count"].values, p.weight_sum.values):
                    row = [val, hi-val, lo, hi] if n else [""]*4
                    out.writerow([period, field.name, unit or field.attrs.get("units", ""),
                                  axis, pos, *row, n, w])
