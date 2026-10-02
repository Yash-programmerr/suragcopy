"""Copy the archived 10 m Sentinel-2 RGB pairs into isolated native V1 storage.

These reference pairs are intentionally separate from highres/: MBCTD building
inference must not treat 10 m pixels as high-resolution building evidence.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "pairs"
YEARS = SOURCE / "model_dataset"
METADATA = SOURCE / "paired_tiles"
TARGET = ROOT / ".runtime-v1" / "storage" / "sentinel2-pairs" / "2022-2023"


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def main() -> None:
    before = {p.stem: p for p in (YEARS / "2022").glob("*.png")}
    after = {p.stem: p for p in (YEARS / "2023").glob("*.png")}
    if not before or before.keys() != after.keys():
        raise SystemExit("2022/2023 PNG pair names do not match")

    TARGET.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in sorted(before):
        source_meta = METADATA / name / "metadata.json"
        if not source_meta.is_file():
            raise SystemExit(f"Missing geospatial metadata for {name}")
        meta = json.loads(source_meta.read_text(encoding="utf-8"))
        if meta["width"] != 256 or meta["height"] != 256:
            raise SystemExit(f"Unexpected tile size for {name}")
        folder = TARGET / name
        folder.mkdir(exist_ok=True)
        hashes = {}
        for label, src in (("before", before[name]), ("after", after[name])):
            with Image.open(src) as image:
                image.verify()
            with Image.open(src) as image:
                if image.size != (256, 256) or image.mode != "RGB":
                    raise SystemExit(f"Invalid RGB tile: {src}")
            expected = digest(src)
            dst = folder / f"{label}.png"
            if not dst.exists() or digest(dst) != expected:
                shutil.copy2(src, dst)
            if digest(dst) != expected:
                raise SystemExit(f"Copy verification failed: {dst}")
            hashes[f"{label}_sha256"] = expected
        rows.append({
            "name": name,
            "before_year": 2022,
            "after_year": 2023,
            "crs": meta["crs"],
            "bounds": meta["bounds"],
            "pixel_resolution_m": 10,
            **hashes,
        })

    manifest = {
        "type": "sentinel2_10m_reference_pairs",
        "model_compatibility": "reference_only_not_for_highres_mbctd_detection",
        "count": len(rows),
        "pairs": rows,
    }
    (TARGET / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {len(rows)} paired tiles in {TARGET}")


if __name__ == "__main__":
    main()
