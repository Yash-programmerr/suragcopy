"""Provider-independent scientific and archive safety contracts."""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
import json
import zipfile
import numpy as np
import pytest
from shapely.geometry import box, mapping
from app.services.dataset_utils import dates, pair_candidates, spatial_split, windows, identity, LowDiskSpace, ensure_space
from app.services.raster import grid_spec, physical_values, project, clear_pixels, BANDS
from app.services.dataset_bundle import inspect_bundle
from app.services.gee_provider import quality_region, normalize_footprint
from app.api.v1.analysis import AnalysisInput


def test_calendar_dates_include_end_and_clamp_leap_day():
    assert dates(end=date(2024, 2, 29)) == {'start_date': '2019-02-28', 'end_date': '2024-02-29', 'end_exclusive': '2024-03-01'}
    assert dates('2021-09-29', '2026-09-29')['end_exclusive'] == '2026-09-30'
    with pytest.raises(ValueError): dates('2025-01-01', '2024-01-01')


@pytest.mark.parametrize('longitude,zone', [(72.8, 43), (77.4, 43), (78.1, 44), (88.3, 45), (94, 46)])
def test_india_zones_and_grid_alignment(longitude, zone):
    polygon = box(longitude, 22.4, longitude + .03, 22.43)
    grid = grid_spec(polygon)
    assert grid['crs'] == f'EPSG:326{zone}'
    assert grid['transform'][2] % 10 == grid['transform'][5] % 10 == 0
    cells = list(windows(grid, mapping(polygon), 64))
    assert cells and all(w['width'] <= 64 and w['height'] <= 64 for w, _ in cells)
    for w, inside in cells:
        assert inside.shape == (w['height'], w['width'])
        assert w['transform'][2] == grid['transform'][2] + 10 * w['col']


def test_float_and_legacy_dn_scale_once():
    dn = SimpleNamespace(scales=[1], offsets=[0], dtypes=['uint16'])
    physical = SimpleNamespace(scales=[1], offsets=[0], dtypes=['float32'])
    tagged = SimpleNamespace(scales=[.0001], offsets=[0], dtypes=['uint16'])
    expected = np.array([.1, .4, np.nan], dtype='float32')
    np.testing.assert_allclose(physical_values(dn, expected * 10000), expected)
    np.testing.assert_allclose(physical_values(tagged, expected * 10000), expected)
    np.testing.assert_allclose(physical_values(physical, expected), expected)
    bands = {b: np.ones((2, 2)) for b in BANDS}
    bands['SCL'] = np.array([[4, 9], [6, 5]])
    bands['B12'][1, 1] = np.nan
    assert clear_pixels(bands).tolist() == [[True, False], [True, False]]


def test_gee_quality_region_is_only_the_requested_window():
    city = box(77.4, 23.21, 77.42, 23.23)
    grid = grid_spec(city)
    window = next(iter(windows(grid, mapping(city), 64)))[0]
    from shapely.geometry import shape
    region = shape(quality_region(mapping(city), grid['crs'], window))
    assert 0 < region.area < city.area / 10
    assert city.covers(region)


def test_gee_linearring_footprint_becomes_area_geometry():
    from shapely.geometry import shape
    ring = {'type': 'LinearRing', 'coordinates': [[77.4, 23.2], [77.42, 23.2], [77.42, 23.22], [77.4, 23.2]]}
    footprint = normalize_footprint(ring)
    assert footprint['type'] == 'Polygon'
    assert shape(footprint).area > 0


def test_temporal_pairs_bounded_and_split_stable():
    start = datetime(2021, 1, 1, tzinfo=timezone.utc)
    rows = [{'id': str(i), 'timestamp': (start + timedelta(days=i * 5)).isoformat(), 'clear_fraction': .98} for i in range(366)]
    pairs = pair_candidates(rows)
    assert len(pairs) == 24 and all(60 <= gap <= 730 for _, _, gap in pairs)
    region = box(77.411, 23.211, 77.435, 23.235)
    assert spatial_split(region) == spatial_split(region)
    assert spatial_split(box(77.39, 23.21, 77.42, 23.24))[0] == 'excluded'


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'C:/secret', 'safe/../../escape'])
def test_bundle_rejects_path_traversal(tmp_path, name):
    path = tmp_path / 'bad.zip'
    with zipfile.ZipFile(path, 'w') as z:
        info = zipfile.ZipInfo('placeholder'); info.filename = name
        z.writestr(info, 'bad')
    with pytest.raises(ValueError, match='Unsafe'): inspect_bundle(path)


def test_bundle_rejects_modified_manifest(tmp_path):
    path = tmp_path / 'bad.zip'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('manifest.json', '{}')
        z.writestr('checksums.sha256', '0' * 64 + '  manifest.json\n')
    with pytest.raises(ValueError, match='Checksum mismatch'): inspect_bundle(path)


def test_exactly_one_scene_representation():
    item = AnalysisInput(investigation_id='x', before_observation_id='a', after_scene_id='b')
    assert item.before_scene_id == 'a'
    with pytest.raises(ValueError): AnalysisInput(investigation_id='x', before_observation_id='a', before_scene_id='a', after_scene_id='b')


def test_storage_pause_keeps_files(tmp_path, monkeypatch):
    import app.services.dataset_utils as module
    monkeypatch.setattr(module.shutil, 'disk_usage', lambda _: SimpleNamespace(total=100 * 1024**3, free=1024, used=0))
    existing = tmp_path / 'retained'; existing.write_text('verified')
    with pytest.raises(LowDiskSpace): ensure_space(tmp_path)
    assert existing.read_text() == 'verified'


def test_city_mask_preserves_observed_unchanged_pixels(tmp_path):
    import rasterio
    from rasterio.transform import from_origin
    from app.workers.city_tasks import project_core_mask
    path = tmp_path / 'legacy-mask.tif'
    values = np.array([[0, 1], [0, 0]], dtype='uint8')
    transform = from_origin(300000, 2110000, 10, 10)
    with rasterio.open(path, 'w', driver='GTiff', count=1, width=2, height=2, dtype='uint8', crs='EPSG:32643', transform=transform, nodata=0) as output:
        output.write(values, 1)
    with rasterio.open(path) as source:
        result = project_core_mask(source, {'width': 2, 'height': 2, 'transform': list(transform)[:6]})
    assert result.tolist() == [[0, 1], [0, 0]]
