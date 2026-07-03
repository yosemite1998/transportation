from __future__ import annotations

import json
from pathlib import Path

from PIL import Image


SOURCE_DIR = Path(r"C:\项目文档\智能体试验\Transportation\原始像素单瓦片\原始像素单瓦片")
PROTOTYPE_DIR = Path(__file__).resolve().parents[1]
ASSET_DIR = PROTOTYPE_DIR / "assets" / "sar"
OUT_FILE = PROTOTYPE_DIR / "data" / "sar-overlays.json"


def build() -> None:
    Image.MAX_IMAGE_PIXELS = None
    manifest = json.loads((SOURCE_DIR / "native_manifest.json").read_text(encoding="utf-8"))
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    overlays = []
    for item in manifest:
        src_name = Path(item["source"]).with_suffix("").name
        source_png = SOURCE_DIR / f"{src_name}_sar_overlay_native.png"
        preview_name = f"{src_name}_sar_preview.jpg"
        preview_path = ASSET_DIR / preview_name

        with Image.open(source_png) as image:
            image = image.convert("RGB")
            image.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
            image.save(preview_path, "JPEG", quality=82, optimize=True, progressive=True)

        overlays.append(
            {
                "id": src_name,
                "source": item["source"],
                "preview": f"./assets/sar/{preview_name}",
                "bounds": item["bounds_lonlat"],
                "nativeSize": [item["width"], item["height"]],
                "previewSize": list(Image.open(preview_path).size),
                "pixelSize": item["pixel_size"],
                "overlayHighwayLines": item["overlay_highway_lines"],
                "display": item["display"],
            }
        )
        print(f"Built {preview_name}")

    OUT_FILE.write_text(json.dumps({"overlays": overlays}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_FILE}")


if __name__ == "__main__":
    build()
