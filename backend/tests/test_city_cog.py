"""The seven-band COG and exported tile retain exact pixels and grid lineage."""
import json
from types import SimpleNamespace

import numpy as np
import rasterio
from rasterio.transform import Affine

from app.services.city_cog import assemble, export_tile, verify_chunk
from app.services.dataset_utils import digest_file
from app.services.raster import ALL_BANDS
from app.services.raster import read_scene


def test_city_cog_and_tile_roundtrip(tmp_path):
    grid = {"id": "test-grid", "crs": "EPSG:32643", "transform": [10, 0, 730000, 0, -10, 2590000],
            "width": 300, "height": 280, "resolution_m": 10}
    chunk = tmp_path / "chunk.tif"
    values = np.zeros((7, 280, 300), dtype="float32")
    for band in range(6):
        values[band] = (band + 1) / 10
    values[6] = 4
    values[6, 30:50, 40:60] = 9
    with rasterio.open(chunk, "w", driver="GTiff", count=7, width=300, height=280,
                       dtype="float32", crs=grid["crs"], transform=Affine(*grid["transform"]), nodata=-9999) as dst:
        dst.write(values)
    window = {"row": 0, "col": 0, "width": 300, "height": 280, "transform": grid["transform"]}
    assert verify_chunk(chunk, window, grid["crs"], digest_file(chunk))
    raw_chunk = tmp_path / "gee-transport.tif"
    raw_values = values.copy()
    raw_values[6, :5, :5] = -9999
    with rasterio.open(raw_chunk, "w", driver="GTiff", count=7, width=300, height=280,
                       dtype="float32", crs=grid["crs"], transform=Affine(*grid["transform"])) as dst:
        dst.write(raw_values)
    assert verify_chunk(raw_chunk, window, grid["crs"], digest_file(raw_chunk))
    metadata = {"dataset_id": "dataset", "acquisition_key": "datatake", "source_asset_ids": ["s2-a"]}
    output = assemble(grid, [{"path": chunk, "window": window, "sha256": digest_file(chunk)}], tmp_path / "city.tif", metadata)
    assert output["sha256"] == digest_file(output["path"])
    assert json.loads(output["sidecar"].read_text())["sha256"] == output["sha256"]
    with rasterio.open(output["path"]) as src:
        assert src.descriptions == ALL_BANDS
        np.testing.assert_allclose(src.read(), values)
        assert src.tags()["grid_id"] == grid["id"]
    tile = export_tile(output["path"], 0, 0, tmp_path / "export", {"tile_id": "tile-1"})
    with rasterio.open(tile) as src:
        np.testing.assert_allclose(src.read(), values[:, :256, :256])
        assert src.descriptions == ALL_BANDS
    assert json.loads((tile.parent / "metadata.json").read_text())["tile_sha256"] == digest_file(tile)
    class Session:
        def get(self, model, scene_id):
            return SimpleNamespace(manifest={"multiband_cog": {"path": str(output["path"])}})
        def scalars(self, query):
            return SimpleNamespace(all=lambda: [])
    from app.services import raster as raster_service
    original = raster_service.resolve_storage_path
    raster_service.resolve_storage_path = lambda path: path
    try:
        read = read_scene(Session(), "scene", Affine(*grid["transform"]), (280, 300), grid["crs"])
    finally:
        raster_service.resolve_storage_path = original
    np.testing.assert_allclose(read["B08"], values[3])
    np.testing.assert_array_equal(read["SCL"], values[6])
