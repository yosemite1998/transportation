from __future__ import annotations

import io
import math
from pathlib import Path
from functools import lru_cache

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.windows import from_bounds


SOURCE = Path(r"C:\项目文档\智能体试验\Transportation\hz_gaosu\hz_gaosu\hangzhou.tif")
TILE_SIZE = 256
MAX_ZOOM = 7


@lru_cache(maxsize=1)
def raster_aspect() -> float:
    with rasterio.open(SOURCE) as dataset:
        return dataset.height / dataset.width


def tile_grid(z: int) -> tuple[int, int]:
    cols = 2**z
    rows = max(1, math.ceil(cols * raster_aspect()))
    return cols, rows


def render_tile(z: int, x: int, y: int) -> bytes:
    if z < 0 or z > MAX_ZOOM:
        raise ValueError("zoom out of range")

    cols, rows = tile_grid(z)
    if x < 0 or x >= cols or y < 0 or y >= rows:
        raise ValueError("tile out of range")

    with rasterio.open(SOURCE) as dataset:
        bounds = dataset.bounds
        width = bounds.right - bounds.left
        height = bounds.top - bounds.bottom
        west = bounds.left + width * (x / cols)
        east = bounds.left + width * ((x + 1) / cols)
        north = bounds.top - height * (y / rows)
        south = bounds.top - height * ((y + 1) / rows)
        window = from_bounds(west, south, east, north, dataset.transform)
        data = dataset.read(
            indexes=[1, 2, 3],
            window=window,
            out_shape=(3, TILE_SIZE, TILE_SIZE),
            resampling=Resampling.bilinear,
        )

    image = np.moveaxis(data, 0, -1)
    output = io.BytesIO()
    Image.fromarray(image, mode="RGB").save(output, format="JPEG", quality=86, optimize=True)
    return output.getvalue()


def render_view(west: float, south: float, east: float, north: float, width: int, height: int) -> bytes:
    width = max(256, min(1800, width))
    height = max(180, min(1260, height))
    if not west < east or not south < north:
        raise ValueError("invalid bounds")

    with rasterio.open(SOURCE) as dataset:
        bounds = dataset.bounds
        west = max(bounds.left, west)
        east = min(bounds.right, east)
        south = max(bounds.bottom, south)
        north = min(bounds.top, north)
        if not west < east or not south < north:
            raise ValueError("bounds outside raster")
        window = from_bounds(west, south, east, north, dataset.transform)
        data = dataset.read(
            indexes=[1, 2, 3],
            window=window,
            out_shape=(3, height, width),
            resampling=Resampling.bilinear,
        )

    image = np.moveaxis(data, 0, -1)
    output = io.BytesIO()
    Image.fromarray(image, mode="RGB").save(output, format="JPEG", quality=88, optimize=True)
    return output.getvalue()
