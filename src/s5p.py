import functools
import json
import logging
import math
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import aiohttp
import fsspec
import numpy as np
import planetary_computer as pc
import pystac_client
import xarray as xr

logger = logging.getLogger(__name__)

SWATH_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache", "s5p")
REMOTE_BLOCK_SIZE = 512 * 1024
SWATH_CACHE_MAX_BYTES = int(os.environ.get("STAC_S5P_CACHE_MB", "1024")) * 1024 * 1024
SEARCH_TTL_SECONDS = 1800
FETCH_WORKERS = 4
SLOW_FACTOR = 1.5

_http = fsspec.filesystem(
    "https",
    client_kwargs={"timeout": aiohttp.ClientTimeout(total=180, sock_read=30)},
)

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
S5P_COLLECTION = "sentinel-5p-l2-netcdf"
DEFAULT_PRODUCT = "L2__NO2___"

S5P_PRODUCTS = {
    "L2__NO2___": {
        "asset": "no2",
        "variable": "nitrogendioxide_tropospheric_column",
        "unit": "mol/m²",
        "label": "NO₂ (тропосферный)",
        "name": "Диоксид азота (NO₂)",
        "description": "Тропосферный столб NO₂: выхлопы транспорта, ТЭЦ, промышленность. Лучший индикатор городского загрязнения.",
        "cmap": "magma",
        "range": [0.0, 1.5e-4],
        "positive_only": True,
    },
    "L2__CO____": {
        "asset": "co",
        "variable": "carbonmonoxide_total_column",
        "unit": "mol/m²",
        "label": "CO (общий столб)",
        "name": "Угарный газ (CO)",
        "description": "Общий столб CO: неполное сгорание топлива и пожары. Держится в воздухе недели, поэтому виден перенос шлейфов.",
        "cmap": "magma",
        "range": [0.02, 0.05],
        "positive_only": True,
    },
    "L2__O3____": {
        "asset": "o3",
        "variable": "ozone_total_vertical_column",
        "unit": "mol/m²",
        "label": "O₃ (общий столб)",
        "name": "Озон (O₃)",
        "description": "Общий столб озона, в основном стратосферный озоновый слой. Приземный смог по нему почти не виден.",
        "cmap": "viridis",
        "range": [0.11, 0.16],
        "positive_only": True,
    },
    "L2__SO2___": {
        "asset": "so2",
        "variable": "sulfurdioxide_total_vertical_column",
        "unit": "mol/m²",
        "label": "SO₂ (общий столб)",
        "name": "Диоксид серы (SO₂)",
        "description": "Общий столб SO₂: угольные ТЭЦ, металлургия, вулканы. Сигнал слабый, для городов лучше смотреть средние за месяц.",
        "cmap": "YlOrRd",
        "range": [0.0, 5e-4],
        "positive_only": True,
    },
    "L2__CH4___": {
        "asset": "ch4",
        "variable": "methane_mixing_ratio_bias_corrected",
        "unit": "ppb",
        "label": "CH₄ (средняя доля в столбе)",
        "name": "Метан (CH₄)",
        "description": "Средняя доля метана в столбе воздуха: газовые месторождения, утечки, свалки. Много пропусков из-за облаков и снега.",
        "cmap": "plasma",
        "range": [1850.0, 1990.0],
        "positive_only": True,
    },
    "L2__HCHO__": {
        "asset": "hcho",
        "variable": "formaldehyde_tropospheric_vertical_column",
        "unit": "mol/m²",
        "label": "HCHO (тропосферный)",
        "name": "Формальдегид (HCHO)",
        "description": "Тропосферный столб формальдегида: индикатор летучих органических веществ и пожаров. Шумный, лучше усреднять.",
        "cmap": "YlOrBr",
        "range": [0.0, 2e-4],
        "positive_only": True,
    },
    "L2__AER_AI": {
        "asset": "aer-ai",
        "variable": "aerosol_index_354_388",
        "unit": "индекс",
        "label": "Аэрозольный индекс",
        "name": "Пыль и дым (аэрозольный индекс)",
        "description": "Индекс поглощающих аэрозолей: выше нуля — пыль или дым, около нуля и ниже — чистый воздух или облака. Хорошо видны пыльные бури.",
        "cmap": "PuOr_r",
        "range": [-2.0, 3.0],
        "positive_only": False,
    },
    "L2__AER_LH": {
        "asset": "aer-lh",
        "variable": "aerosol_mid_height",
        "unit": "м",
        "label": "Высота аэрозольного слоя",
        "name": "Высота слоя пыли и дыма",
        "description": "Средняя высота поглощающего аэрозольного слоя. Есть только там, где слой пыли или дыма плотный.",
        "cmap": "cividis",
        "range": [0.0, 6000.0],
        "positive_only": True,
    },
}


