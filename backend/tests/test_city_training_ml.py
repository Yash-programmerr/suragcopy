"""A real one-epoch CPU train on reviewed, spatially separate local raster pairs."""
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import uuid
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from geoalchemy2.shape import from_shape
from shapely.geometry import box, MultiPolygon
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.core.database import get_sync_session_factory
from app.core.storage import storage_root
from app.models import User, Project, AreaOfInterest, Scene, SceneAsset, ReferenceSet, ReferenceSite, ModelArtifact, DecisionPolicy
from app.services.dataset_utils import digest_file
from app.services.raster import project, scene_checksums, ALL_BANDS

pytestmark = pytest.mark.skipif(os.getenv('RUN_DB_TESTS') != '1' or os.getenv('RUN_ML_TESTS') != '1', reason='Requires migrated PostGIS and PyTorch')


def test_one_epoch_real_cpu_training_and_frozen_artifacts(monkeypatch):
    from app.services import training
    workspace_storage = Path(__file__).parents[2] / 'storage'
    workspace_storage.mkdir(exist_ok=True)
    engine = get_sync_session_factory().kw['bind']
    with TemporaryDirectory(dir=workspace_storage) as temp, engine.connect() as connection:
        monkeypatch.setattr(get_settings(), 'storage_root', temp)
        transaction = connection.begin()
        factory = sessionmaker(bind=connection, join_transaction_mode='create_savepoint', expire_on_commit=False)
        monkeypatch.setattr(training, 'get_sync_session_factory', lambda: factory)
        with factory() as session:
            user = User(email=f'{uuid.uuid4()}@example.org', password_hash='test')
            session.add(user); session.flush()
            owner = Project(owner_id=user.id, name='Synthetic training')
            session.add(owner); session.flush()
            refs = []
            for block, easting in enumerate((300000, 320000)):
                footprint = project(box(easting, 2107440, easting + 2560, 2110000), 'EPSG:32643', 'EPSG:4326')
                aoi = AreaOfInterest(project_id=owner.id, name=f'block-{block}', geometry=from_shape(MultiPolygon([footprint]), srid=4326), area_km2=6.5536)
                session.add(aoi); session.flush()
                scene_ids = []
                for year in (2023, 2024):
                    scene = Scene(project_id=owner.id, source_id=f'train-{uuid.uuid4()}', acquisition_time=datetime(year, 2, 1, tzinfo=timezone.utc), footprint=from_shape(footprint, srid=4326), crs='EPSG:32643', state='ready', manifest={'test_fixture': True})
                    session.add(scene); session.flush()
                    scene_ids.append(scene.id)
                    for band in ALL_BANDS:
                        folder = Path(temp) / 'fixtures' / scene.id
                        folder.mkdir(parents=True, exist_ok=True)
                        path = folder / f'{band}.tif'
                        value = 4 if band == 'SCL' else 0.1 if year == 2023 else 0.3
                        array = np.full((256, 256), value, dtype='uint8' if band == 'SCL' else 'float32')
                        with rasterio.open(path, 'w', driver='GTiff', count=1, width=256, height=256, dtype=array.dtype, crs='EPSG:32643', transform=from_origin(easting, 2110000, 10, 10), nodata=0 if band == 'SCL' else -9999) as output:
                            output.write(array, 1)
                        session.add(SceneAsset(scene_id=scene.id, band=band, storage_path=path.relative_to(temp).as_posix(), checksum_sha256=digest_file(path), native_resolution_m=20 if band in {'SCL','B11','B12'} else 10, stored_resolution_m=10, dtype=str(array.dtype), scale=1, offset=0))
                session.flush()
                reference = ReferenceSet(project_id=owner.id, aoi_id=aoi.id, before_scene_id=scene_ids[0], after_scene_id=scene_ids[1], name=f'Reviewed {block}', split='train', coverage=from_shape(MultiPolygon([footprint]), srid=4326), source='synthetic distinct author/reviewer', license='test-only', annotation_protocol='test-only', checksum_sha256=uuid.uuid4().hex * 2, scene_checksums={'before':scene_checksums(session, scene_ids[0]), 'after':scene_checksums(session, scene_ids[1])})
                session.add(reference); session.flush(); refs.append(reference.id)
                classes = ('construction', 'clearance', 'water_variation', 'road_development')
                for index, name in enumerate(classes):
                    site = project(box(easting + 100 + index * 300, 2109650, easting + 200 + index * 300, 2109750), 'EPSG:32643', 'EPSG:4326')
                    session.add(ReferenceSite(reference_set_id=reference.id, site_id=f'{block}-{index}', geometry=from_shape(MultiPolygon([site]), srid=4326), change_type=name, annotator='analyst', reviewer='independent reviewer'))
                session.commit()
            version = 'test-city-' + uuid.uuid4().hex[:10]
            checksums = {r.id: r.checksum_sha256 for r in session.query(ReferenceSet).filter(ReferenceSet.id.in_(refs))}
            from app.services.reference_snapshot import label_checksums
            frozen_labels = label_checksums(session, session.query(ReferenceSet).filter(ReferenceSet.id.in_(refs)).all())
            changed_site = session.query(ReferenceSite).filter(ReferenceSite.reference_set_id == refs[0]).first()
            original_type = changed_site.change_type
            changed_site.change_type = 'unknown'
            session.commit()
            with pytest.raises(ValueError, match='Reviewed label'):
                training.train(version, 1, 'cpu', 42, project_id=owner.id, reference_ids=refs, frozen_checksums=checksums, frozen_labels=frozen_labels)
            changed_site.change_type = original_type
            session.commit()
            metadata = training.train(version, 1, 'cpu', 42, project_id=owner.id, reference_ids=refs, frozen_checksums=checksums, frozen_labels=frozen_labels)
            assert metadata['history'][0]['epoch'] == 1
            assert set(metadata['artifacts']) == {'change_detector', 'change_classifier'}
            assert session.get(ModelArtifact, f'{version}-change_detector')
            assert session.get(DecisionPolicy, f'{version}-provisional')
        transaction.rollback()
