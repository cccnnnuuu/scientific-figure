"""Local inputs for rectilinear geographic grids. No reprojection of raster values."""
from pathlib import Path
import json
import os
import re

import numpy as np
import pandas as pd
import pyproj
import rasterio
import shapefile
import shapely as sh
from shapely.geometry import shape
import xarray as xr

WGS84 = pyproj.CRS.from_epsg(4326)
TIME_KEYS = ('time', 'valid_time', 'date', 'month')


def _matches(value, period):
    """A monthly request may match a dated observation, never the reverse."""
    stamp = str(value).strip()
    if re.fullmatch(r'\d{4}(?:-\d{2}){0,2}', period):
        return stamp == period or stamp.startswith((period + '-', period + 'T', period + ' '))
    return stamp == period


def _centers(affine, height, width):
    if len(affine) != 6:
        raise ValueError('transform requires six GDAL coefficients')
    x, dx, rx, y, ry, dy = map(float, affine)
    if rx or ry or not dx or not dy:
        raise ValueError('Require an unrotated grid with nonzero pixel sizes')
    return y + dy * (np.arange(height) + .5), x + dx * (np.arange(width) + .5)


def _tiff(path, cfg, period):
    with rasterio.open(path) as ds:
        if not ds.crs or not pyproj.CRS(ds.crs.to_wkt()).equals(WGS84, ignore_axis_order=True):
            raise ValueError('GeoTIFF must declare WGS84 (EPSG:4326). Reproject before plotting.')
        if ds.count != 1 and 'band' not in cfg:
            raise ValueError('Choose a 1-based band for this multiband GeoTIFF')
        b = cfg.get('band', 1)
        if type(b) is not int or b not in ds.indexes:
            raise ValueError(f'Invalid GeoTIFF band {b!r}')
        tags = {k.lower(): v for k, v in {**ds.tags(), **ds.tags(b)}.items()}
        for key in TIME_KEYS + ('period',):
            if period and key in tags and not _matches(tags[key], period):
                raise ValueError(f'GeoTIFF {key} differs from requested period {period}')
        lat, lon = _centers(ds.transform.to_gdal(), ds.height, ds.width)
        values = ds.read(b, masked=True).astype(float).filled(np.nan)
        # User nodata refers to a native stored value, before scale and offset.
        if cfg.get('nodata') is not None:
            values[values == float(cfg['nodata'])] = np.nan
        values = values * ds.scales[b - 1] + ds.offsets[b - 1]
        return lat, lon, values, ds.units[b - 1] or tags.get('units') or tags.get('unit')


def _axis(da, cfg, kind):
    explicit = cfg.get(kind)
    keys = [explicit] if explicit else [
        k for k, coord in da.coords.items()
        if k.lower() in (kind, kind[:3]) or coord.attrs.get('standard_name') == kind
        or coord.attrs.get('units') in (('degrees_east', 'degree_east') if kind == 'longitude'
                                         else ('degrees_north', 'degree_north'))]
    if len(keys) != 1 or keys[0] not in da.coords or da[keys[0]].ndim != 1:
        raise ValueError(f'Choose one 1D {kind} coordinate in degrees')
    coord = da[keys[0]]
    units = str(coord.attrs.get('units', '')).lower()
    if units and not units.startswith('degree'):
        raise ValueError(f'Expected degrees for {kind}, got {units!r}')
    return coord


def _open_netcdf(path):
    try:
        return xr.open_dataset(path, engine='netcdf4')
    except OSError:
        # Some Windows NetCDF runtimes cannot open otherwise accessible CJK paths.
        if os.name != 'nt' or str(path.resolve()).isascii() or not path.is_file():
            raise
        import netCDF4
        ds = netCDF4.Dataset('input.nc', memory=path.read_bytes())
        return xr.open_dataset(xr.backends.NetCDF4DataStore(ds))


