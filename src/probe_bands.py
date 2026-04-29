"""
probe_bands.py

Разведочный скрипт: находит последнюю сцену Sentinel-2 и выводит сводную 
таблицу по каждому каналу (мин/макс/среднее/форма) для оценки качества данных
перед основной визуализацией.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import config
from stac_manager import StacManager

# Описание каналов для вывода
BANDS_DESC = {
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
    "B12": "SWIR 2 (2190nm)"
}

def main():
    print("=" * 60)
    print("  Sentinel-2 L2A — зондирование каналов")
    print(f"  BBox: {config.SENTINEL2_BBOX}")
    print("=" * 60)

    manager = StacManager()
    time_period = "2023-01-01/2023-12-31"

    # Загружаем ВСЕ стандартные каналы
    bands_data = manager.fetch_data(
        bbox=config.SENTINEL2_BBOX,
        time_period=time_period,
        max_cloud_cover=30.0,
        bands=list(BANDS_DESC.keys())
    )

    meta = bands_data.pop("_metadata")
    print(f"\nМетаданные сцены:")
    print(f"  ID:          {meta['item_id']}")
    print(f"  Дата:        {meta['date']}")
    print(f"  Облачность:  {meta['cloud_cover']:.1f}%")

    print(f"\n{'Канал':<6} {'Описание':<35} {'Форма':<14} {'Мин':>10} {'Макс':>10} {'Среднее':>12}")
    print("-" * 90)
    import numpy as np
    for band_name, description in BANDS_DESC.items():
        arr = bands_data.get(band_name)
        if arr is None:
            print(f"{band_name:<6} {description:<35} {'—':<14}")
            continue
        mn  = np.nanmin(arr)
        mx  = np.nanmax(arr)
        avg = np.nanmean(arr)
        print(f"{band_name:<6} {description:<35} {str(arr.shape):<14} {mn:>10.1f} {mx:>10.1f} {avg:>12.2f}")

    print("\nГотово. Изучите таблицу и сообщите, какие каналы интересуют для растровой алгебры.")

if __name__ == "__main__":
    main()
