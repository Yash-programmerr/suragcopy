"""Attach local STAC source hashes to already staged scene manifests."""

from hashlib import sha256
import json

from app.core.storage import storage_root
from app.core.database import get_sync_session_factory
from app.models import Scene


def main():
    updates = []
    for path in sorted((storage_root() / "inbox").glob("*/manifest.json")):
        item_path = path.with_name("stac_item.json")
        if not item_path.is_file():
            continue
        manifest = json.loads(path.read_text(encoding="utf-8"))
        item = json.loads(item_path.read_text(encoding="utf-8"))
        if manifest["source_id"] != item["id"]:
            raise ValueError(f"STAC ID does not match {path}")
        canonical = json.dumps(item, sort_keys=True, separators=(",", ":")).encode()
        manifest.update({"source": next((link["href"] for link in item.get("links", []) if link.get("rel") == "self" and link.get("href")), "https://earth-search.aws.element84.com/v1/search"), "license": item.get("properties", {}).get("license") or "unspecified; verify source STAC collection terms", "stac_item_sha256": sha256(canonical).hexdigest()})
        path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        updates.append(manifest)
        print(path)
    with get_sync_session_factory()() as session:
        for manifest in updates:
            scene = session.query(Scene).filter(Scene.source_id == manifest["source_id"]).one_or_none()
            if scene:
                scene.manifest = {**scene.manifest, "source": manifest["source"], "license": manifest["license"], "stac_item_sha256": manifest["stac_item_sha256"]}
        session.commit()


if __name__ == "__main__":
    main()
