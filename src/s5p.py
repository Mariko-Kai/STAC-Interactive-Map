import functools
import logging
import os
import tempfile

import aiohttp
import fsspec
import numpy as np
import planetary_computer as pc
import pystac_client
import xarray as xr

logger = logging.getLogger(__name__)

SWATH_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache", "s5p")
REMOTE_BLOCK_SIZE = 512 * 1024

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


def read_swath(item, asset_key, variable):
    path = _cache_path(item.id, variable)
    cached = _load_cached(path)
    if cached is not None:
        return cached
    lon, lat, values = _fetch_swath(item.assets[asset_key].href, variable)
    try:
        _store_cached(path, lon, lat, values)
    except OSError as exc:
        logger.warning("Could not cache swath %s: %s", path, exc)
    return lon, lat, values
