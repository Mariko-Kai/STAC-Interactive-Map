import io
import time
from datetime import datetime, timedelta

import numpy as np
from matplotlib.colors import Normalize
from matplotlib.figure import Figure

from s5p import (
    estimate_seconds,
    get_product,
    is_cached,
    observe_run,
    read_swaths,
    search_is_cached,
    search_s5p,
)

SEARCH_WINDOW_DAYS = 7
OUTPUT_WIDTH = 1024
MAX_OUTPUT_HEIGHT = 2048
MAX_LAT = 85.05


def mercator_y(lat):
    lat = np.clip(lat, -MAX_LAT, MAX_LAT)
    return np.degrees(np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)))


def _item_date(item):
    return item.properties["datetime"][:10]


def _window(date_str):
    target = datetime.strptime(date_str, "%Y-%m-%d")
    start = (target - timedelta(days=SEARCH_WINDOW_DAYS)).strftime("%Y-%m-%d")
    end = (target + timedelta(days=SEARCH_WINDOW_DAYS)).strftime("%Y-%m-%d")
    return target, start, end


def day_items(date_str, product, bbox):
    target, start, end = _window(date_str)
    items = search_s5p(product, bbox, start, end)
    if not items:
        return None, []
    best = min(
        {_item_date(it) for it in items},
        key=lambda d: (abs((datetime.strptime(d, "%Y-%m-%d") - target).days), d),
    )
    return best, [it for it in items if _item_date(it) == best]


def estimate_overlay(date_str, product, bbox):
    _, start, end = _window(date_str)
    searched = search_is_cached(product, bbox, start, end)
    day, items = day_items(date_str, product, bbox)
    result = estimate_seconds(items, get_product(product)["variable"], searched)
    result["date"] = day
    return result


def _rows_in_bbox(lon, lat, bbox, margin=1.0):
    west, south, east, north = bbox
    inside = (
        (lon >= west - margin) & (lon <= east + margin) &
        (lat >= south - margin) & (lat <= north + margin)
    )
    rows = np.flatnonzero(inside.any(axis=1))
    if rows.size == 0:
        return None
    return slice(max(rows[0] - 1, 0), rows[-1] + 2)


def _output_size(bbox):
    west, south, east, north = bbox
    aspect = (mercator_y(north) - mercator_y(south)) / max(east - west, 1e-9)
    height = int(round(OUTPUT_WIDTH * aspect))
    return OUTPUT_WIDTH, max(64, min(height, MAX_OUTPUT_HEIGHT))


def render_png(swaths, bbox, product_info):
    width, height = _output_size(bbox)
    fig = Figure(figsize=(width / 100, height / 100), dpi=100)
    fig.patch.set_alpha(0.0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.set_xlim(bbox[0], bbox[2])
    ax.set_ylim(mercator_y(bbox[1]), mercator_y(bbox[3]))
    norm = Normalize(*product_info["range"], clip=True)
    drawn = 0
    for lon, lat, values in swaths:
        rows = _rows_in_bbox(lon, lat, bbox)
        if rows is None:
            continue
        ax.pcolormesh(
            lon[rows], mercator_y(lat[rows]), np.ma.masked_invalid(values[rows]),
            cmap=product_info["cmap"], norm=norm, shading="auto",
        )
        drawn += 1
    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True)
    buf.seek(0)
    return buf, drawn


def render_overlay(date_str, product, bbox):
    product_info = get_product(product)
    day, items = day_items(date_str, product, bbox)
    started = time.monotonic()
    if not items:
        return None, None, "Нет данных Sentinel-5P за ±7 дней для этой области."
    items = [it for it in items if product_info["asset"] in it.assets]
    cached = sum(1 for it in items if is_cached(it, product_info["variable"]))
    read = read_swaths(items, product_info["asset"], product_info["variable"])
    if not read:
        return None, None, "Не удалось прочитать данные Sentinel-5P."
    buf, drawn = render_png([swath for _, swath in read], bbox, product_info)
    observe_run(len(items), len(items) - cached, cached, time.monotonic() - started)
    return buf, {"date": day, "granules": drawn}, None
