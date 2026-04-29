"""
stac_manager.py

Модуль для управления STAC запросами. Обеспечивает поиск и загрузку
спутниковых данных (Sentinel-2 L2A и др.) с учетом временных периодов,
облачности и интересующих каналов.
"""
import os
import sys

# Обход кириллических путей на Windows (GDAL)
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

import pystac_client
import planetary_computer
import numpy as np
import stackstac
from typing import List, Dict, Optional

from core.satellite_interface import BaseSatelliteFetcher

class StacManager(BaseSatelliteFetcher):
    def __init__(self, stac_url: str = "https://planetarycomputer.microsoft.com/api/stac/v1", collection: str = "sentinel-2-l2a"):
        self.stac_url = stac_url
        self.collection = collection
        self.catalog = pystac_client.Client.open(self.stac_url, modifier=planetary_computer.sign_inplace)

    def find_items(self, bbox: list, time_period: str, max_cloud_cover: float, limit: int = 5) -> List[dict]:
        """
        Ищет сцены по заданному Bounding Box и временному периоду.
        time_period: строка формата 'YYYY-MM-DD/YYYY-MM-DD'
        """
        print(f"Поиск сцен в STAC API ({self.collection}) за {time_period}...")
        search = self.catalog.search(
            collections=[self.collection],
            bbox=bbox,
            datetime=time_period,
            query={"eo:cloud_cover": {"lt": max_cloud_cover}},
            sortby="-datetime",
            max_items=limit
        )
        items = list(search.items())
        print(f"  Найдено сцен: {len(items)}")
        return items

    def find_latest_item(self, bbox: list, time_period: str, max_cloud_cover: float):
        items = self.find_items(bbox, time_period, max_cloud_cover, limit=1)
        if not items:
            raise RuntimeError("Не найдено ни одной сцены по заданным критериям.")
        item = items[0]
        date_str = item.datetime.strftime("%Y-%m-%d")
        print(f"  Выбрана сцена: {item.id} от {date_str} (Облачность: {item.properties.get('eo:cloud_cover', 'N/A'):.1f}%)")
        return item, date_str

    def _read_band_window(self, item, band_name: str, bbox: list):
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
            
            actual_bounds = [
                float(da.x.min()), float(da.y.min()),
                float(da.x.max()), float(da.y.max()),
            ]
            return arr, actual_bounds
        except Exception as e:
            print(f"\n    [Ошибка {band_name}]: {e}")
            return None, None

    def fetch_data(self, bbox: list, time_period: str, max_cloud_cover: float, bands: Optional[List[str]] = None) -> Dict:
        """
        Загружает данные для последней сцены в указанном периоде.
        """
        item, date_str = self.find_latest_item(bbox, time_period, max_cloud_cover)
        
        # Если bands не указаны, попробуем загрузить основные
        bands_to_load = bands if bands is not None else ["B04", "B03", "B02", "B08"]
        
        result = {
            "_metadata": {
                "item_id": item.id,
                "collection_id": item.collection_id,
                "date": date_str,
                "cloud_cover": item.properties.get("eo:cloud_cover"),
                "actual_bounds": None
            }
        }
        
        print(f"\nЗагрузка {len(bands_to_load)} каналов для bbox={bbox}...")
        for band in bands_to_load:
            print(f"  Канал {band}...", end=" ")
            data, actual_bounds = self._read_band_window(item, band, bbox)
            if data is not None:
                print(f"OK ({data.shape})")
                result[band] = data
                if result["_metadata"]["actual_bounds"] is None:
                    result["_metadata"]["actual_bounds"] = actual_bounds
            else:
                print("пропуск")
        
        return result

    def get_tile_urls_dict(self, bbox: list, time_period: str, max_cloud_cover: float, assets: str = "visual") -> dict:
        """
        Ищет сцены и формирует словарь дат и их STAC Tile URLs.
        Возвращает: { 'YYYY-MM-DD': 'tile_url' } (отсортировано по дате)
        """
        items = self.find_items(bbox, time_period, max_cloud_cover, limit=100)
        # Сортируем по дате по возрастанию
        items = sorted(items, key=lambda x: x.datetime)
        
        urls_dict = {}
        for item in items:
            date_str = item.datetime.strftime("%Y-%m-%d")
            # Если в один день несколько пролетов, берем первый (или можно дописывать время, но для простоты день)
            if date_str not in urls_dict:
                tile_url = f"https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x?collection={self.collection}&item={item.id}&assets={assets}&format=png"
                urls_dict[date_str] = tile_url
                
        print(f"Сформировано {len(urls_dict)} уникальных слоев по датам.")
        return urls_dict
