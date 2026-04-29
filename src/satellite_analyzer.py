"""
satellite_analyzer.py

Модуль для извлечения и анализа временных рядов (Time Series)
по выбранной области (вплоть до пикселя) из STAC API.
"""
import matplotlib.pyplot as plt
import numpy as np
import stackstac
from stac_manager import StacManager

class TimeSeriesAnalyzer:
    def __init__(self, stac_manager: StacManager):
        self.stac_manager = stac_manager

    def extract_ndvi_timeseries(self, bbox: list, time_period: str, max_cloud_cover: float = 30.0) -> dict:
        """
        Извлекает временной ряд NDVI для переданного Bounding Box.
        Если bbox - точка (min_lon==max_lon), извлекается для одного пикселя (через небольшое расширение).
        """
        min_lon, min_lat, max_lon, max_lat = bbox
        
        # Если задана точка, делаем минимальный bbox, чтобы stackstac не упал
        if min_lon == max_lon or min_lat == max_lat:
            delta = 0.0001
            min_lon -= delta
            max_lon += delta
            min_lat -= delta
            max_lat += delta
            
        items = self.stac_manager.find_items([min_lon, min_lat, max_lon, max_lat], time_period, max_cloud_cover, limit=50)
        
        if not items:
            print("Нет данных для построения временного ряда.")
            return {}

        # Сортируем по дате (по возрастанию) для правильного графика
        items = sorted(items, key=lambda x: x.datetime)
        
        print(f"Загрузка временного ряда (сцен: {len(items)})...")
        
        try:
            # Загружаем B04 (Red) и B08 (NIR)
            stack = stackstac.stack(
                items,
                assets=["B04", "B08"],
                bounds_latlon=[min_lon, min_lat, max_lon, max_lat],
                epsg=4326,
                chunksize=256
            )
            
            # Вычисляем NDVI: (NIR - Red) / (NIR + Red)
            # stack содержит размерности (time, band, y, x)
            red = stack.sel(band="B04").astype(float)
            nir = stack.sel(band="B08").astype(float)
            
            ndvi = (nir - red) / (nir + red)
            
            # Усредняем по пространству (y, x), чтобы получить 1 значение на дату
            # Для одного пикселя это просто значение пикселя
            ndvi_mean = ndvi.mean(dim=["y", "x"]).compute()
            
            dates = [item.datetime.strftime("%Y-%m-%d") for item in items]
            values = ndvi_mean.values.tolist()
            
            return {"dates": dates, "ndvi": values}
        except Exception as e:
            print(f"Ошибка при вычислении временного ряда: {e}")
            return {}

    def plot_timeseries(self, timeseries_data: dict, save_path: str = None):
        if not timeseries_data or not timeseries_data.get("dates"):
            print("Нет данных для отрисовки.")
            return
            
        dates = timeseries_data["dates"]
        values = timeseries_data["ndvi"]
        
        plt.figure(figsize=(12, 6))
        plt.plot(dates, values, marker='o', linestyle='-', color='g', label='Средний NDVI')
        plt.title("Временной ряд NDVI")
        plt.xlabel("Дата")
        plt.ylabel("NDVI")
        plt.grid(True)
        plt.xticks(rotation=45)
        plt.legend()
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path)
            print(f"График временного ряда сохранен: {save_path}")
        else:
            plt.show()
