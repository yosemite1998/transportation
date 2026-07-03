from __future__ import annotations

import json
from pathlib import Path

import rasterio


SOURCE = Path(r"C:\项目文档\智能体试验\Transportation\hz_gaosu\hz_gaosu\hangzhou.tif")
PROTOTYPE_DIR = Path(__file__).resolve().parents[1]
ASSET_DIR = PROTOTYPE_DIR / "assets" / "optical"
OUT_FILE = PROTOTYPE_DIR / "data" / "optical-basemap.json"


def build() -> None:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    preview_path = ASSET_DIR / "hangzhou_visible_preview.jpg"

    with rasterio.open(SOURCE) as dataset:
        native_size = [dataset.width, dataset.height]
        max_side = 1800
        scale = min(max_side / dataset.width, max_side / dataset.height)
        out_width = max(1, int(dataset.width * scale))
        out_height = max(1, int(dataset.height * scale))
        data = dataset.read(
            indexes=[1, 2, 3],
            out_shape=(3, out_height, out_width),
        )
        bounds = [float(dataset.bounds.left), float(dataset.bounds.bottom), float(dataset.bounds.right), float(dataset.bounds.top)]
        crs = str(dataset.crs)

    from PIL import Image

    image = Image.merge("RGB", [Image.fromarray(data[i]) for i in range(3)])
    image.save(preview_path, "JPEG", quality=84, optimize=True, progressive=True)

    payload = {
        "basemap": {
            "id": "hangzhou_visible",
            "source": str(SOURCE),
            "preview": "./assets/optical/hangzhou_visible_preview.jpg",
            "bounds": [round(value, 8) for value in bounds],
            "nativeSize": native_size,
            "previewSize": [out_width, out_height],
            "crs": crs,
            "display": "RGB visible-light remote-sensing basemap preview",
        }
    }
    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {preview_path}")
    print(f"Wrote {OUT_FILE}")


if __name__ == "__main__":
    build()
