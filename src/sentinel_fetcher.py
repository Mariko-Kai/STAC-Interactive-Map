"""
sentinel_fetcher.py

Модуль для поиска и загрузки данных Sentinel-2 L2A через STAC API
(Microsoft Planetary Computer). Работает с Cloud Optimized GeoTIFF (COG),
скачивая только нужный пространственный фрагмент (window read) без
полной загрузки сцены 1 ГБ.
"""
import os
import sys

# ── Обход кириллических путей на Windows ────────────────────────────────────
# GDAL инициализируется при первом import rasterio и ищет GDAL_DATA / PROJ_DATA
# по пути venv. Если путь содержит кириллицу — GDAL падает с UnicodeDecodeError.
# Решение: принудительно задаём эти переменные через ASCII-совместимый путь
# (short 8.3 name), получая его через GetShortPathName WinAPI.
if sys.platform == "win32":
    import ctypes
    def _short_path(long_path: str) -> str:
        buf = ctypes.create_unicode_buffer(512)
        ctypes.windll.kernel32.GetShortPathNameW(long_path, buf, 512)
        return buf.value or long_path

    _venv = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "venv"))
    _gdal = os.path.join(_venv, "Lib", "site-packages", "rasterio", "gdal_data")
    _proj = os.path.join(_venv, "Lib", "site-packages", "rasterio", "proj_data")
    if os.path.exists(_gdal):
        os.environ["GDAL_DATA"] = _short_path(_gdal)
    if os.path.exists(_proj):
        os.environ["PROJ_DATA"] = _short_path(_proj)
        os.environ["PROJ_LIB"]  = os.environ["PROJ_DATA"]
# ─────────────────────────────────────────────────────────────────────────────

import pystac_client
import planetary_computer
import numpy as np
import stackstac
import rasterio
from rasterio.crs import CRS

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"

# Стандартные каналы Sentinel-2 L2A с описаниями
BANDS = {
    "B01": "Coastal aerosol (443nm)",
    "B02": "Blue (490nm)",
    "B03": "Green (560nm)",
    "B04": "Red (665nm)",
    "B05": "Red Edge 1 (705nm)",
    "B06": "Red Edge 2 (740nm)",
    "B07": "Red Edge 3 (783nm)",
    "B08": "NIR (842nm)",
    "B8A": "Narrow NIR (865nm)",
    "B09": "Water vapour (945nm)",
    "B11": "SWIR 1 (1610nm)",
    "B12": "SWIR 2 (2190nm)",
    "SCL": "Scene Classification Layer",
}


def find_latest_item(bbox: list, max_cloud_cover: float = 30.0) -> tuple:
    """
    Ищет самую последнюю сцену Sentinel-2 по заданному Bounding Box
    с облачностью ниже порогового значения.
    
    Возвращает (item, date_str).
    """
    catalog = pystac_client.Client.open(STAC_URL, modifier=planetary_computer.sign_inplace)

    print(f"Поиск последней сцены Sentinel-2 L2A (облачность < {max_cloud_cover}%)...")
    search = catalog.search(
        collections=[COLLECTION],
        bbox=bbox,
        query={"eo:cloud_cover": {"lt": max_cloud_cover}},
        sortby="-datetime",   # Сначала самые свежие
        max_items=1
    )
    
    items = list(search.items())
    if not items:
        raise RuntimeError("Не найдено ни одной сцены по заданным критериям.")
    
    item = items[0]
    date_str = item.datetime.strftime("%Y-%m-%d")
    print(f"  Найдена сцена: {item.id}")
    print(f"  Дата: {date_str}")
    print(f"  Облачность: {item.properties.get('eo:cloud_cover', 'N/A'):.1f}%")
    return item, date_str


def read_band_window(item, band_name: str, bbox: list):
    """
    Считывает один канал через stackstac без локального файла.
    Возвращает (2D float32 array, actual_bounds).
    actual_bounds = [min_lon, min_lat, max_lon, max_lat] — реальные координаты
    данных из xarray, а не запрошенный bbox.
    """
    if band_name not in item.assets:
        return None, None
    
    min_lon, min_lat, max_lon, max_lat = bbox
    
    try:
        stack = stackstac.stack(
            [item],
            assets=[band_name],
            bounds_latlon=[min_lon, min_lat, max_lon, max_lat],
            epsg=4326,
        )
        da = stack.isel(time=0, band=0)
        arr = da.values.astype(np.float32)
        arr[arr == 0] = np.nan
        
        # Извлекаем реальные геокоординаты из xarray DataArray
        actual_bounds = [
            float(da.x.min()),  # min_lon
            float(da.y.min()),  # min_lat
            float(da.x.max()),  # max_lon
            float(da.y.max()),  # max_lat
        ]
        return arr, actual_bounds
    except Exception as e:
        print(f"\n    [Ошибка {band_name}]: {e}")
        return None, None


def fetch_sentinel2_bands(bbox: list, max_cloud_cover: float = 30.0, bands: list = None) -> dict:
    """
    Главная функция. Ищет последнюю сцену и загружает указанные каналы.
    
    Args:
        bbox:             [min_lon, min_lat, max_lon, max_lat]
        max_cloud_cover:  Максимально допустимая облачность в %
        bands:            Список имен каналов, например ['B02','B03','B04','B08'].
                          Если None — загружаются все 13 каналов.
    
    Returns:
        dict с ключами = имена каналов, значениями = 2D numpy массивы.
        Плюс специальный ключ '_metadata' с информацией о сцене.
    """
    item, date_str = find_latest_item(bbox, max_cloud_cover)
    
    bands_to_load = bands if bands is not None else list(BANDS.keys())
    
    result = {"_metadata": {"item_id": item.id, "date": date_str,
                            "cloud_cover": item.properties.get("eo:cloud_cover"),
                            "actual_bounds": None}}
    
    print(f"\nЗагрузка {len(bands_to_load)} каналов для bbox={bbox}...")
    for band in bands_to_load:
        print(f"  Канал {band}: {BANDS.get(band, '?')}...", end=" ")
        data, actual_bounds = read_band_window(item, band, bbox)
        if data is not None:
            print(f"OK ({data.shape})")
            result[band] = data
            # Сохраняем actual_bounds из первого успешно загруженного канала
            if result["_metadata"]["actual_bounds"] is None:
                result["_metadata"]["actual_bounds"] = actual_bounds
        else:
            print("пропуск")
    
    return result
