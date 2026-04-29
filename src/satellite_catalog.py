"""
Параметризованный каталог спутниковых коллекций.
Содержит метаданные о категориях, коллекциях, каналах, пресетах и типах рендера.
"""

# Текстовые метки для типов рендера (без эмодзи)
RENDER_LABELS = {
    "mosaic_tiles": "Тайлы",
    "server_overlay": "NetCDF",
    "static_raster": "Статика",
}

# render_type:
#   mosaic_tiles   — TiTiler Mosaic API (XYZ тайлы через Leaflet)
#   server_overlay — Flask бэкенд рендерит NetCDF в PNG (ImageOverlay)
#   static_raster  — TiTiler Mosaic без datetime (фиксированные датасеты)

COLLECTIONS = [
    # ---- ОПТИКА ----
    {
        "id": "sentinel-2-l2a",
        "name": "Sentinel-2 L2A (10m)",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "render_label": "Тайлы",
        "stac_collection": "sentinel-2-l2a",
        "bands": ["B01","B02","B03","B04","B05","B06","B07","B08","B8A","B09","B11","B12"],
        "temporal": ["2015-06-27", None],
        "cloud_filter": True,
        "date_required": True,
        "custom_channels": True,
        "presets": {
            "true_color":  {"name": "True Color (RGB)",   "params": "assets=visual"},
            "false_color": {"name": "False Color (NIR)",  "params": "assets=B08&assets=B04&assets=B03"},
            "ndvi":        {"name": "NDVI",   "params": "expression=(B08-B04)/(B08%2BB04)&colormap_name=rdylgn&rescale=-1,1"},
            "custom":      {"name": "Custom Channels", "params": "custom"},
        }
    },
    {
        "id": "landsat-c2-l2",
        "name": "Landsat 8/9 C2 L2 (30m)",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "render_label": "Тайлы",
        "stac_collection": "landsat-c2-l2",
        "bands": ["red","green","blue","nir08","swir16","swir22","coastal","lwir11"],
        "temporal": ["1982-08-22", None],
        "cloud_filter": True,
        "date_required": True,
        "custom_channels": True,
        "presets": {
            "true_color":  {"name": "True Color",         "params": "assets=red&assets=green&assets=blue"},
            "false_color": {"name": "False Color (NIR)",  "params": "assets=nir08&assets=red&assets=green"},
            "ndvi":        {"name": "NDVI",               "params": "expression=(nir08-red)/(nir08%2Bred)&colormap_name=rdylgn&rescale=-1,1"},
            "custom":      {"name": "Custom Channels",    "params": "custom"},        }
    },
    {
        "id": "hls2-s30",
        "name": "HLS Sentinel-2 (30m)",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "render_label": "Тайлы",
        "stac_collection": "hls2-s30",
        "bands": ["B01","B02","B03","B04","B05","B06","B07","B08","B09","B10","B11","B12","Fmask"],
        "temporal": ["2020-01-01", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": True,
        "presets": {
            "true_color":  {"name": "True Color (RGB)",   "params": "assets=B04&assets=B03&assets=B02"},
            "false_color": {"name": "False Color (NIR)",  "params": "assets=B08&assets=B04&assets=B03"},
            "custom":      {"name": "Custom Channels",    "params": "custom"},                }
    },
    {
        "id": "landsat-c2-l1",
        "name": "Landsat C2 L1 (30m)",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "render_label": "Тайлы",
        "stac_collection": "landsat-c2-l1",
        "bands": ["red","green","blue","nir08","nir09","swir16","swir22","coastal","lwir","lwir11"],
        "temporal": ["1972-07-25", None],
        "cloud_filter": True,
        "date_required": True,
        "custom_channels": True,
        "presets": {
            "true_color":  {"name": "True Color",         "params": "assets=red&assets=green&assets=blue"},
            "false_color": {"name": "False Color (NIR)",  "params": "assets=nir08&assets=red&assets=green"},
            "custom":      {"name": "Custom Channels",    "params": "custom"},                }
    },

    # ---- АТМОСФЕРА ----
    {
        "id": "sentinel-5p-l2-netcdf",
        "name": "Sentinel-5P (Атмосфера)",
        "category": "atmosphere",
        "render_type": "server_overlay",
        "render_label": "NetCDF",
        "stac_collection": "sentinel-5p-l2-netcdf",
        "bands": [],
        "temporal": ["2018-04-30", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "presets": {
            "L2__NO2___": {"name": "Диоксид Азота (NO₂)", "product": "L2__NO2___"},
            "L2__CO____": {"name": "Угарный газ (CO)",     "product": "L2__CO____"},
            "L2__O3____": {"name": "Озон (O₃)",           "product": "L2__O3____"},
        }
    },

    # ---- РАДАР ----
    {
        "id": "sentinel-1-grd",
        "name": "Sentinel-1 GRD (SAR, 10m)",
        "category": "radar",
        "render_type": "mosaic_tiles",
        "render_label": "Тайлы",
        "stac_collection": "sentinel-1-grd",
        "bands": ["vv","vh","hh","hv"],
        "temporal": ["2014-10-10", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "presets": {
            "vv":       {"name": "VV поляризация",       "params": "assets=vv&rescale=0,250&colormap_name=gray"},
            "vh":       {"name": "VH поляризация",       "params": "assets=vh&rescale=0,250&colormap_name=gray"},
            "vv_vh":    {"name": "VV+VH (RGB)",          "params": "assets=vv&assets=vh&assets=vv&rescale=0,250"},
        }
    },

    # ---- РЕЛЬЕФ ----
    {
        "id": "cop-dem-glo-30",
        "name": "Copernicus DEM 30m",
        "category": "elevation",
        "render_type": "static_raster",
        "render_label": "Статика",
        "stac_collection": "cop-dem-glo-30",
        "bands": ["data"],
        "temporal": ["2021-04-22", "2021-04-22"],
        "cloud_filter": False,
        "date_required": False,
        "custom_channels": False,
        "presets": {
            "terrain":    {"name": "Рельеф (terrain)",   "params": "assets=data&colormap_name=terrain&rescale=-100,4000"},
            "grayscale":  {"name": "Оттенки серого",     "params": "assets=data&colormap_name=gray&rescale=-100,4000"},
        }
    },

    # ---- ЗЕМНОЕ ПОКРЫТИЕ ----
    {
        "id": "esa-worldcover",
        "name": "ESA WorldCover 2021 (10m)",
        "category": "landcover",
        "render_type": "static_raster",
        "render_label": "Статика",
        "stac_collection": "esa-worldcover",
        "bands": ["map"],
        "temporal": ["2020-01-01", "2021-12-31"],
        "cloud_filter": False,
        "date_required": False,
        "custom_channels": False,
        "presets": {
            "classification": {"name": "Классификация", "params": "assets=map"},
        }
    },
]


def get_catalog():
    """Возвращает полный каталог для отправки клиенту."""
    return {
        "collections": [
            {
                "id": c["id"],
                "name": c["name"],
                "category": c["category"],
                "render_type": c["render_type"],
                "render_label": c["render_label"],
                "bands": c["bands"],
                "temporal": c["temporal"],
                "cloud_filter": c["cloud_filter"],
                "date_required": c["date_required"],
                "custom_channels": c["custom_channels"],
                "presets": {
                    k: {key: val for key, val in v.items()}
                    for k, v in c["presets"].items()
                },
            }
            for c in COLLECTIONS
        ],
    }
