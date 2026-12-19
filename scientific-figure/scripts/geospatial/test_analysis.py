"""Run from scripts via python -m unittest geospatial.test_analysis."""
import csv
import importlib.util
from pathlib import Path
import tempfile
import unittest

_deps = ("shapely", "pyproj", "numpy", "xarray", "cartopy", "matplotlib", "mplotutils")
_available = all(importlib.util.find_spec(name) for name in _deps)
if _available:
    import numpy as np
    import pyproj
    import shapely as sh
    import xarray as xr

    from geospatial.analysis import analyse, write_marginals


def grid(values, x=0, y=0, spacing=1.):
    a = np.asarray(values)
    ny, nx = a.shape
    return xr.DataArray(a, dims=("lat", "lon"),
                        coords={"lon": x+(np.arange(nx)+.5)*spacing,
                                "lat": y+(np.arange(ny)+.5)*spacing},
                        name="rain", attrs={"units": "mm"})


def rect_area(left, bottom, right, top):
    geod = pyproj.Geod(ellps="WGS84")
    return abs(geod.polygon_area_perimeter([left, right, right, left],
                                           [bottom, bottom, top, top])[0])


@unittest.skipUnless(_available, "Optional geographical dependencies are not installed.")
class AnalysisTests(unittest.TestCase):
    def test_partial_cell_area_masks_and_statistics(self):
        # The top-left value is missing, the last row and column are outside.
        field = grid([[1, 5, 99], [np.nan, 7, 99], [99, 99, 99]], y=60.)
        region = sh.box(.25, 60., 2., 62.)
        result = analyse(field, region)
        self.assertEqual(result["field"].shape, (2, 2))
        self.assertEqual(field.shape, (3, 3))
        weights = np.array([[rect_area(a, y, b, y+1) for a, b in ((.25, 1), (1, 2))]
                            for y in (60., 61.)])
        np.testing.assert_allclose(result["weights"], weights)
        self.assertTrue(result["weights"].lat.identical(result["field"].lat))
        d = result["detail"]
        self.assertEqual((d["valid_cells"], d["missing_cells"]), (3, 1))
        self.assertAlmostEqual(d["coverage_percent"], (1.-weights[1, 0]/weights.sum())*100)
        expected = np.average([1, 5, 7], weights=weights.ravel()[[0, 1, 3]])
        self.assertAlmostEqual(expected, d["mean"])
        meridional = result["profiles"]["lon"]
        np.testing.assert_allclose(meridional.center, [1, np.average([5, 7], weights=weights[:, 1])])
        zonal = result["profiles"]["lat"]
        mean = np.average([1, 5], weights=weights[0])
        sd = np.average((np.array([1, 5])-mean)**2, weights=weights[0])**.5
        np.testing.assert_allclose(zonal.center, [mean, 7])
        np.testing.assert_allclose(zonal.upper, [mean+sd, 7])

    def test_multiple_polygons_hole_and_south_first_ids(self):
        # Exterior and hole deliberately have the same winding.
        hole = sh.box(.2, .2, .8, .8)
        first = sh.Polygon(sh.box(0, 0, 1, 1).exterior, [hole.exterior])
        other = sh.box(3.1, 2.1, 3.9, 2.9)
        region = sh.MultiPolygon([first, other])
        result = analyse(grid(np.arange(12).reshape(3, 4)), region)
        np.testing.assert_array_equal(result["ids"], [0, 11])
        self.assertTrue(result["polygons"][0].equals(first))
        self.assertTrue(result["polygons"][1].equals(other))
        self.assertTrue(sh.union_all(result["polygons"]).equals(region))
        self.assertAlmostEqual(result["weights"].values[0, 0]/1e6,
                               (rect_area(0, 0, 1, 1)-rect_area(.2, .2, .8, .8))/1e6)
        np.testing.assert_array_equal(np.flatnonzero(np.isfinite(result["field"].values)), [0, 11])
        self.assertEqual(result["detail"]["coverage_percent"], 100.)
        self.assertEqual(result["detail"]["missing_cells"], 0)
        self.assertTrue(np.isnan(result["profiles"]["lat"].center[1]))
        self.assertEqual(result["profiles"]["lat"].center[-1], 11)

    def test_single_narrow_edge_and_empty_band_export(self):
        field = grid(np.arange(20).reshape(4, 5), x=-.5, y=-.4, spacing=.1)
        result = analyse(field, sh.box(-.1, -.1, -.02, -.02))
        self.assertEqual(result["field"].shape, (2, 2))
        self.assertEqual(result["detail"]["mean"], 19)
        self.assertEqual(result["detail"]["valid_cells"], 1)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"bands.csv"
            write_marginals([result], path, period="2016-03")
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 4)
        self.assertEqual({r["axis"] for r in rows}, {"lon", "lat"})
        self.assertEqual(rows[0]["weighted_mean"], "")
        self.assertEqual(rows[0]["n_obs"], "0")
        self.assertEqual(rows[1]["unit"], "mm")
        self.assertEqual(float(rows[1]["weighted_mean"]), 19.)

    def test_missing_regions_and_incomplete_extent(self):
        source = grid([[np.nan, 7], [np.inf, 1]])
        with self.assertRaisesRegex(ValueError, "No valid"):
            analyse(source, sh.box(0, 0, 1, 2))
        with self.assertRaisesRegex(ValueError, "cover"):
            analyse(source, sh.box(-.3, 0, 1, 2))
        with self.assertRaisesRegex(ValueError, "WGS84"):
            analyse(source, sh.Polygon())
        with self.assertRaisesRegex(ValueError, "increasing"):
            analyse(source.isel(lat=[1, 0]), sh.box(0, 0, 2, 2))

    def test_no_data_changes_only_valid_support(self):
        plain = sh.box(0, 0, 2, 2)
        a = analyse(grid([[1, 2], [3, 4]]), plain)
        b = analyse(grid([[1, np.nan], [3, 4]]), plain)
        np.testing.assert_array_equal(a["ids"], b["ids"])
        xr.testing.assert_identical(a["weights"], b["weights"])
        self.assertLess(b["detail"]["coverage_percent"], 100)
        self.assertEqual(a["detail"]["coverage_percent"], 100)
        self.assertGreater(a["detail"]["valid_area_km2"], b["detail"]["valid_area_km2"])


if __name__ == "__main__":
    unittest.main()
