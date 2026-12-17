import logging
import time

import numpy as np
from matplotlib.figure import Figure

from s5p import (
    DEFAULT_PRODUCT,
    estimate_seconds,
    get_product,
    is_cached,
    observe_run,
    read_swaths,
    search_is_cached,
    search_s5p,
)

MAX_GRANULES = 400

logger = logging.getLogger(__name__)

class PollutionAnalyzer:
    def __init__(self, product=DEFAULT_PRODUCT):
        self.product = product
        product_info = get_product(product)
        self.asset_key = product_info["asset"]
        self.var_name = product_info["variable"]
        self.unit = product_info["unit"]
        self.label = product_info["label"]
        self.positive_only = product_info["positive_only"]

    def get_timeseries(self, date_from, date_to, bbox=None, point=None, agg_method='mean'):
        """
        Извлекает временной ряд загрязнения.
        
        :param bbox: [min_lon, min_lat, max_lon, max_lat] для агрегации по зоне.
        :param point: (lat, lon) для точечной выборки.
        :param agg_method: 'mean' (среднее по зоне), 'max' (максимум по зоне), 'p90' (90-й перцентиль).
        """
        if not bbox and not point:
            raise ValueError("Необходимо указать либо bbox, либо point")

        items = self._items(date_from, date_to, bbox, point)
        if not items:
            return {"dates": [], "values": [], "message": "Нет данных"}
        if len(items) > MAX_GRANULES:
            raise ValueError(
                f"Слишком много снимков ({len(items)}, предел {MAX_GRANULES}). Сократите период или зону."
            )

        dates, values = [], []
        cached = sum(1 for it in items if is_cached(it, self.var_name))
        started = time.monotonic()
        swaths = read_swaths(items, self.asset_key, self.var_name)
        observe_run(len(items), len(items) - cached, cached, time.monotonic() - started)

        for item, (lon_arr, lat_arr, val_arr) in swaths:
            item_date = item.properties.get("datetime").split("T")[0]
            
            try:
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
                    zone_vals = zone_vals[~np.isnan(zone_vals)]
                    if self.positive_only:
                        zone_vals = zone_vals[zone_vals > 0]
                    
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

                if not np.isnan(val) and (val > 0 or not self.positive_only):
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

    def _search_bbox(self, bbox, point):
        return bbox if bbox else [point[1]-0.5, point[0]-0.5, point[1]+0.5, point[0]+0.5]

    def _items(self, date_from, date_to, bbox, point):
        found = search_s5p(self.product, self._search_bbox(bbox, point), date_from, date_to)
        found = [it for it in found if self.asset_key in it.assets]
        return sorted(found, key=lambda x: x.properties.get("datetime"))

    def estimate(self, date_from, date_to, bbox=None, point=None):
        search_bbox = self._search_bbox(bbox, point)
        searched = search_is_cached(self.product, search_bbox, date_from, date_to)
        items = self._items(date_from, date_to, bbox, point)
        result = estimate_seconds(items, self.var_name, searched)
        result["limit"] = MAX_GRANULES
        return result

    def plot_chart(self, data_dict, save_path=None):
        """Отрисовывает или сохраняет диаграмму"""
        if not data_dict.get("dates"):
            print("Нет данных для построения графика.")
            return

        fig = Figure(figsize=(10, 5))
        ax = fig.add_subplot()
        ax.plot(data_dict["dates"], data_dict["values"], marker='o', color='#e53935', linestyle='-', linewidth=2)
        
        ax.set_title(f"{self.label} ({data_dict['agg_method']})")
        ax.set_ylabel(self.unit)
        ax.grid(True, linestyle='--', alpha=0.7)
        ax.tick_params(axis='x', labelrotation=45)
        fig.tight_layout()

        if save_path:
            fig.savefig(save_path)
            logger.info("Диаграмма сохранена: %s", save_path)
        return fig
