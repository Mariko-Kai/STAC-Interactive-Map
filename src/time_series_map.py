import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import config
from map_builder import InteractiveMapBuilder

def main():
    print("=" * 60)
    print("  Умная STAC Карта (Спутники, Пресеты, Время)")
    print(f"  BBox: {config.SENTINEL2_BBOX}")
    print("=" * 60)

    # Строим карту
    print("\nИнициализация карты...")
    builder = InteractiveMapBuilder(config.CENTER_LAT, config.CENTER_LON, zoom=11, tiles=None)

    # ШАГ 1: Динамический продвинутый слой STAC (самый низ)
    # Вся логика STAC API перенесена на сторону клиента (JavaScript)
    builder.add_advanced_stac_layer(
        bbox=config.SENTINEL2_BBOX,
        name="Динамический слой STAC"
    )

    # ШАГ 2: Слой справочной карты (накладываем поверх)
    builder.add_tile_layer(tiles="CartoDB positron", name="Слой справочной карты", opacity=0.4)

    # ШАГ 3: Контур города (самый верх)
    builder.add_vector_boundary(config.CITY_GEOJSON, name="Контур Города", color="#ffffff")

    # 3. Сохраняем
    out_path = os.path.join(config.OUTPUT_DIR, "advanced_stac_map.html")
    builder.save(out_path)
    print(f"\nОткройте в браузере: {out_path}")

if __name__ == "__main__":
    main()
