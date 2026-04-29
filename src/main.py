import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np
import config
from map_builder import InteractiveMapBuilder
from stac_manager import StacManager

def main():
    print("Инициализация платформы построения интерактивных карт...")
    
    # 1. Создаем ядро карты
    builder = InteractiveMapBuilder(config.CENTER_LAT, config.CENTER_LON, zoom=config.DEFAULT_ZOOM)
    
    # 2. Добавляем контур города из локального закэшированного файла
    builder.add_vector_boundary(config.CITY_GEOJSON, name="Контур Города")
    
    # 3. Указываем Bounding Box
    builder.add_bbox_rectangle(config.SENTINEL2_BBOX, name="Область Анализа", color="#0000ff")
    
    # 4. Загружаем реальные спутниковые данные (B04 и B08 для NDVI)
    print("Загрузка спутниковых данных через STAC API...")
    manager = StacManager()
    time_period = "2023-05-01/2023-09-30"
    
    try:
        data = manager.fetch_data(
            bbox=config.SENTINEL2_BBOX,
            time_period=time_period,
            max_cloud_cover=20.0,
            bands=["B04", "B08"]
        )
        
        red = data["B04"]
        nir = data["B08"]
        actual_bounds = data["_metadata"]["actual_bounds"]
        
        # Расчет NDVI
        print("Вычисление NDVI...")
        ndvi = (nir - red) / (nir + red + 1e-8)
        
        # Для отрисовки через add_raster_layer нужны матрицы lon, lat
        # Мы сгенерируем их на основе actual_bounds и shape матрицы
        min_lon, min_lat, max_lon, max_lat = actual_bounds
        h, w = ndvi.shape
        lon = np.linspace(min_lon, max_lon, w)
        lat = np.linspace(max_lat, min_lat, h) # Верхняя левая точка
        LON, LAT = np.meshgrid(lon, lat)
        
        builder.add_raster_layer(
            val_matrix=ndvi, 
            lon_matrix=LON, 
            lat_matrix=LAT, 
            bbox=actual_bounds, 
            name=f"NDVI ({data['_metadata']['date']})", 
            cmap='RdYlGn',
            opacity=0.6,
            vmin=-0.5,
            vmax=0.8
        )
    except Exception as e:
        print(f"Не удалось загрузить реальные данные, ошибка: {e}")

    # 5. Сохраняем в HTML
    out_path = os.path.join(config.OUTPUT_DIR, "interactive_map.html")
    builder.save(out_path)
    print(f"\nОткройте в браузере: {out_path}")

if __name__ == "__main__":
    main()