def _netcdf(path, cfg, period):
    with _open_netcdf(path) as ds:
        candidates = [k for k, v in ds.data_vars.items() if v.ndim >= 2]
        name = cfg.get('variable') or (candidates[0] if len(candidates) == 1 else None)
        if name not in ds.data_vars:
            raise ValueError(f'Choose a NetCDF variable from {candidates}')
        da = ds[name]
        mapping = da.attrs.get('grid_mapping')
        if mapping and mapping in ds:
            attrs = ds[mapping].attrs
            wkt = attrs.get('crs_wkt') or attrs.get('spatial_ref')
            if attrs.get('grid_mapping_name', 'latitude_longitude') != 'latitude_longitude':
                raise ValueError('Reproject non-geographic NetCDF grids into WGS84 before plotting')
            if wkt and not pyproj.CRS(wkt).equals(WGS84, ignore_axis_order=True):
                raise ValueError('NetCDF coordinate system is not WGS84')
        try:
            da = da.sel(cfg.get('sel', {})).isel(cfg.get('isel', {}))
        except (KeyError, IndexError, ValueError) as exc:
            raise ValueError(f'Invalid NetCDF sel/isel: {exc}') from exc
        if period:
            for attrs in (ds.attrs, da.attrs):
                if 'period' in attrs and not _matches(attrs['period'], period):
                    raise ValueError(f'NetCDF period differs from requested period {period}')
            for key in list(da.coords):
                coord = da[key]
                if not (key.lower() in TIME_KEYS or coord.attrs.get('standard_name') == 'time'
                        or coord.attrs.get('axis') == 'T'):
                    continue
                idx = [i for i, value in enumerate(np.atleast_1d(coord.values)) if _matches(value, period)]
                if coord.ndim > 1 or len(idx) != 1:
                    raise ValueError(f'Expected one {key} for {period}, found {len(idx)}. Check sel/isel.')
                if coord.ndim:
                    da = da.isel({coord.dims[0]: idx[0]})
        lat = _axis(da, cfg, 'latitude')
        lon = _axis(da, cfg, 'longitude')
        dims = (lat.dims[0], lon.dims[0])
        if dims[0] == dims[1]:
            raise ValueError('Latitude and longitude must have distinct grid dimensions')
        other = {d: 0 for d in da.dims if d not in dims}
        if any(da.sizes[d] != 1 for d in other):
            raise ValueError(f'Select one NetCDF record using sel/isel for {list(other)}')
        values = da.isel(other).transpose(*dims).values
        return lat.values, lon.values, values, da.attrs.get('units') or da.attrs.get('unit')


def _csv(path, cfg, period):
    precision = {'float_precision': 'round_trip'} if int(pd.__version__.split('.')[0]) < 3 else {}
    frame = pd.read_csv(path, encoding='utf-8-sig', **precision)
    if 'product' in cfg:
        if 'product' not in frame:
            raise ValueError('Missing CSV column product')
        frame = frame[frame['product'].astype(str) == str(cfg['product'])]
    for key in TIME_KEYS:
        if period and key in frame:
            frame = frame[frame[key].map(lambda v: _matches(v, period))]
    if frame.empty:
        raise ValueError('No CSV rows match the selected product and period')
    for key in ('product', *TIME_KEYS, 'unit', 'units'):
        if key in frame and frame[key].nunique(dropna=False) > 1:
            raise ValueError(f'Multiple {key} values in selected CSV rows')
    units = next((frame[k].iloc[0] for k in ('unit', 'units') if k in frame), None)
    y, x = cfg.get('latitude', 'lat'), cfg.get('longitude', 'lon')
    variable = cfg.get('variable', 'value')
    if any(col not in frame for col in (y, x, variable)):
        raise ValueError(f'Expected CSV columns {y}, {x}, {variable}')
    if frame.duplicated([y, x]).any():
        raise ValueError('Duplicate CSV grid cells')
    if 'valid' in frame:
        if not frame.valid.isin([0, 1, True, False]).all():
            raise ValueError('CSV valid must be 0 or 1')
        frame = frame.copy()
        frame.loc[frame.valid == 0, variable] = np.nan
    if 'shape' in cfg or 'transform' in cfg:
        size = cfg.get('shape')
        if not (isinstance(size, (list, tuple)) and len(size) == 2
                and all(type(n) is int and n > 1 for n in size) and 'transform' in cfg):
            raise ValueError('Sparse CSV requires shape=[rows,cols] and transform')
        lat, lon = _centers(cfg['transform'], *size)
        if not {'row', 'col'} <= set(frame.columns):
            raise ValueError('Sparse CSV requires row, col (zero-based)')
        indices = []
        for key, coord, expected in [('row', lat, y), ('col', lon, x)]:
            v = frame[key].to_numpy(float)
            if not np.isin(v, np.arange(len(coord))).all():
                raise ValueError(f'Invalid CSV {key} index')
            idx = v.astype(int)
            if not np.allclose(coord[idx], frame[expected], atol=1e-7, rtol=0):
                raise ValueError(f'CSV {expected} disagrees with transform')
            indices.append(idx)
        if frame.duplicated(['row', 'col']).any():
            raise ValueError('Duplicate CSV row, col')
        values = np.full(size, np.nan)
        values[tuple(indices)] = frame[variable].to_numpy(float)
    else:
        table = frame.pivot(index=y, columns=x, values=variable)
        lat, lon, values = table.index.to_numpy(), table.columns.to_numpy(), table.to_numpy()
    return lat, lon, values, units


