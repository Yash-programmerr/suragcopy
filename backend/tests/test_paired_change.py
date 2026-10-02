"""Small synthetic tests; these masks are fixtures, not real building labels."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Polygon, GeometryCollection, LineString
import torch

from app.services.change_model import SiameseUNet
from app.services.paired_change.core import discover, grid_matches, inventory, prepare, scaling
from app.services.paired_change.dataset import group_split, labelled_rows, load_item
from app.services.paired_change.train import counts, metrics, train
from app.services.paired_change.infer import infer
from app.services.paired_change.postprocess import polygons_only, candidates


def _tiff(path, array, transform=None, crs="EPSG:32643", nodata=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", width=array.shape[-1], height=array.shape[-2],
                       count=array.shape[0], dtype=array.dtype, crs=crs,
                       transform=transform or from_origin(265080, 2138790, 10, 10), nodata=nodata) as raster:
        raster.write(array)


def _config(source, output):
    return {"source_dir": str(source), "output_dir": str(output), "before_name": "2022.tif", "after_name": "2023.tif",
            "tile_size": 256, "stride": 256, "minimum_joint_valid_fraction": .8,
            "band_names": ["B2", "B3", "B4", "B8", "B11", "B12"], "rgb_bands_one_based": [3, 2, 1],
            "reflectance_min": 0, "reflectance_max": 3000, "resampling": "bilinear", "warp_after_if_grid_differs": False,
            "phase_correlation_qc": False, "registration_pass_px": .5, "registration_review_px": 1,
            "source_provider": "test", "source_product": "test", "license_notes": "synthetic"}


def test_inventory_qc_tiling_and_source_immutability(tmp_path):
    source, output = tmp_path / "sources", tmp_path / "derived"
    before = np.ones((6, 256, 256), dtype=np.uint16) * 1500
    after = before.copy()
    after[2, 40:55, 40:55] = 2500
    _tiff(source / "one" / "2022.tif", before)
    _tiff(source / "one" / "2023.tif", after)
    _tiff(source / "misaligned" / "2022.tif", before)
    _tiff(source / "misaligned" / "2023.tif", after, from_origin(265090, 2138790, 10, 10))
    _tiff(source / "missing" / "2022.tif", before)
    _tiff(source / "wrongcrs" / "2022.tif", before)
    _tiff(source / "wrongcrs" / "2023.tif", after, crs="EPSG:4326")
    sparse = before.copy()
    sparse[:, :180, :] = 0
    _tiff(source / "sparse" / "2022.tif", sparse, nodata=0)
    _tiff(source / "sparse" / "2023.tif", sparse, nodata=0)
    assert len(discover(source, "2022.tif", "2023.tif")) == 5
    config = _config(source, output)
    rows = inventory(config)
    assert {row["source_pair_id"]: row["status"] for row in rows} == {"one": "valid", "misaligned": "transform_mismatch", "missing": "missing_after", "wrongcrs": "crs_mismatch", "sparse": "insufficient_valid_pixels"}
    valid_row = next(row for row in rows if row["source_pair_id"] == "one")
    assert valid_row["before"]["crs"] == "EPSG:32643"
    assert valid_row["before"]["pixel_size"] == [10.0, 10.0]
    original = (source / "one" / "2022.tif").read_bytes()
    tiles = prepare(config)
    assert len(tiles) == 1
    assert (source / "one" / "2022.tif").read_bytes() == original
    tile = tiles[0]
    assert tile["valid_fraction"] == 1
    assert json.loads(tile["transform"]) == [10, 0, 265080, 0, -10, 2138790]
    with np.load(tile["before_tensor_path"]) as tensor:
        assert tensor["before"].shape == (6, 256, 256)
        assert tensor["after"].shape == (6, 256, 256)
        assert np.allclose(tensor["before"], .5)
    assert scaling(np.array([-1, 0, 1500, 3000, 4000]), config).tolist() == [0, 0, .5, 1, 1]
    assert tile["mask_path"] == ""
    assert tile["split"] == "unassigned"


def test_opt_in_grid_warp_creates_new_aligned_tiff(tmp_path):
    source, output = tmp_path / "sources", tmp_path / "derived"
    image = np.ones((6, 256, 256), dtype=np.uint16) * 1000
    _tiff(source / "shifted" / "2022.tif", image)
    _tiff(source / "shifted" / "2023.tif", image, from_origin(265090, 2138790, 10, 10))
    config = _config(source, output)
    assert inventory(config)[0]["status"] == "transform_mismatch"
    assert not (source / "shifted" / "aligned-after.tif").exists()
    config["warp_after_if_grid_differs"] = True
    tiles = prepare(config)
    assert len(tiles) == 1
    with rasterio.open(tiles[0]["before_geotiff"]) as before, rasterio.open(tiles[0]["after_geotiff"]) as after:
        assert grid_matches(before, after)
    assert not (source / "shifted" / "aligned-after.tif").exists()


def test_model_split_labels_and_metrics(tmp_path):
    model3, model6 = SiameseUNet(3, 4).eval(), SiameseUNet(6, 4).eval()
    with torch.inference_mode():
        assert model3(torch.zeros(1, 3, 32, 32), torch.zeros(1, 3, 32, 32)).shape == (1, 1, 32, 32)
        assert model6(torch.zeros(1, 6, 32, 32), torch.zeros(1, 6, 32, 32)).shape == (1, 1, 32, 32)
    rows = [{"tile_id": str(i), "source_pair_id": f"tile{i}", "source_aoi_id": f"aoi{i // 2}"} for i in range(6)]
    split = group_split(rows)
    assert all(len({r["split"] for r in split if r["source_aoi_id"] == f"aoi{i}"}) == 1 for i in range(3))
    with pytest.raises(ValueError, match="ground-truth"):
        labelled_rows([dict(rows[0], mask_path="")])
    assert counts(np.array([[.8, .2]]), np.array([[1, 1]]), np.array([[True, True]]), .5) == (1, 0, 1)
    assert metrics(1, 1, 1)["f1"] == .5


def test_synthetic_label_training_inference_and_polygon_export(tmp_path):
    rows = []
    for index in range(3):
        folder = tmp_path / f"aoi{index}"
        folder.mkdir()
        before = np.zeros((3, 32, 32), dtype=np.float32)
        after = before.copy()
        after[:, 10:20, 10:20] = .8
        np.savez_compressed(folder / "pair.npz", before=before, after=after, valid=np.ones((32, 32), dtype=bool))
        mask = np.zeros((1, 32, 32), dtype=np.uint8)
        mask[:, 10:20, 10:20] = 1
        _tiff(folder / "mask.tif", mask)
        rows.append({"tile_id": f"tile{index}", "source_pair_id": f"tile{index}", "source_aoi_id": f"aoi{index}",
                     "before_tensor_path": str(folder / "pair.npz"), "after_tensor_path": str(folder / "pair.npz"),
                     "mask_path": str(folder / "mask.tif"), "registration_status": "pass",
                         "label_verified": "true",
                     "crs": "EPSG:32643", "transform": json.dumps([10, 0, 265080, 0, -10, 2138790]),
                     "band_names": json.dumps(["R", "G", "B"]), "scaling": json.dumps({"min": 0, "max": 1}),
                     "before_geotiff": "synthetic-before", "after_geotiff": "synthetic-after"})
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    item = load_item(rows[0], augment=True)
    assert item[2].sum() == 100
    checkpoint_dir = tmp_path / "checkpoints"
    result = train(manifest, checkpoint_dir, epochs=1, batch_size=1, base_channels=4, device="cpu")
    assert np.isfinite(result["train_loss"])
    assert (checkpoint_dir / "best.pt").is_file() and (checkpoint_dir / "last.pt").is_file()
    inference_dir = tmp_path / "inference"
    outcome = infer(manifest, checkpoint_dir / "best.pt", inference_dir, tile=32, stride=16, device="cpu")
    assert outcome["tiles"] == 3
    with rasterio.open(inference_dir / "tile0" / "change_probability.tif") as raster:
        assert raster.crs.to_epsg() == 32643 and raster.transform.a == 10
    with rasterio.open(inference_dir / "tile0" / "change_mask.tif") as raster:
        assert raster.crs.to_epsg() == 32643 and raster.read(1).shape == (32, 32)
    exported = candidates(manifest, inference_dir, tmp_path / "outputs", minimum_area_m2=0)
    assert Path(exported["geojson"]).is_file() and Path(exported["csv"]).is_file()
    assert len(polygons_only(GeometryCollection([Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]), LineString([(0, 0), (1, 1)])]))) == 1


def test_ranked_polygon_is_valid_and_in_wgs84(tmp_path):
    folder = tmp_path / "inference" / "tile"
    folder.mkdir(parents=True)
    mask = np.zeros((1, 32, 32), dtype=np.uint8)
    mask[:, 10:20, 10:20] = 1
    score = np.zeros((1, 32, 32), dtype=np.float32)
    score[:, 10:20, 10:20] = .9
    _tiff(folder / "change_mask.tif", mask)
    _tiff(folder / "change_probability.tif", score)
    info = {"model_id": "synthetic-only", "threshold": .5,
            "outputs": [{"tile_id": "tile", "mask_tif": str(folder / "change_mask.tif"),
                         "probability_tif": str(folder / "change_probability.tif")}]}
    (tmp_path / "inference" / "inference.json").write_text(json.dumps(info))
    row = {"tile_id": "tile", "source_pair_id": "synthetic", "before_year": "2022", "after_year": "2023",
           "before_geotiff": "synthetic-before", "after_geotiff": "synthetic-after"}
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row.keys())
        writer.writeheader()
        writer.writerow(row)
    result = candidates(manifest, tmp_path / "inference", tmp_path / "outputs", minimum_area_m2=900)
    assert result["candidate_count"] == 1
    feature = json.loads(Path(result["geojson"]).read_text())["features"][0]
    assert feature["properties"]["area_m2"] == pytest.approx(10000)
    assert feature["properties"]["model_score_mean"] == pytest.approx(.9)
    assert 70 < feature["properties"]["centroid_longitude"] < 80
    assert 15 < feature["properties"]["centroid_latitude"] < 25
