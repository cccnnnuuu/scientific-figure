"""Offline regression tests for geographic input semantics and Unicode paths."""
import json
from pathlib import Path
import tempfile
import unittest

try:
    import netCDF4
    import numpy as np
    import pyproj
    import rasterio
    import shapefile
    from shapely.geometry import Polygon, mapping
    import pandas
    import xarray
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'Install geospatial/requirements.txt to test inputs ({exc.name})')

from .inputs import read_grid, read_boundary


class TestInputs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='分区 inputs ')
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def field(self, filename, **kwargs):
        return read_grid(dict(name='sample', path=filename, **kwargs), self.base, '2010-02', 'mm')

    def nc(self, days=(0, 31, 59)):
        # Memory-backed writes avoid the non-ASCII path limitation in netCDF-C.
        ds = netCDF4.Dataset('memory.nc', 'w', memory=65536)
        for k, values in [('time', days), ('latitude', [32, 31]), ('longitude', [110, 111])]:
            ds.createDimension(k, len(values))
            var = ds.createVariable(k, 'f8', (k,))
            var[:] = values
            if k == 'time':
                var.units = 'days since 2010-01-01'
        var = ds.createVariable('depth', 'f8', ('time', 'latitude', 'longitude'))
        var.units = 'm'
        var[:] = np.arange(12).reshape(3, 2, 2)
        (self.base/'降水.nc').write_bytes(ds.close())

    def test_time_selection_and_units(self):
        self.nc()
        grid = self.field('降水.nc', variable='depth', scale=1000)
        self.assertEqual(grid.dims, ('lat', 'lon'))
        self.assertEqual(grid.attrs['units'], 'mm')
        np.testing.assert_equal(grid.values, [[6000, 7000], [4000, 5000]])
        with self.assertRaisesRegex(ValueError, 'units'):
            self.field('降水.nc')
        with self.assertRaisesRegex(ValueError, 'period'):
            self.field('降水.nc', period='2010-04', scale=1000)
        with self.assertRaisesRegex(ValueError, 'time'):
            self.field('降水.nc', isel={'time': 0}, scale=1000)

    def test_ambiguous_month_requires_explicit_selection(self):
        self.nc((0, 31, 32))
        with self.assertRaisesRegex(ValueError, 'found 2'):
            self.field('降水.nc', scale=1000)
        grid = self.field('降水.nc', scale=1000, sel={'time': '2010-02-02'})
        self.assertEqual(grid[1, 0].item(), 8000)

    def test_sparse_csv_clipping_cache(self):
        path = self.base/'cells.csv'
        csv = ('month,product,row,col,lon,lat,valid,test_mm\n'
               '2010-01,a,0,0,5,9,1,10\n'
               '2010-02,b,0,0,5,9,1,11\n'
               '2010-02,a,0,0,5,9,1,12\n'
               '2010-02,a,1,1,7,7,0,0\n')
        path.write_text(csv, encoding='utf-8-sig')
        opts = dict(product='a', shape=[2, 3], transform=[4, 2, 0, 10, 0, -2], variable='test_mm')
        grid = self.field(path, **opts)
        self.assertEqual(grid.count().item(), 1)
        self.assertEqual(grid.sel(lat=9, lon=5).item(), 12)
        self.assertEqual(grid.lon[-1].item(), 9)
        path.write_text(csv.replace('5,9,1,12', '5,8,1,12'), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'transform'):
            self.field(path, **opts)

    def test_csv_checks(self):
        path = self.base/'table.csv'
        path.write_text('lat,lon,value\n10,70,2\n11,71,-99\n', encoding='utf8')
        self.assertEqual(self.field(path, nodata=-99).count().item(), 1)
        for rows, reason in [('10,70,2\n10,70,4', 'Duplicate'), ('10,-179,1\n11,179,4', 'Antimeridian'),
                             ('10,70,2\n11,71,1\n13,72,4', 'regularly')]:
            path.write_text('lat,lon,value\n' + rows, encoding='utf8')
            with self.assertRaisesRegex(ValueError, reason):
                self.field(path)

    def test_tiff_crs_and_mask(self):
        path = self.base/'温度.tif'
        for crs in (None, 'EPSG:3857', 'EPSG:4326'):
            with rasterio.open(path, 'w', driver='GTiff', width=2, height=2, count=1, dtype='int16',
                               nodata=-99, crs=crs, transform=rasterio.transform.from_origin(1, 3, 1, 1)) as ds:
                ds.write(np.array([[1, 2], [3, -99]], dtype='int16'), 1)
            if crs != 'EPSG:4326':
                with self.assertRaisesRegex(ValueError, 'WGS84'):
                    self.field(path)
            else:
                grid = self.field(path)
                np.testing.assert_equal(grid.values, [[3, np.nan], [1, 2]])
                self.assertEqual(grid.lat[0].item(), 1.5)

    def test_shp_projection_and_hole(self):
        path = self.base/'area.shp'
        with shapefile.Writer(str(path)) as writer:
            writer.field('ID', 'N')
            writer.poly([[(0, 0), (0, 400), (400, 400), (400, 0), (0, 0)],
                         [(100, 100), (200, 100), (200, 200), (100, 200), (100, 100)]])
            writer.record(1)
            writer.poly([[(500, 0), (500, 100), (600, 100), (600, 0), (500, 0)]])
            writer.record(2)
        with self.assertRaisesRegex(ValueError, '.prj'):
            read_boundary(path)
        path.with_suffix('.prj').write_text(pyproj.CRS(3857).to_wkt(), encoding='utf8')
        geom = read_boundary(path)
        self.assertLess(geom.bounds[2], .01)
        self.assertEqual(len(geom.geoms), 2)
        self.assertEqual(sum(len(p.interiors) for p in geom.geoms), 1)

    def test_union_and_invalid_geojson(self):
        path = self.base/'outline.geojson'
        polygons = [Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
                    Polygon([(1, 0), (2, 0), (2, 1), (1, 1)])]
        path.write_text(json.dumps(dict(type='FeatureCollection', features=[
            dict(type='Feature', geometry=mapping(p)) for p in polygons])), encoding='utf8')
        self.assertAlmostEqual(read_boundary(path).area, 2)
        path.write_text(json.dumps(mapping(Polygon([(0, 0), (1, 1), (0, 1), (1, 0)]))), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'valid'):
            read_boundary(path)
