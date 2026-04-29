import pystac_client
import planetary_computer as pc
import xarray as xr
import io
import numpy as np
import matplotlib
matplotlib.use('Agg') # Исправление ошибки Tkinter в многопоточной среде Flask
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize

from datetime import datetime, timedelta

def generate_netcdf_overlay(date_str, product, bbox, collection="sentinel-5p-l2-netcdf"):
    """Универсальный рендерер для NetCDF-коллекций (Sentinel-5P и др.)
    
    Args:
        date_str: Желаемая дата (YYYY-MM-DD)
        product: Тип продукта (например L2__NO2___)
        bbox: Bounding box [west, south, east, north]
        collection: ID коллекции в STAC каталоге
    
    Returns:
        (BytesIO, None) при успехе или (None, error_message) при ошибке
    """
    # Search for the specific item in a +-7 days window
    target_date = datetime.strptime(date_str, "%Y-%m-%d")
    start_date = (target_date - timedelta(days=7)).strftime("%Y-%m-%d")
    end_date = (target_date + timedelta(days=7)).strftime("%Y-%m-%d")
    
    catalog = pystac_client.Client.open(
        "https://planetarycomputer.microsoft.com/api/stac/v1",
        modifier=pc.sign_inplace,
    )
    
    query_params = {}
    if collection == "sentinel-5p-l2-netcdf" and product:
        query_params = {"s5p:product_type": {"eq": product}}
    
    search = catalog.search(
        collections=[collection],
        bbox=bbox,
        datetime=f"{start_date}T00:00:00Z/{end_date}T23:59:59Z",
        query=query_params if query_params else None
    )
    
    items = list(search.items())
    if not items:
        return None, "No data found for this date range and region."
        
    # Find closest item
    def time_diff(item):
        item_time = datetime.strptime(item.properties["datetime"].split("T")[0], "%Y-%m-%d")
        return abs((item_time - target_date).days)
        
    items.sort(key=time_diff)
    item = items[0]
    
    # Extract asset key based on product
    asset_map = {
        "L2__NO2___": "no2",
        "L2__CO____": "co",
        "L2__O3____": "o3"
    }
    asset_key = asset_map.get(product, "no2")
    
    if asset_key not in item.assets:
        return None, f"Asset '{asset_key}' not found in item. Available: {list(item.assets.keys())}"
        
    url = item.assets[asset_key].href
    
    try:
        # Открываем NetCDF напрямую через xarray
        ds = xr.open_dataset(url, engine='h5netcdf', group='PRODUCT')
        
        # The variables are usually named same as asset key or specific names
        var_map = {
            "L2__NO2___": "nitrogendioxide_tropospheric_column",
            "L2__CO____": "carbonmonoxide_total_column",
            "L2__O3____": "ozone_total_vertical_column"
        }
        var_name = var_map.get(product)
        
        # Extract DataArray
        da = ds[var_name].isel(time=0)
            
        # We need to grid it or plot it as a scatter/pcolormesh because Sentinel-5P is swath data
        # To generate an image overlay, the simplest way is to plot it using matplotlib without axes
        lon = ds['longitude'].isel(time=0).values
        lat = ds['latitude'].isel(time=0).values
        val = da.values
        
        # Create a matplotlib figure to render the swath data into an image
        fig, ax = plt.subplots(figsize=(8, 8), dpi=100)
        fig.patch.set_alpha(0.0)
        ax.axis('off')
        
        # Set the limits to the requested BBOX (west, south, east, north)
        ax.set_xlim(bbox[0], bbox[2])
        ax.set_ylim(bbox[1], bbox[3])
        
        # Use appropriate color maps
        cmap_map = {
            "L2__NO2___": "magma",
            "L2__CO____": "magma",
            "L2__O3____": "viridis"
        }
        
        mesh = ax.pcolormesh(lon, lat, val, cmap=cmap_map.get(product, "magma"), shading='auto', alpha=0.6)
        
        # Save to PNG in memory
        buf = io.BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', pad_inches=0, transparent=True)
        plt.close(fig)
        buf.seek(0)
        
        return buf, None
            
    except Exception as e:
        return None, str(e)

# Обратная совместимость
generate_s5p_overlay = generate_netcdf_overlay
