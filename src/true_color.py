"""
true_color.py

Загружает каналы B04 (Red), B03 (Green), B02 (Blue) из Sentinel-2 L2A
и строит интерактивную True Color карту Ташкента.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import config
from map_builder import InteractiveMapBuilder
from stac_manager import StacManager

def main():
    print("=" * 60)
    print("  Sentinel-2 — True Color (Нативный рендеринг TileLayer)")
    print(f"  BBox: {config.SENTINEL2_BBOX}")
    print("=" * 60)

    # 1. Инициализируем менеджер и ищем последнюю сцену за период
    manager = StacManager()
    time_period = "2023-05-01/2023-09-30" # Пример периода (лето 2023)
    
    try:
        item, date_str = manager.find_latest_item(
            bbox=config.SENTINEL2_BBOX, 
            time_period=time_period, 
            max_cloud_cover=20.0
        )
    except RuntimeError as e:
        print(f"Ошибка: {e}")
        return

    # 2. Строим карту
    print("\nИнициализация карты...")
    builder = InteractiveMapBuilder(config.CENTER_LAT, config.CENTER_LON, zoom=12, tiles=None)

    # ШАГ 1: Спутниковые данные (самый низ)
    # Используем быстрый нативный рендеринг через STAC API (без скачивания гигабайтов!)
    builder.add_stac_tile_layer(
        item_id=item.id,
        collection_id=item.collection_id,
        name=f"1. Спутник Sentinel-2 ({date_str})",
        assets="visual" # True Color
    )

    # ШАГ 2: Слой карты (дороги/названия) - накладываем поверх
    builder.add_tile_layer(tiles="CartoDB positron", name="2. Слой карты (Справочный)", opacity=0.4)

    # ШАГ 3: Контур города (самый верх)
    builder.add_vector_boundary(config.CITY_GEOJSON, name="3. Контур Города", color="#ffffff")

    # 4. Сохраняем
    out_path = os.path.join(config.OUTPUT_DIR, "true_color_map.html")
    builder.save(out_path)
    print(f"\nОткройте в браузере: {out_path}")

if __name__ == "__main__":
    main()
