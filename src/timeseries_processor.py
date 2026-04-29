"""
Модуль для извлечения временных рядов из Sentinel-5P NetCDF данных.
Для указанной точки и периода возвращает массив {date, value}.
"""
import pystac_client
import planetary_computer as pc
import xarray as xr
import numpy as np
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)

# Маппинг продуктов S5P → имя переменной в NetCDF
PRODUCT_MAP = {
    "L2__NO2___": {
        "asset": "no2",
        "variable": "nitrogendioxide_tropospheric_column",
        "unit": "mol/m²",
        "label": "NO₂ (тропосферный)"
    },
    "L2__CO____": {
        "asset": "co",
        "variable": "carbonmonoxide_total_column",
        "unit": "mol/m²",
        "label": "CO (общий столб)"
    },
    "L2__O3____": {
        "asset": "o3",
        "variable": "ozone_total_vertical_column",
        "unit": "mol/m²",
        "label": "O₃ (общий столб)"
    },
}


def get_timeseries(lat, lng, date_from, date_to, product="L2__NO2___"):
    """
    Извлекает временной ряд для указанной точки из Sentinel-5P данных.
    
    Args:
        lat: Широта точки
        lng: Долгота точки
        date_from: Начало периода (YYYY-MM-DD)
        date_to: Конец периода (YYYY-MM-DD)
        product: Тип продукта S5P (L2__NO2___, L2__CO____, L2__O3____)
    
    Returns:
        dict с полями: points[], product_info{}, point{lat, lng}
    """
    product_info = PRODUCT_MAP.get(product)
    if not product_info:
        return {"error": f"Unknown product: {product}", "points": []}
    
    # Поиск STAC items
    catalog = pystac_client.Client.open(
        "https://planetarycomputer.microsoft.com/api/stac/v1",
        modifier=pc.sign_inplace,
    )
    
    # Небольшой bbox вокруг точки (~0.5° в каждую сторону)
    delta = 0.5
    bbox = [lng - delta, lat - delta, lng + delta, lat + delta]
    
    search = catalog.search(
        collections=["sentinel-5p-l2-netcdf"],
        bbox=bbox,
        datetime=f"{date_from}T00:00:00Z/{date_to}T23:59:59Z",
        query={"s5p:product_type": {"eq": product}},
        limit=100
    )
    
    items = list(search.items())
    logger.info(f"Timeseries: found {len(items)} items for {product} at ({lat}, {lng})")
    
    if not items:
        return {
            "points": [],
            "product_info": {"label": product_info["label"], "unit": product_info["unit"]},
            "point": {"lat": lat, "lng": lng},
            "message": "No data found for this period"
        }
    
    # Сортируем по дате
    items.sort(key=lambda x: x.properties.get("datetime", ""))
    
    points = []
    asset_key = product_info["asset"]
    var_name = product_info["variable"]
    
    for item in items:
        if asset_key not in item.assets:
            continue
            
        item_date = item.properties.get("datetime", "").split("T")[0]
        url = item.assets[asset_key].href
        
        try:
            ds = xr.open_dataset(url, engine='h5netcdf', group='PRODUCT')
            da = ds[var_name].isel(time=0)
            lon_arr = ds['longitude'].isel(time=0).values
            lat_arr = ds['latitude'].isel(time=0).values
            val_arr = da.values
            
            # Найти ближайший пиксель к указанной точке
            dist = np.sqrt((lat_arr - lat)**2 + (lon_arr - lng)**2)
            min_idx = np.unravel_index(np.nanargmin(dist), dist.shape)
            
            value = float(val_arr[min_idx])
            pixel_dist_km = float(dist[min_idx]) * 111  # грубая оценка в км
            
            # Отсекаем слишком далёкие пиксели (>50 км)
            if pixel_dist_km > 50 or np.isnan(value) or value <= 0:
                ds.close()
                continue
            
            points.append({
                "date": item_date,
                "value": value,
                "distance_km": round(pixel_dist_km, 1)
            })
            
            ds.close()
            
        except Exception as e:
            logger.warning(f"Timeseries: skip item {item_date}: {e}")
            continue
    
    # Если несколько значений за одну дату — усредняем
    date_values = {}
    for p in points:
        d = p["date"]
        if d not in date_values:
            date_values[d] = []
        date_values[d].append(p["value"])
    
    averaged = [
        {"date": d, "value": round(np.mean(vals), 10)}
        for d, vals in sorted(date_values.items())
    ]
    
    return {
        "points": averaged,
        "product_info": {"label": product_info["label"], "unit": product_info["unit"]},
        "point": {"lat": lat, "lng": lng},
        "count": len(averaged)
    }
