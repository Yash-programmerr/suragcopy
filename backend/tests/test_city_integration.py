"""Real PostGIS + canonical rasters; only external GEE acquisition is simulated."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime, timezone
import uuid
import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine
from shapely.geometry import box, mapping, shape
from sqlalchemy import select, func, delete
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
from app.core.config import get_settings
from app.core.database import get_sync_db_session, get_sync_session_factory
from app.api.v1.auth import current_user
from app.api.v1 import datasets as dataset_api
from app.main import create_app
from app.models import User, Project, AreaOfInterest, Investigation, AnalysisRun, Candidate, AnalysisBatch, Dataset, DatasetVersion, DatasetScene, DownloadUnit, Job, Scene, SceneAsset, Observation, TemporalPair, DatasetPatch, PatchObservation
from app.services import job_control
from app.services.raster import project, read_scene, clear_pixels, grid_spec, ALL_BANDS
from app.services.dataset_utils import windows, digest_file
from app.services.dataset_bundle import create_bundle, inspect_bundle, restore_bundle
from app.workers import dataset_tasks

pytestmark = pytest.mark.skipif(os.getenv('RUN_DB_TESTS') != '1', reason='Requires migrated local PostGIS')


@pytest.fixture
def city_env(monkeypatch):
    from app.core.storage import storage_root
    workspace_storage = Path(__file__).parents[2] / "storage"
    workspace_storage.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=workspace_storage) as temp_folder:
        yield from _city_env(monkeypatch, Path(temp_folder))


def _city_env(monkeypatch, tmp_path):
    engine = get_sync_session_factory().kw['bind']
    monkeypatch.setattr(get_settings(), 'storage_root', str(tmp_path))
    monkeypatch.setattr(get_settings(), 'gee_project', 'test-ee-project')
    # The fixture shares one transactional connection across worker sessions.
    monkeypatch.setattr(get_settings(), 'acquisition_concurrency', 1)
    with engine.connect() as connection:
        transaction = connection.begin()
        factory = sessionmaker(bind=connection, join_transaction_mode='create_savepoint', expire_on_commit=False)
        app = create_app()
        def dependency():
            with factory() as session: yield session
        app.dependency_overrides[get_sync_db_session] = dependency
        with factory() as session:
            user = User(email=f'{uuid.uuid4()}@example.org', password_hash='test-only')
            reviewer = User(email=f'{uuid.uuid4()}@example.org', password_hash='test-only')
            session.add_all([user, reviewer]); session.commit()
        app.dependency_overrides[current_user] = lambda: user
        monkeypatch.setattr(dataset_api, 'dispatch', lambda *_: None)
        monkeypatch.setattr(dataset_tasks, 'get_sync_session_factory', lambda: factory)
        monkeypatch.setattr(job_control, 'get_sync_session_factory', lambda: factory)
        with TestClient(app) as client:
            yield client, factory, app, user, reviewer, tmp_path
        transaction.rollback()


class FakeGEE:
    calls = 0
    def inventory(self, geometry, interval):
        for year in (2023, 2024):
            yield {'asset_id': f'COPERNICUS/S2_SR_HARMONIZED/test-{year}', 'timestamp': f'{year}-02-01T05:00:00+00:00', 'observation_key': f'datatake-{year}', 'cloud_pct': 95,
                   'footprint': geometry, 'raw': {'properties': {'CLOUDY_PIXEL_PERCENTAGE': 95}}}
    def download(self, asset_id, geometry, crs, window, destination):
        type(self).calls += 1
        destination.parent.mkdir(parents=True, exist_ok=True)
        values = np.full((7, window['height'], window['width']), .2, dtype='float32')
        values[3] = .4; values[6] = 4
        if '2024' in asset_id: values[3, 60:100, 60:100] = .1
        with rasterio.open(destination, 'w', driver='GTiff', count=7, width=window['width'], height=window['height'], dtype='float32', crs=crs, transform=Affine(*window['transform']), nodata=-9999) as out:
            out.write(values)


def import_fixture(client, monkeypatch, provider=FakeGEE):
    FakeGEE.calls = 0
    monkeypatch.setattr(dataset_tasks, 'GEEProvider', provider)
    pid = client.post('/api/v1/projects', json={'name': 'City contract fixture'}).json()['id']
    geometry = mapping(box(77.411, 23.211, 77.452, 23.252))
    result = client.post(f'/api/v1/projects/{pid}/dataset-plans', json={'city': {'name': 'Bhopal fixture', 'country_code': 'in'}, 'geometry': geometry, 'start_date': '2021-01-01', 'end_date': '2025-12-31'})
    assert result.status_code == 202, result.text
    dataset_tasks.plan_dataset.run(result.json()['job_id'])
    did = result.json()['dataset_id']
    data = client.get(f'/api/v1/datasets/{did}').json()
    assert data['state'] == 'planned', data
    started = client.post(f'/api/v1/projects/{pid}/datasets/import-gee', json={'dataset_id': did, 'plan_hash': data['plan']['request_hash']})
    assert started.status_code == 202, started.text
    dataset_tasks.import_dataset.run(started.json()['job_id'])
    data = client.get(f'/api/v1/datasets/{did}').json()
    assert data['state'] == 'ready', data
    return pid, did, started.json()['job_id'], data


class FakeSplitGranules(FakeGEE):
    def inventory(self, geometry, interval):
        west, south, east, north = shape(geometry).bounds
        midpoint = (west + east) / 2
        for year in (2023, 2024):
            for side, footprint in [('west', box(west, south, midpoint, north)), ('east', box(midpoint, south, east, north))]:
                yield {'asset_id': f'COPERNICUS/S2_SR_HARMONIZED/{year}-{side}', 'timestamp': f'{year}-02-01T05:00:00+00:00',
                       'observation_key': f'same-datatake-{year}', 'cloud_pct': 70, 'footprint': mapping(footprint), 'raw': {'tile': side}}

    def download(self, asset_id, geometry, crs, window, destination):
        from rasterio.features import rasterize
        west, south, east, north = shape(geometry).bounds
        midpoint = (west + east) / 2
        tile = box(west, south, midpoint, north) if 'west' in asset_id else box(midpoint, south, east, north)
        covered = rasterize([(project(tile, 'EPSG:4326', crs), 1)], out_shape=(window['height'], window['width']), transform=Affine(*window['transform'])).astype(bool)
        destination.parent.mkdir(parents=True, exist_ok=True)
        values = np.full((7, window['height'], window['width']), .2, dtype='float32')
        values[3] = .4 if '2023' in asset_id else .1
        values[6] = 4
        values[:6, ~covered] = -9999
        values[6, ~covered] = 0
        with rasterio.open(destination, 'w', driver='GTiff', count=7, width=window['width'], height=window['height'], dtype='float32', crs=crs, transform=Affine(*window['transform']), nodata=-9999) as out:
            out.write(values)


def test_import_resume_review_bundle(city_env, monkeypatch):
    client, factory, app, user, reviewer, root = city_env
    pid, did, jid, data = import_fixture(client, monkeypatch)
    assert data['summary']['observations'] == 2 and data['summary']['pairs'] > 0
    assert not data['summary']['training_ready']
    calls = FakeGEE.calls
    with factory() as session:
        job = session.get(Job, jid); job.state = 'queued'; session.commit()
    dataset_tasks.import_dataset.run(jid)
    assert FakeGEE.calls == calls, 'Verified windows must be reused on duplicate delivery/resume'
    with factory() as session:
        dataset = session.get(Dataset, did)
        assert session.scalar(select(func.count()).select_from(DatasetVersion).where(DatasetVersion.dataset_id == did)) == 1
        scenes = session.scalars(select(Scene).join(Observation, Scene.id == Observation.id).where(Observation.dataset_id == did)).all()
        grid = dataset.request['grid']
        values = read_scene(session, scenes[0].id, Affine(*grid['transform']), (256, 256), grid['crs'])
        assert .39 < np.nanmedian(values['B08']) < .41
        path = create_bundle(session, did)
        manifest, size = inspect_bundle(path)
        assert size > 0 and len(manifest['inventory']) == 2
        source = next(s for s in manifest['scenes'] if s['assets'])
        assert set(source['manifest']['derivatives']) == {'VALID', 'CLEAR', 'NDVI', 'NDWI', 'NDBI'}
        assert '95' in str(manifest['inventory'][0]['metadata']), 'Cloudy-granule metadata retained'
    pairs = client.get(f'/api/v1/datasets/{did}/pairs').json()['items']
    pair = pairs[0]
    coverage = shape(pair['patch']['footprint']).intersection(shape(data['request']['geometry']))
    label = coverage.buffer(-.001)
    content = {'pair_id': pair['id'], 'coverage': mapping(coverage), 'labels': {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': mapping(label), 'properties': {'site_id': 'site-a', 'change_type': 'construction'}}]}, 'source': 'synthetic test annotation'}
    draft = client.post(f'/api/v1/datasets/{did}/annotations', json=content)
    assert draft.status_code == 201, draft.text
    annotation = draft.json()
    submitted = client.post(f"/api/v1/annotations/{annotation['id']}/submit", json={'expected_revision': annotation['revision']}).json()
    assert client.post(f"/api/v1/annotations/{annotation['id']}/review", json={'expected_revision': submitted['revision'], 'approve': True}).status_code == 422
    assert client.post(f'/api/v1/projects/{pid}/reviewers', json={'email': reviewer.email}).status_code == 201
    app.dependency_overrides[current_user] = lambda: reviewer
    thumbnail_path = client.get(f'/api/v1/datasets/{did}/observations').json()[0]['manifest']['thumbnail']['path']
    assert client.get(f'/api/v1/datasets/{did}/artifacts', params={'path': thumbnail_path}).status_code == 200
    assert client.get(f'/api/v1/datasets/{did}/artifacts', params={'path': f'datasets/{did}/bundle.zip'}).status_code == 404
    reviewed = client.post(f"/api/v1/annotations/{annotation['id']}/review", json={'expected_revision': submitted['revision'], 'approve': True})
    assert reviewed.status_code == 200, reviewed.text
    app.dependency_overrides[current_user] = lambda: user
    published = client.post(f"/api/v1/annotations/{annotation['id']}/publish", json={'expected_revision': reviewed.json()['revision']})
    assert published.status_code == 200, published.text
    assert published.json()['state'] == 'locked'
    assert client.post(f"/api/v1/annotations/{annotation['id']}/publish", json={'expected_revision': reviewed.json()['revision']}).status_code == 409
    assert client.post(f'/api/v1/projects/{pid}/training-runs', json={'dataset_version_ids': [data['version_id']], 'reference_ids': [published.json()['reference_id']]}).status_code == 422, 'Incomplete class support must block training'
    with factory() as session:
        bundle = create_bundle(session, did)
        manifest, _ = inspect_bundle(bundle)
        assert len(manifest['reviewed_references']) == 1


def test_offline_bundle_roundtrip_uses_same_raster_reader(city_env, monkeypatch):
    client, factory, app, user, reviewer, root = city_env
    pid, did, _, _ = import_fixture(client, monkeypatch)
    with factory() as session:
        bundle = create_bundle(session, did)
        scene_ids = [scene['id'] for scene in inspect_bundle(bundle)[0]['scenes']]
        patch_ids = list(session.scalars(select(DatasetPatch.id).where(DatasetPatch.dataset_id == did)))
        session.execute(delete(TemporalPair).where(TemporalPair.dataset_id == did))
        session.execute(delete(PatchObservation).where(PatchObservation.patch_id.in_(patch_ids)))
        session.execute(delete(DatasetPatch).where(DatasetPatch.dataset_id == did))
        session.execute(delete(Observation).where(Observation.dataset_id == did))
        session.execute(delete(DownloadUnit).where(DownloadUnit.dataset_id == did))
        session.execute(delete(DatasetScene).where(DatasetScene.dataset_id == did))
        session.execute(delete(DatasetVersion).where(DatasetVersion.dataset_id == did))
        session.execute(delete(SceneAsset).where(SceneAsset.scene_id.in_(scene_ids)))
        session.execute(delete(Scene).where(Scene.id.in_(scene_ids)))
        session.execute(delete(Dataset).where(Dataset.id == did))
        session.commit()
        restored = restore_bundle(session, bundle, pid, user)
        assert restored == did
        observations = session.scalars(select(Observation).where(Observation.dataset_id == did)).all()
        assert len(observations) == 2
        grid = session.get(Dataset, did).request['grid']
        values = read_scene(session, observations[0].id, Affine(*grid['transform']), (256, 256), grid['crs'])
        assert clear_pixels(values).mean() > .9
        assert session.scalar(select(func.count()).select_from(TemporalPair).where(TemporalPair.dataset_id == did)) > 0


def test_two_granules_one_acquisition_form_one_observation(city_env, monkeypatch):
    client, factory, _, _, _, _ = city_env
    _, did, _, data = import_fixture(client, monkeypatch, FakeSplitGranules)
    assert data['plan']['source_count'] == 4
    assert data['summary']['observations'] == 2
    with factory() as session:
        observation = session.scalars(select(Scene).join(Observation, Scene.id == Observation.id).where(Observation.dataset_id == did)).first()
        assert len(observation.manifest['members']) == 2
        grid = session.get(Dataset, did).request['grid']
        sample = read_scene(session, observation.id, Affine(*grid['transform']), (256, 256), grid['crs'])
        assert clear_pixels(sample).mean() > .9


def test_city_blocks_merge_seam_without_losing_zero_or_candidates(city_env, monkeypatch):
    from geoalchemy2.shape import from_shape
    from shapely.geometry import MultiPolygon
    from app.workers import city_tasks
    client, factory, _, user, _, root = city_env
    monkeypatch.setattr(city_tasks, 'get_sync_session_factory', lambda: factory)
    with factory() as session:
        owner = Project(owner_id=user.id, name='City seam regression')
        session.add(owner); session.flush()
        region = project(box(300000, 2109500, 310100, 2110000), 'EPSG:32643', 'EPSG:4326')
        geometry = mapping(region)
        grid = grid_spec(region, 'EPSG:32643')
        dataset = Dataset(project_id=owner.id, name='Two blocks', state='ready', request={'geometry': geometry, 'grid': grid}, plan={}, summary={})
        session.add(dataset); session.flush()
        scene_ids = []
        for year in (2023, 2024):
            scene = Scene(source_id=f'city-seam-{uuid.uuid4()}', project_id=owner.id, acquisition_time=datetime(year, 1, 1, tzinfo=timezone.utc), footprint=from_shape(region, srid=4326), crs=grid['crs'], state='ready', manifest={})
            session.add(scene); session.flush(); scene_ids.append(scene.id)
            for band in ALL_BANDS:
                path = root / 'city-seam' / scene.id / f'{band}.tif'
                path.parent.mkdir(parents=True, exist_ok=True)
                data = np.full((grid['height'], grid['width']), 4 if band == 'SCL' else .2, dtype='uint8' if band == 'SCL' else 'float32')
                with rasterio.open(path, 'w', driver='GTiff', count=1, width=grid['width'], height=grid['height'], dtype=data.dtype, crs=grid['crs'], transform=Affine(*grid['transform']), nodata=0 if band == 'SCL' else -9999) as output:
                    output.write(data, 1)
                session.add(SceneAsset(scene_id=scene.id, band=band, storage_path=path.relative_to(root).as_posix(), checksum_sha256=digest_file(path), native_resolution_m=20 if band in {'SCL', 'B11', 'B12'} else 10, stored_resolution_m=10, dtype=str(data.dtype), scale=1, offset=0))
            session.add(Observation(id=scene.id, dataset_id=dataset.id, key=str(year)))
        batch = AnalysisBatch(dataset_id=dataset.id, specification={'before_observation_id': scene_ids[0], 'after_observation_id': scene_ids[1], 'policy_version': None}, results={})
        session.add(batch); session.flush()
        core = list(windows(grid, geometry, 896))
        assert len(core) == 2
        seam = grid['transform'][2] + 8960
        children = []
        for position, (window, _) in enumerate(core):
            aoi = AreaOfInterest(project_id=owner.id, name=f'block-{position}', geometry=from_shape(MultiPolygon([region]), srid=4326), area_km2=5)
            session.add(aoi); session.flush()
            investigation = Investigation(project_id=owner.id, aoi_id=aoi.id, name='Block', query='change', status='completed')
            session.add(investigation); session.flush()
            path = root / 'city-seam' / f'mask-{position}.tif'
            data = np.zeros((window['height'], window['width']), dtype='uint8')
            if position == 0: data[10:20, -10:] = 1
            else: data[10:20, :10] = 1
            with rasterio.open(path, 'w', driver='GTiff', count=1, width=window['width'], height=window['height'], dtype='uint8', crs=grid['crs'], transform=Affine(*window['transform']), nodata=0) as output:
                output.write(data, 1)
            run = AnalysisRun(investigation_id=investigation.id, before_scene_id=scene_ids[0], after_scene_id=scene_ids[1], query='change', parameters={}, status='completed', result_path=str(path))
            session.add(run); session.flush()
            side = box(seam - 100, grid['transform'][5] - 200, seam, grid['transform'][5] - 100) if position == 0 else box(seam, grid['transform'][5] - 200, seam + 100, grid['transform'][5] - 100)
            session.add(Candidate(run_id=run.id, geometry=from_shape(MultiPolygon([project(side, grid['crs'], 'EPSG:4326')]), srid=4326), area_m2=10000, change_score=.9))
            child_job = Job(requested_by=user.id, kind='analyze', target_id=run.id, state='completed', stage='completed', progress=1)
            session.add(child_job); session.flush()
            children.append({'run_id': run.id, 'job_id': child_job.id, 'investigation_id': investigation.id, 'window': window})
        batch.results = {'children': children}
        parent = Job(requested_by=user.id, kind='city_analyze', target_id=batch.id, state='queued', stage='queued', progress=0)
        session.add(parent); session.commit()
        city_tasks.city_analyze.run(parent.id)
        session.expire_all()
        assert session.get(Job, parent.id).state == 'completed', session.get(Job, parent.id).error
        result = session.get(AnalysisBatch, batch.id).results
        assert result['candidate_count'] == 1 and result['valid_area_km2'] > 0
        features = __import__('json').loads((root / result['artifacts'][1]['path']).read_text())['features']
        assert len(features[0]['properties']['child_candidate_ids']) == 2
        paginated = client.get(f'/api/v1/analysis-batches/{batch.id}/candidates?offset=0&limit=1')
        assert paginated.status_code == 200 and paginated.json()['total'] == 1
        with rasterio.open(root / result['artifacts'][0]['path']) as output:
            assert output.read(1)[10, 15] == 0
            assert output.read(1)[15, 895] == 1 and output.read(1)[15, 896] == 1