def get_product(product):
    return S5P_PRODUCTS.get(product, S5P_PRODUCTS[DEFAULT_PRODUCT])


@functools.lru_cache(maxsize=1)
def open_catalog():
    return pystac_client.Client.open(STAC_URL, modifier=pc.sign_inplace)


def _orbit(item):
    return item.id.rsplit("_", 1)[-1]


def prefer_nrti(items):
    nrti_orbits = {_orbit(it) for it in items if it.properties.get("s5p:processing_mode") == "NRTI"}
    return [
        it for it in items
        if it.properties.get("s5p:processing_mode") == "NRTI" or _orbit(it) not in nrti_orbits
    ]


def _cache_path(item_id, variable):
    return os.path.join(SWATH_CACHE_DIR, f"{item_id}__{variable}.npz")


def _load_cached(path):
    try:
        with np.load(path) as cached:
            return cached["lon"], cached["lat"], cached["values"]
    except (OSError, KeyError, ValueError):
        return None


def _store_cached(path, lon, lat, values):
    os.makedirs(SWATH_CACHE_DIR, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=SWATH_CACHE_DIR, suffix=".npz")
    try:
        with os.fdopen(fd, "wb") as tmp:
            np.savez_compressed(tmp, lon=lon, lat=lat, values=values)
        os.replace(tmp_path, path)
    except OSError:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def _fetch_swath(url, variable):
    with _http.open(url, block_size=REMOTE_BLOCK_SIZE, cache_type="blockcache") as remote:
        with xr.open_dataset(remote, engine="h5netcdf", group="PRODUCT") as ds:
            lon = ds["longitude"].isel(time=0).values
            lat = ds["latitude"].isel(time=0).values
            values = ds[variable].isel(time=0).values
    return lon, lat, values


class TimingModel:
    def __init__(self, path, defaults, weight=0.3):
        self._path = path
        self._weight = weight
        self._lock = threading.Lock()
        self._values = dict(defaults)
        try:
            with open(path, encoding="utf-8") as stored:
                self._values.update({k: float(v) for k, v in json.load(stored).items() if k in defaults})
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def get(self, key):
        with self._lock:
            return self._values[key]

    def observe(self, key, sample):
        with self._lock:
            current = max(self._values[key], 1e-3)
            sample = max(sample, 1e-3)
            self._values[key] = math.exp((1 - self._weight) * math.log(current) + self._weight * math.log(sample))
            snapshot = dict(self._values)
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(self._path), suffix=".json")
            with os.fdopen(fd, "w", encoding="utf-8") as tmp:
                json.dump(snapshot, tmp)
            os.replace(tmp_path, self._path)
        except OSError as exc:
            logger.warning("Could not store timing model: %s", exc)


timing = TimingModel(
    os.path.join(os.path.dirname(SWATH_CACHE_DIR), "s5p_timing.json"),
    {"search": 3.0, "granule_fetch": 3.5, "granule_cached": 0.1, "overhead": 0.5},
)

_search_cache = {}
_search_lock = threading.Lock()
_prune_lock = threading.Lock()


def _outer_bbox(bbox, step=0.5):
    west, south, east, north = bbox
    return [
        math.floor(west / step) * step,
        math.floor(south / step) * step,
        math.ceil(east / step) * step,
        math.ceil(north / step) * step,
    ]


def _search_key(product, bbox, date_from, date_to):
    return (product, tuple(_outer_bbox(bbox)), date_from, date_to)


