import pystac_client
import planetary_computer as pc
import xarray as xr
import numpy as np
import matplotlib
matplotlib.use('Agg')  # Исправление ошибки GUI/Tkinter в многопоточной среде Flask
import matplotlib.pyplot as plt
import os
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

class PollutionAnalyzer:
    def __init__(self, product="L2__NO2___"):
        self.product = product
        self.catalog = pystac_client.Client.open(
            "https://planetarycomputer.microsoft.com/api/stac/v1",
            modifier=pc.sign_inplace,
        )
        # Динамические настройки в зависимости от продукта S5P
        PRODUCT_MAP = {
            "L2__NO2___": {
                "asset": "no2",
                "variable": "nitrogendioxide_tropospheric_column",
                "unit": "mol/m²"
            },
            "L2__CO____": {
                "asset": "co",
                "variable": "carbonmonoxide_total_column",
                "unit": "mol/m²"
            },
            "L2__O3____": {
                "asset": "o3",
                "variable": "ozone_total_vertical_column",
                "unit": "mol/m²"
            },
        }
        
        config = PRODUCT_MAP.get(product, PRODUCT_MAP["L2__NO2___"])
        self.asset_key = config["asset"]
        self.var_name = config["variable"]
        self.unit = config["unit"]

    def get_timeseries(self, date_from, date_to, bbox=None, point=None, agg_method='mean'):
        """
        Извлекает временной ряд загрязнения.
        
        :param bbox: [min_lon, min_lat, max_lon, max_lat] для агрегации по зоне.
        :param point: (lat, lon) для точечной выборки.
        :param agg_method: 'mean' (среднее по зоне), 'max' (максимум по зоне), 'p90' (90-й перцентиль).
        """
        if not bbox and not point:
            raise ValueError("Необходимо указать либо bbox, либо point")

        # Если задана точка, делаем небольшой BBox для поиска в STAC
        search_bbox = bbox if bbox else [point[1]-0.5, point[0]-0.5, point[1]+0.5, point[0]+0.5]

        search = self.catalog.search(
            collections=["sentinel-5p-l2-netcdf"],
            bbox=search_bbox,
            datetime=f"{date_from}T00:00:00Z/{date_to}T23:59:59Z",
            query={"s5p:product_type": {"eq": self.product}},
            limit=100
        )
        
        items = sorted(list(search.items()), key=lambda x: x.properties.get("datetime"))
        if not items:
            return {"dates": [], "values": [], "message": "Нет данных"}

        dates, values = [], []

        for item in items:
            if self.asset_key not in item.assets:
                continue
                
            item_date = item.properties.get("datetime").split("T")[0]
            url = item.assets[self.asset_key].href
            
            try:
                # Открываем NetCDF
                with xr.open_dataset(url, engine='h5netcdf', group='PRODUCT') as ds:
                    da = ds[self.var_name].isel(time=0)
                    lon_arr = ds['longitude'].isel(time=0).values
                    lat_arr = ds['latitude'].isel(time=0).values
                    val_arr = da.values

                    if point:
                        # Точечная выборка (Nearest Neighbor)
                        lat, lng = point
                        dist = np.sqrt((lat_arr - lat)**2 + (lon_arr - lng)**2)
                        min_idx = np.unravel_index(np.nanargmin(dist), dist.shape)
                        val = float(val_arr[min_idx])
                        pixel_dist_km = float(dist[min_idx]) * 111  # грубая оценка в км
                        if pixel_dist_km > 50:
                            val = np.nan
                    else:
                        # Выборка по BBox (Пространственный фильтр)
                        min_lon, min_lat, max_lon, max_lat = bbox
                        mask = (
                            (lat_arr >= min_lat) & (lat_arr <= max_lat) &
                            (lon_arr >= min_lon) & (lon_arr <= max_lon)
                        )
                        zone_vals = val_arr[mask]
                        
                        # Убираем NaN и отрицательные аномалии
                        zone_vals = zone_vals[(~np.isnan(zone_vals)) & (zone_vals > 0)]
                        
                        if len(zone_vals) == 0:
                            continue

                        # Агрегация данных по зоне
                        if agg_method == 'mean':
                            val = float(np.mean(zone_vals))
                        elif agg_method == 'max':
                            val = float(np.max(zone_vals))
                        elif agg_method == 'p90':
                            val = float(np.percentile(zone_vals, 90))
                        else:
                            val = float(np.mean(zone_vals))

                    if not np.isnan(val) and val > 0:
                        dates.append(item_date)
                        values.append(val)

            except Exception as e:
                logger.warning(f"Ошибка чтения данных за {item_date}: {e}")
                continue

        # Усреднение дубликатов за один день (если несколько пролетов)
        daily_data = {}
        for d, v in zip(dates, values):
            daily_data.setdefault(d, []).append(v)
            
        final_dates = sorted(daily_data.keys())
        final_values = [np.mean(daily_data[d]) for d in final_dates]

        return {
            "product": self.product,
            "unit": self.unit,
            "agg_method": agg_method if bbox else "point",
            "dates": final_dates,
            "values": final_values
        }

    def plot_chart(self, data_dict, save_path=None):
        """Отрисовывает или сохраняет диаграмму"""
        if not data_dict.get("dates"):
            print("Нет данных для построения графика.")
            return

        plt.figure(figsize=(10, 5))
        plt.plot(data_dict["dates"], data_dict["values"], marker='o', color='#e53935', linestyle='-', linewidth=2)
        
        plt.title(f"Динамика загрязнения {self.product} ({data_dict['agg_method']})")
        plt.ylabel(self.unit)
        plt.grid(True, linestyle='--', alpha=0.7)
        plt.xticks(rotation=45)
        plt.tight_layout()

        if save_path:
            plt.savefig(save_path)
            print(f"Диаграмма сохранена: {save_path}")
        else:
            plt.show()

if __name__ == "__main__":
    # Запуск в независимом режиме (Independent mode)
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    import config #

    analyzer = PollutionAnalyzer()
    
    print("Извлечение данных NO2 для Ташкента (BBox)...")
    # Используем BBox из config.py
    result = analyzer.get_timeseries(
        date_from="2023-08-01", 
        date_to="2023-08-30", 
        bbox=config.SENTINEL2_BBOX, 
        agg_method="p90" # Используем 90-й перцентиль для выявления загрязненных участков
    )
    
    analyzer.plot_chart(result, save_path=os.path.join(config.OUTPUT_DIR, "no2_pollution_chart.png"))