def read_grid(layer: dict, base: Path, period: str, unit: str) -> xr.DataArray:
    """Return a latitude-by-longitude DataArray in the requested physical unit."""
    path = Path(base) / Path(layer['path']).expanduser()
    reader = {'.nc': _netcdf, '.nc4': _netcdf, '.netcdf': _netcdf,
              '.tif': _tiff, '.tiff': _tiff, '.csv': _csv}.get(path.suffix.lower())
    if not reader:
        raise ValueError(f'Unsupported raster format: {path.suffix}')
    declared = str(layer.get('period') or '')
    period = str(period or '')
    if period and declared and not _matches(declared, period):
        raise ValueError(f'Layer period {declared} differs from requested period {period}')
    period = declared or period
    lat, lon, values, actual = reader(path, layer, period)
    source = layer.get('unit')
    if actual and source and str(actual).strip() != str(source).strip():
        raise ValueError(f'Conflicting source units {source!r} and {actual!r}')
    unit = str(unit or '').strip()
    if not unit:
        raise ValueError('Specify the common output unit')
    source = str(source or actual or unit).strip()
    if source != unit and not {'scale', 'offset'}.intersection(layer):
        raise ValueError(f'Explicit scale or offset required to convert units {source!r} to {unit!r}')
    scale, offset = float(layer.get('scale', 1)), float(layer.get('offset', 0))
    if not np.isfinite([scale, offset]).all() or not scale:
        raise ValueError('Require a nonzero finite scale and a finite offset')
    data = np.array(values, dtype=float, copy=True)
    if layer.get('nodata') is not None and reader is not _tiff:
        data[data == float(layer['nodata'])] = np.nan
    data = data * scale + offset
    data[~np.isfinite(data)] = np.nan
    if np.isnan(data).all():
        raise ValueError('No finite values to plot')
    axis_types = (np.asarray(lat).dtype, np.asarray(lon).dtype)
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    if np.any((lon < -180) | (lon > 360)) or np.any(abs(lat) > 90):
        raise ValueError('Coordinates must be in geographic degrees')
    lon = np.where(lon >= 180, lon - 360, lon)
    if np.ptp(lon) > 180:
        raise ValueError('Antimeridian or non-regional grid. Split into regional rasters first.')
    axes = []
    for axis, dtype in zip((lat, lon), axis_types):
        if axis.ndim != 1 or len(axis) < 2 or not np.isfinite(axis).all():
            raise ValueError('Each axis needs at least two finite geographic coordinates')
        steps = np.diff(axis)
        if not np.all(steps > 0) and not np.all(steps < 0):
            raise ValueError('Duplicate or unordered grid coordinates')
        if not np.allclose(steps, np.mean(steps), rtol=1e-6, atol=1e-12):
            # Decimal spacing encoded as float32 can differ by one ULP per step.
            ideal = np.linspace(axis[0], axis[-1], len(axis))
            tol = 1.1 * abs(np.spacing(np.float32(np.max(np.abs(axis)))))
            if dtype != np.float32 or not np.allclose(ideal, axis, atol=tol, rtol=0):
                raise ValueError('Only regularly spaced geographic coordinates are supported')
            axis = ideal
        axes.append(axis)
    lat, lon = axes
    field = xr.DataArray(data, dims=('lat', 'lon'), coords={'lat': lat, 'lon': lon},
                         name=layer['name'], attrs={'units': unit, 'period': period})
    return field.sortby(['lat', 'lon'])


def read_boundary(path: Path):
    """Read and combine all polygon features, retaining holes. Never guess a SHP CRS."""
    path = Path(path)
    if path.suffix.lower() == '.shp':
        prj = path.with_suffix('.prj')
        if not prj.is_file():
            raise ValueError('SHP boundary requires its .prj file')
        crs = pyproj.CRS(prj.read_text(encoding='utf-8-sig'))
        with shapefile.Reader(str(path)) as reader:
            polygons = [shape(s.__geo_interface__) for s in reader.iterShapes()]
    elif path.suffix.lower() in ('.geojson', '.json'):
        doc = json.loads(path.read_text(encoding='utf-8-sig'))
        crs = WGS84
        if doc.get('crs'):
            name = doc['crs'].get('properties', {}).get('name')
            if not name:
                raise ValueError('Unrecognized GeoJSON CRS')
            crs = pyproj.CRS(name)
        features = doc['features'] if doc['type'] == 'FeatureCollection' else [doc]
        polygons = [shape(f['geometry'] if f['type'] == 'Feature' else f) for f in features]
    else:
        raise ValueError('Choose a SHP or GeoJSON boundary')
    if not polygons:
        raise ValueError('Boundary contains no features')
    project = pyproj.Transformer.from_crs(crs, WGS84, always_xy=True).transform
    projected = []
    for p in polygons:
        if p.geom_type not in ('Polygon', 'MultiPolygon') or not p.is_valid or p.is_empty:
            raise ValueError('All input features must be valid nonempty polygons')
        q = sh.transform(p, lambda xy: np.column_stack(project(xy[:, 0], xy[:, 1])))
        if not q.is_valid or q.is_empty:
            raise ValueError('Invalid boundary after coordinate transformation')
        projected.append(q)
    poly = sh.union_all(projected)
    west, south, east, north = poly.bounds
    if west < -180 or east > 180 or south < -90 or north > 90 or east - west > 180:
        raise ValueError('Boundary out of geographic bounds or crossing the antimeridian')
    return poly