def search_is_cached(product, bbox, date_from, date_to):
    key = _search_key(product, bbox, date_from, date_to)
    with _search_lock:
        hit = _search_cache.get(key)
    return bool(hit) and time.monotonic() - hit[0] < SEARCH_TTL_SECONDS


def search_s5p(product, bbox, date_from, date_to):
    key = _search_key(product, bbox, date_from, date_to)
    search_bbox = list(key[1])
    now = time.monotonic()
    with _search_lock:
        hit = _search_cache.get(key)
        if hit and now - hit[0] < SEARCH_TTL_SECONDS:
            return [it for it in hit[1] if intersects(it, bbox)]
    started = time.monotonic()
    search = open_catalog().search(
        collections=[S5P_COLLECTION],
        bbox=search_bbox,
        datetime=f"{date_from}T00:00:00Z/{date_to}T23:59:59Z",
        query={"s5p:product_type": {"eq": product}},
        limit=100,
    )
    items = prefer_nrti(list(search.items()))
    timing.observe("search", time.monotonic() - started)
    with _search_lock:
        if len(_search_cache) > 512:
            _search_cache.clear()
        _search_cache[key] = (now, items)
    return [it for it in items if intersects(it, bbox)]


def read_swaths(items, asset_key, variable):
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=min(FETCH_WORKERS, len(items))) as pool:
        futures = [pool.submit(read_swath, item, asset_key, variable) for item in items]
    results = []
    for item, future in zip(items, futures):
        try:
            results.append((item, future.result()))
        except Exception as exc:
            logger.warning("Could not read %s: %s", item.id, exc)
    return results


def estimate_seconds(items, variable, search_cached):
    cached = sum(1 for item in items if is_cached(item, variable))
    uncached = len(items) - cached
    seconds = (
        (0.0 if search_cached else timing.get("search"))
        + timing.get("overhead")
        + cached * timing.get("granule_cached")
        + uncached * timing.get("granule_fetch")
    )
    return {
        "granules": len(items),
        "cached": cached,
        "uncached": uncached,
        "seconds": round(seconds, 1),
        "seconds_high": round(seconds + uncached * timing.get("granule_fetch") * SLOW_FACTOR, 1),
    }


def observe_run(items_total, uncached, cached, elapsed):
    if items_total == 0:
        return
    if uncached:
        rest = max(elapsed - cached * timing.get("granule_cached") - timing.get("overhead"), 0.0)
        timing.observe("granule_fetch", rest / uncached)
    elif cached:
        rest = max(elapsed - timing.get("overhead"), 0.0)
        timing.observe("granule_cached", rest / cached)


def intersects(item, bbox):
    if not item.bbox:
        return True
    west, south, east, north = item.bbox
    return not (east < bbox[0] or west > bbox[2] or north < bbox[1] or south > bbox[3])


def is_cached(item, variable):
    return os.path.exists(_cache_path(item.id, variable))


def prune_cache(max_bytes=SWATH_CACHE_MAX_BYTES):
    if not _prune_lock.acquire(blocking=False):
        return
    try:
        entries = []
        with os.scandir(SWATH_CACHE_DIR) as it:
            for entry in it:
                if entry.is_file() and entry.name.endswith(".npz"):
                    stat = entry.stat()
                    entries.append((stat.st_mtime, stat.st_size, entry.path))
        total = sum(size for _, size, _ in entries)
        for _, size, path in sorted(entries):
            if total <= max_bytes:
                break
            try:
                os.remove(path)
                total -= size
            except OSError as exc:
                logger.warning("Could not evict %s: %s", path, exc)
    except FileNotFoundError:
        pass
    finally:
        _prune_lock.release()


def read_swath(item, asset_key, variable):
    path = _cache_path(item.id, variable)
    cached = _load_cached(path)
    if cached is not None:
        try:
            os.utime(path)
        except OSError:
            pass
        return cached
    lon, lat, values = _fetch_swath(item.assets[asset_key].href, variable)
    try:
        _store_cached(path, lon, lat, values)
        prune_cache()
    except OSError as exc:
        logger.warning("Could not cache swath %s: %s", path, exc)
    return lon, lat, values
