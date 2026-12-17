import io
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from PIL import Image
from werkzeug.utils import secure_filename

from netcdf_processor import render_overlay
from s5p import S5P_COLLECTION
from satellite_catalog import find_collection

PC_DATA_API = "https://planetarycomputer.microsoft.com/api/data/v1"
SAVE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "saved_layers")
TILE_SIZE = 256
MAX_ZOOM = 14
MAX_OUTPUT_SIDE = 4096
TILE_WORKERS = 8
EARTH_HALF_CIRCUMFERENCE = 20037508.342789244
SEARCH_ID = re.compile(r"^[A-Za-z0-9._-]{8,128}$")
SAFE_PARAMS = re.compile(r"^[A-Za-z0-9_.,;:=&%+~\-/()\[\]]*$")
WEB_MERCATOR_PRJ = (
    'PROJCS["WGS 84 / Pseudo-Mercator",GEOGCS["WGS 84",DATUM["WGS_1984",'
    'SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
    'UNIT["degree",0.0174532925199433]],PROJECTION["Mercator_1SP"],'
    'PARAMETER["central_meridian",0],PARAMETER["scale_factor",1],'
    'PARAMETER["false_easting",0],PARAMETER["false_northing",0],UNIT["metre",1]]'
)

_session = requests.Session()
_session.mount("https://", requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=TILE_WORKERS))


class DownloadError(Exception):
    pass


def _pixel(lon, lat, zoom):
    scale = TILE_SIZE * 2 ** zoom
    lat = max(min(lat, 85.05112878), -85.05112878)
    x = (lon + 180.0) / 360.0 * scale
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * scale
    return x, y


def _meters(lon, lat):
    lat = max(min(lat, 85.05112878), -85.05112878)
    x = lon * EARTH_HALF_CIRCUMFERENCE / 180.0
    y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * EARTH_HALF_CIRCUMFERENCE / math.pi
    return x, y


def choose_zoom(bbox, min_zoom, max_zoom=MAX_ZOOM):
    for zoom in range(max_zoom, min_zoom - 1, -1):
        x0, y0 = _pixel(bbox[0], bbox[3], zoom)
        x1, y1 = _pixel(bbox[2], bbox[1], zoom)
        if x1 - x0 <= MAX_OUTPUT_SIDE and y1 - y0 <= MAX_OUTPUT_SIDE:
            return zoom
    raise DownloadError(
        f"Зона слишком большая для этого источника: на масштабе {min_zoom} снимок шире {MAX_OUTPUT_SIDE} пикселей. "
        "Приблизьте карту или выделите меньшую область."
    )


def _fetch_tile(url):
    response = _session.get(url, timeout=60)
    if response.status_code in (204, 404):
        return None, response.status_code
    if response.status_code != 200:
        return None, response.status_code
    return Image.open(io.BytesIO(response.content)).convert("RGBA"), 200


def stitch_mosaic(searchid, collection, params, bbox, zoom):
    x0, y0 = _pixel(bbox[0], bbox[3], zoom)
    x1, y1 = _pixel(bbox[2], bbox[1], zoom)
    tx0, ty0 = int(x0 // TILE_SIZE), int(y0 // TILE_SIZE)
    tx1, ty1 = int((x1 - 1e-9) // TILE_SIZE), int((y1 - 1e-9) // TILE_SIZE)
    query = f"collection={collection}&{params}&format=png" if params else f"collection={collection}&format=png"
    tiles = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]
    urls = [
        f"{PC_DATA_API}/mosaic/{searchid}/tiles/WebMercatorQuad/{zoom}/{tx}/{ty}@1x?{query}"
        for tx, ty in tiles
    ]
    with ThreadPoolExecutor(max_workers=TILE_WORKERS) as pool:
        results = list(pool.map(_fetch_tile, urls))
    failures = [status for _, status in results if status not in (200, 204, 404)]
    if failures and len(failures) == len(results):
        raise DownloadError(f"Planetary Computer не отдал тайлы (HTTP {failures[0]}).")
    canvas = Image.new("RGBA", ((tx1 - tx0 + 1) * TILE_SIZE, (ty1 - ty0 + 1) * TILE_SIZE))
    for (tx, ty), (tile, _) in zip(tiles, results):
        if tile is not None:
            canvas.paste(tile, ((tx - tx0) * TILE_SIZE, (ty - ty0) * TILE_SIZE))
    left, top = round(x0 - tx0 * TILE_SIZE), round(y0 - ty0 * TILE_SIZE)
    right, bottom = round(x1 - tx0 * TILE_SIZE), round(y1 - ty0 * TILE_SIZE)
    return canvas.crop((left, top, max(right, left + 1), max(bottom, top + 1)))


def _write_georeference(png_path, bbox, width, height):
    west, north = _meters(bbox[0], bbox[3])
    east, south = _meters(bbox[2], bbox[1])
    pixel_w = (east - west) / width
    pixel_h = (north - south) / height
    stem = os.path.splitext(png_path)[0]
    with open(stem + ".pgw", "w", encoding="ascii") as world:
        world.write(f"{pixel_w}\n0\n0\n{-pixel_h}\n{west + pixel_w / 2}\n{north - pixel_h / 2}\n")
    with open(stem + ".prj", "w", encoding="ascii") as prj:
        prj.write(WEB_MERCATOR_PRJ)


def _target_path(*parts):
    os.makedirs(SAVE_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = secure_filename("_".join(p for p in parts if p) + f"_{stamp}.png") or f"layer_{stamp}.png"
    path = os.path.realpath(os.path.join(SAVE_DIR, name))
    if os.path.dirname(path) != os.path.realpath(SAVE_DIR):
        raise DownloadError("Недопустимое имя файла.")
    return path


def _preset_min_zoom(collection, preset):
    entry = collection["presets"].get(preset) if preset else None
    if entry and "min_zoom" in entry:
        return entry["min_zoom"]
    return collection["min_zoom"]


def save_layer_data(sat, label, bbox, product="", searchid=None, params=None, preset=None):
    collection = find_collection(sat)
    if collection is None:
        raise DownloadError("Неизвестная коллекция.")

    if sat == S5P_COLLECTION:
        buf, meta, err = render_overlay(label, product, bbox)
        if err:
            raise DownloadError(err)
        path = _target_path("s5p", product.strip("_"), meta["date"])
        image = Image.open(buf)
        image.save(path)
        _write_georeference(path, bbox, *image.size)
        return {"file": os.path.basename(path), "width": image.size[0], "height": image.size[1], "zoom": None}

    if not searchid or not SEARCH_ID.match(searchid):
        raise DownloadError("Нет идентификатора мозаики: сначала покажите слой на карте.")
    params = params or ""
    if len(params) > 2000 or not SAFE_PARAMS.match(params):
        raise DownloadError("Недопустимые параметры отрисовки.")
    zoom = choose_zoom(bbox, _preset_min_zoom(collection, preset))
    image = stitch_mosaic(searchid, sat, params, bbox, zoom)
    path = _target_path(sat, label, preset)
    image.save(path)
    _write_georeference(path, bbox, *image.size)
    return {"file": os.path.basename(path), "width": image.size[0], "height": image.size[1], "zoom": zoom}
