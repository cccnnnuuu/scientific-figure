"""Make a fictional basin and two resolutions of a synthetic water storage field.

Build local test inputs with --out <empty directory>, or use geomap.py --demo.
"""
import argparse
import json
from pathlib import Path

from netCDF4 import Dataset
import numpy as np
from pyproj import CRS
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Polygon, mapping
from shapely.geometry.polygon import orient


WEST, SOUTH = 146, 22


def _shore(points, roughness):
    """Interpolate a closed contour and add fine-scale variation along its normal."""
    p = np.asarray(points, dtype=float)
    a, c, d = (np.roll(p, shift, axis=0) for shift in (1, -1, -2))
    t = np.arange(15)[None, :, None] / 15
    curve = (p[:, None] + 0.5 * (
        (c - a)[:, None] * t + (2*a - 5*p + 4*c - d)[:, None] * t**2
        + (3*p - a - 3*c + d)[:, None] * t**3)).reshape(-1, 2)
    delta = np.roll(curve, -1, axis=0) - np.roll(curve, 1, axis=0)
    normal = delta[:, ::-1] * [-1, 1] / np.linalg.norm(delta, axis=1, keepdims=True)
    phase = np.arange(len(curve)) * 2 * np.pi / len(curve)
    relief = np.sin(31*phase) + .55*np.sin(59*phase + .6) + .32*np.sin(107*phase)
    return np.round(curve + roughness * relief[:, None] * normal + [WEST, SOUTH], 7)


def _basin():
    rim = _shore([
        (.38, 2.23), (.71, 1.90), (.68, 1.41), (1.13, 1.08),
        (1.42, .51), (1.92, .35), (2.23, .64), (2.87, .70),
        (3.16, 1.12), (3.88, 1.23), (4.20, 1.98), (4.71, 2.23),
        (4.83, 2.85), (5.33, 3.18), (5.65, 3.95), (5.34, 4.37),
        (5.49, 4.88), (4.91, 5.29), (4.71, 5.66), (4.04, 5.49),
        (3.73, 5.04), (3.18, 5.19), (2.90, 4.79), (2.11, 4.60),
        (1.93, 4.11), (1.36, 4.01), (1.18, 3.57), (.67, 3.19),
        (.85, 2.79), (.49, 2.62)], .032)
    lake = _shore([(2.55, 3.07), (2.88, 3.17), (3.09, 3.42), (3.22, 3.32),
                   (3.11, 3.05), (2.93, 2.97), (2.67, 2.81)], .009)
    basin = orient(Polygon(rim, [lake]), sign=1)
    if not basin.is_valid:
        raise ValueError("Invalid synthetic basin")
    return {"type": "Feature", "properties": {"name": "Synthetic basin"},
            "geometry": mapping(basin)}


def _fields():
    # The source cells run from south to north. Only the TIFF needs row reversal.
    grid = (np.arange(120) + .5) * .05
    x, y = np.meshgrid(grid, grid)
    u = x + .19*np.sin(2.1*y) + .065*np.sin(6*y + x)
    v = y + .22*np.sin(2.8*x) + .05*np.cos(8*x - y)
    wet = np.exp(-((u-4.47)**2/1.2 + (v-4.52)**2/1.55))
    dry = np.exp(-((u-1.68)**2/1.15 + (v-1.74)**2/1.78))
    texture = 5*np.sin(5*u - 2*v) + 3*np.sin(6*v + u) + 2*np.cos(12*x + 9*y)
    field = 11*(u + .67*v - 5) + 39*wet - 38*dry + 12*np.cos(2*u + v) + texture
    april = field * np.where(field < 0, -77/field.min(), 77/field.max())
    march = .65*april - 12*np.cos(x - 1.3*y)

    # Aggregate the complete field with spherical cell areas before simulating
    # independent coverage gaps. Both products represent the April time step.
    weights = np.cos(np.deg2rad(SOUTH + y))
    def block_sum(a):
        return a.reshape(24, 5, 24, 5).sum(axis=(1, 3))
    coarse = block_sum(april * weights) / block_sum(weights)
    coarse[7, 14] = -9999
    april[62:66, 25:29] = np.nan
    return grid, np.stack([march, april]).astype("float32"), coarse[::-1].astype("float32")


def create(folder: Path) -> Path:
    """Create a self-contained example and return the path to its map config."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise FileExistsError(f"Choose an empty output directory: {folder}")
    grid, values, coarse = _fields()
    boundary = _basin()
    # Some Windows builds of the NetCDF C library cannot open non-ASCII paths.
    # Create a tiny in-memory NetCDF file and let pathlib handle the destination.
    ds = Dataset("fine.nc", "w", memory=1024, format="NETCDF3_CLASSIC")
    try:
        ds.title = "Synthetic water storage fields"
        ds.crs = "EPSG:4326"
        for dim, name, unit, coords in (
            ("time", "time", "days since 2022-03-01", [0., 31.]),
            ("lat", "latitude", "degrees_north", SOUTH + grid),
            ("lon", "longitude", "degrees_east", WEST + grid),
        ):
            ds.createDimension(dim, len(coords))
            coord = ds.createVariable(dim, "f8", (dim,))
            coord.standard_name, coord.units = name, unit
            coord[:] = coords
        var = ds.createVariable("twsa", "f4", ("time", "lat", "lon"), fill_value=-9999.)
        var.long_name, var.units = "Synthetic water storage anomaly", "mm"
        var[:] = np.ma.masked_invalid(values)
    finally:
        payload = ds.close()
    (folder/"fine.nc").write_bytes(payload)
    with rasterio.open(folder/"coarse.tif", "w", driver="GTiff", width=24, height=24,
                       count=1, dtype="float32", nodata=-9999, crs=CRS.from_epsg(4326).to_wkt(),
                       transform=from_origin(WEST, SOUTH + 6, .25, .25)) as dst:
        dst.write(coarse, 1)
        dst.set_band_unit(1, "mm")
        dst.update_tags(period="2022-04", source="Synthetic water storage field")
    (folder/"basin.geojson").write_text(json.dumps(boundary) + "\n", encoding="utf8")
    config = {"title": "Water storage anomaly (synthetic)", "variable": "TWSA",
              "unit": "mm", "period": "2022-04", "boundary": "basin.geojson",
              "language": "en", "synthetic": True,
              "layers": [{"name": "Coarse grid", "path": "coarse.tif", "period": "2022-04"},
                         {"name": "Fine grid", "path": "fine.nc", "variable": "twsa"}],
              "levels": list(range(-80, 81, 20)), "palette": "BrBG"}
    target = folder/"map.json"
    target.write_text(json.dumps(config, indent=2) + "\n", encoding="utf8")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    print(create(parser.parse_args().out))
