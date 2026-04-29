import pystac_client
import planetary_computer as pc
import requests
import os
import shutil

def save_layer_data(sat, date_str, bbox, product, searchid=None, params=None, save_dir="data/saved_layers"):
    target_dir = os.path.join(save_dir, date_str)
    os.makedirs(target_dir, exist_ok=True)
    
    bbox_str = f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}"
    
    if sat == 'sentinel-5p-l2-netcdf':
        # Для S5P мы рендерим локально, поэтому обратимся к нашему же эндпоинту (или просто вызовем функцию)
        from netcdf_processor import generate_netcdf_overlay
        img_buf, err = generate_netcdf_overlay(date_str, product, bbox)
        if err or img_buf is None:
            return False, str(err), ""
            
        filename = f"{sat}_{date_str}_{product}.png"
        filepath = os.path.join(target_dir, filename)
        with open(filepath, 'wb') as f:
            f.write(img_buf.read())
        return True, "Успех", filepath

    else:
        # Для S2 и Landsat используем Planetary Computer Mosaic BBox Endpoint
        if not searchid:
            return False, "SearchID не предоставлен", ""
            
        # Запрашиваем PNG мозаики по BBOX
        url = f"https://planetarycomputer.microsoft.com/api/data/v1/mosaic/tiles/{searchid}/bbox/{bbox_str}.png"
        if params:
            url += f"?{params}"
            
        try:
            res = requests.get(url, stream=True)
            res.raise_for_status()
            
            filename = f"{sat}_{date_str}_mosaic.png"
            filepath = os.path.join(target_dir, filename)
            
            with open(filepath, 'wb') as f:
                for chunk in res.iter_content(chunk_size=8192):
                    f.write(chunk)
                    
            return True, "Успех", filepath
        except Exception as e:
            return False, str(e), ""
