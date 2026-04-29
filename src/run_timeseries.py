import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import config
from stac_manager import StacManager
from satellite_analyzer import TimeSeriesAnalyzer

def main():
    print("=" * 60)
    print("  Sentinel-2 L2A — Временные ряды (Time Series NDVI)")
    print("=" * 60)

    # 1. Инициализация
    manager = StacManager()
    analyzer = TimeSeriesAnalyzer(manager)
    
    # Период для анализа (например, весь 2023 год)
    time_period = "2023-01-01/2023-12-31"
    
    # 2. Выбираем небольшую область (в данном случае центр города, практически 1 пиксель)
    lon, lat = config.CENTER_LON, config.CENTER_LAT
    
    # Для демонстрации возьмем координаты
    point_bbox = [lon, lat, lon, lat]
    print(f"Извлечение временного ряда для точки: {lon}, {lat}")
    print(f"Период: {time_period}")
    
    # 3. Извлекаем данные
    # Поставим допустимую облачность в 30% (над самим городом она может быть меньше)
    ts_data = analyzer.extract_ndvi_timeseries(bbox=point_bbox, time_period=time_period, max_cloud_cover=30.0)
    
    if not ts_data or not ts_data.get("dates"):
        print("Не удалось извлечь временной ряд.")
        return
        
    print(f"Успешно извлечено {len(ts_data['dates'])} наблюдений.")
    
    # 4. Отрисовка
    out_img = os.path.join(config.OUTPUT_DIR, "ndvi_timeseries.png")
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    analyzer.plot_timeseries(ts_data, save_path=out_img)

if __name__ == "__main__":
    main()
