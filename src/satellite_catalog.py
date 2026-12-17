"""
Параметризованный каталог спутниковых коллекций.
Содержит метаданные о категориях, коллекциях, каналах, пресетах и типах рендера.
"""
from urllib.parse import quote, unquote

from matplotlib import colormaps
from matplotlib.colors import to_hex

from s5p import S5P_COLLECTION, S5P_PRODUCTS

# render_type:
#   mosaic_tiles   — TiTiler Mosaic API (XYZ тайлы через Leaflet)
#   server_overlay — Flask бэкенд рендерит NetCDF в PNG (ImageOverlay)
#   static_raster  — TiTiler Mosaic без datetime (фиксированные датасеты)

CATEGORIES = [
    {"id": "optical", "name": "Снимки местности"},
    {"id": "atmosphere", "name": "Воздух и загрязнение"},
    {"id": "daily", "name": "Ежедневный обзор (MODIS)"},
    {"id": "radar", "name": "Радар: сквозь облака и ночью"},
    {"id": "landcover", "name": "Земной покров и вода"},
    {"id": "elevation", "name": "Рельеф"},
]

PC_GAMMA_S2 = "color_formula=Gamma RGB 3.7 Saturation 1.5 Sigmoidal RGB 15 0.35"
PC_GAMMA_LANDSAT = "color_formula=gamma RGB 2.7, saturation 1.5, sigmoidal RGB 15 0.55"


def legend(product, stops=7):
    cmap = colormaps[product["cmap"]]
    low, high = product["range"]
    return {
        "colors": [to_hex(cmap(i / (stops - 1))) for i in range(stops)],
        "min": low,
        "max": high,
        "unit": product["unit"],
    }


def pc_params(options):
    pairs = []
    for part in options.split("&"):
        key, _, value = part.partition("=")
        pairs.append(f"{key}={quote(unquote(value), safe=',')}")
    return "&".join(pairs)


def preset(name, description, options, min_zoom, datetime=None):
    item = {"name": name, "description": description, "params": pc_params(options), "min_zoom": min_zoom}
    if datetime:
        item["datetime"] = datetime
    return item


def custom_preset(min_zoom):
    return {
        "name": "Свои каналы",
        "description": "Выберите от одного до трёх каналов для красного, зелёного и синего.",
        "params": "custom",
        "min_zoom": min_zoom,
    }


def optical_presets(nir, red, green, blue, swir1, swir2, nir_narrow, gamma, min_zoom, nodata=True):
    nd = "nodata=0&" if nodata else ""
    return {
        "false_color": preset(
            "Ложные цвета (ближний ИК)",
            "Растительность ярко-красная, застройка серо-голубая. Удобно оценивать посевы и парки.",
            f"{nd}assets={nir}&assets={red}&assets={green}&{gamma}", min_zoom),
        "swir": preset(
            "Коротковолновый ИК",
            "Различает влажную и сухую почву, гари и горные породы.",
            f"{nd}assets={swir2}&assets={nir_narrow}&assets={red}&{gamma}", min_zoom),
        "agriculture": preset(
            "Сельское хозяйство",
            "Активная растительность ярко-зелёная, голая почва коричневая.",
            f"{nd}assets={swir1}&assets={nir}&assets={blue}&{gamma}", min_zoom),
        "ndvi": preset(
            "Индекс растительности (NDVI)",
            "От красного (нет растительности) до зелёного (густая растительность).",
            f"{nd}expression=({nir}-{red})/({nir}+{red})&rescale=-1,1&colormap_name=rdylgn&asset_as_band=true", min_zoom),
        "ndwi": preset(
            "Индекс влажности (NDWI)",
            "Синим — влажная растительность и вода, красным — сухие участки.",
            f"{nd}expression=({nir_narrow}-{swir1})/({nir_narrow}+{swir1})&rescale=-1,1&colormap_name=rdbu&asset_as_band=true", min_zoom),
        "atmo": preset(
            "Сквозь дымку",
            "Длинноволновые каналы почти не рассеиваются дымкой и смогом: видна поверхность под загрязнённым воздухом.",
            f"{nd}assets={swir2}&assets={swir1}&assets={nir_narrow}&{gamma}", min_zoom),
    }


def year_presets(years, name, description, options, min_zoom):
    return {
        str(year): preset(f"{name}, {year}", description, options, min_zoom, datetime=f"{year}-07-01T00:00:00Z")
        for year in years
    }


COLLECTIONS = [
    # ---- ОПТИКА ----
    {
        "id": "sentinel-2-l2a",
        "name": "Sentinel-2: снимки 10 м",
        "description": "Лучшие бесплатные снимки в видимом диапазоне: 10 м, новый снимок каждые 5 дней, с 2015 года. Атмосферная коррекция уже сделана.",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "bands": ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"],
        "temporal": ["2015-06-27", None],
        "cloud_filter": True,
        "date_required": True,
        "custom_channels": True,
        "min_zoom": 9,
        "presets": {
            "true_color": {
                "name": "Естественные цвета",
                "description": "Как видит глаз: готовый цветной снимок.",
                "params": "assets=visual",
                "min_zoom": 9,
            },
            **optical_presets("B08", "B04", "B03", "B02", "B11", "B12", "B8A", PC_GAMMA_S2, 9),
            "custom": custom_preset(9),
        },
    },
    {
        "id": "landsat-c2-l2",
        "name": "Landsat 8/9: снимки 30 м",
        "description": "30 м, снимок каждые 8 дней, архив с 1982 года. Есть тепловой канал: температура поверхности и острова тепла.",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "bands": ["red", "green", "blue", "nir08", "swir16", "swir22", "coastal", "lwir11"],
        "temporal": ["1982-08-22", None],
        "cloud_filter": True,
        "date_required": True,
        "custom_channels": True,
        "min_zoom": 8,
        "presets": {
            "true_color": preset("Естественные цвета", "Как видит глаз: красный, зелёный и синий каналы.",
                                 f"assets=red&assets=green&assets=blue&nodata=0&{PC_GAMMA_LANDSAT}", 8),
            **optical_presets("nir08", "red", "green", "blue", "swir16", "swir22", "nir08", PC_GAMMA_LANDSAT, 8),
            "thermal": preset("Температура поверхности", "Тепловой канал: светлее — горячее. Видны острова тепла и промзоны.",
                              "assets=lwir11&rescale=40000,50000&colormap_name=inferno&nodata=0", 8),
            "custom": custom_preset(8),
        },
    },
    {
        "id": "hls2-s30",
        "name": "HLS Sentinel-2: 30 м в сетке Landsat",
        "description": "Снимки Sentinel-2, приведённые к сетке и калибровке Landsat. Вместе с HLS Landsat дают снимок каждые 2–3 дня.",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "bands": ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B09", "B10", "B11", "B12", "Fmask"],
        "temporal": ["2020-01-01", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": True,
        "min_zoom": 8,
        "presets": {
            "true_color": preset("Естественные цвета", "Как видит глаз: красный, зелёный и синий каналы.",
                                 f"assets=B04&assets=B03&assets=B02&{PC_GAMMA_S2}", 8),
            **optical_presets("B08", "B04", "B03", "B02", "B11", "B12", "B8A", PC_GAMMA_S2, 9, nodata=False),
            "custom": custom_preset(8),
        },
    },
    {
        "id": "hls2-l30",
        "name": "HLS Landsat: 30 м в общей сетке",
        "description": "Снимки Landsat 8/9 в той же сетке, что и HLS Sentinel-2: их удобно сравнивать между собой и строить частые ряды.",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "bands": ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B09", "B10", "B11", "Fmask"],
        "temporal": ["2020-01-01", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": True,
        "min_zoom": 8,
        "presets": {
            "true_color": preset("Естественные цвета", "Как видит глаз: красный, зелёный и синий каналы.",
                                 f"assets=B04&assets=B03&assets=B02&nodata=0&{PC_GAMMA_S2}", 8),
            **optical_presets("B05", "B04", "B03", "B02", "B06", "B07", "B05", PC_GAMMA_S2, 9, nodata=False),
            "custom": custom_preset(8),
        },
    },
    {
        "id": "landsat-c2-l1",
        "name": "Landsat MSS: архив 1972–2013, 60 м",
        "description": "Самые старые снимки: Landsat 1–5, сканер MSS, 60 м. Синего канала нет, поэтому только ложные цвета. Для истории изменений, например Аральского моря.",
        "category": "optical",
        "render_type": "mosaic_tiles",
        "bands": ["green", "red", "nir08", "nir09"],
        "temporal": ["1972-07-25", "2013-01-07"],
        "cloud_filter": True,
        "date_required": True,
        "custom_channels": True,
        "min_zoom": 8,
        "presets": {
            "false_color": preset("Ложные цвета (ближний ИК)", "Растительность ярко-красная, вода тёмно-синяя, пустыня светлая.",
                                  "assets=nir08&assets=red&assets=green&nodata=0&color_formula=gamma RGB 2.6, saturation 1.0, sigmoidal RGB 14 0.5", 8),
            "ndvi": preset("Индекс растительности (NDVI)", "От красного (нет растительности) до зелёного (густая растительность).",
                           "nodata=0&expression=(nir08-red)/(nir08+red)&rescale=-1,1&colormap_name=rdylgn&asset_as_band=true", 8),
            "custom": custom_preset(8),
        },
    },

    # ---- АТМОСФЕРА ----
    {
        "id": S5P_COLLECTION,
        "name": "Sentinel-5P: газы и аэрозоли",
        "description": "Загрязнение воздуха над всей планетой раз в сутки, пиксель около 5 км. Карта строится на сервере по ближайшему к дате пролёту.",
        "category": "atmosphere",
        "render_type": "server_overlay",
        "bands": [],
        "temporal": ["2018-04-30", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 0,
        "presets": {
            key: {
                "name": p["name"],
                "description": p["description"],
                "product": key,
                "unit": p["unit"],
                "min_zoom": 0,
                "legend": legend(p),
            }
            for key, p in S5P_PRODUCTS.items()
        },
    },

    {
        "id": "modis-43A4-061",
        "name": "MODIS: цветной снимок 500 м",
        "description": "Безоблачная мозаика за 16 дней, 500 м, с 2000 года. Видна сразу вся Средняя Азия.",
        "category": "daily",
        "render_type": "mosaic_tiles",
        "bands": [],
        "temporal": ["2000-02-16", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 5,
        "presets": {
            "true_color": preset("Естественные цвета", "Как видит глаз, без облаков.",
                                 "assets=Nadir_Reflectance_Band1&assets=Nadir_Reflectance_Band4&assets=Nadir_Reflectance_Band3&rescale=0,2000", 5),
        },
    },
    {
        "id": "modis-13Q1-061",
        "name": "MODIS: растительность 250 м",
        "description": "Индексы растительности за 16 дней, 250 м, с 2000 года. Подходит для сезонной динамики полей и пастбищ.",
        "category": "daily",
        "render_type": "mosaic_tiles",
        "bands": [],
        "temporal": ["2000-02-18", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 5,
        "presets": {
            "ndvi": preset("Индекс растительности (NDVI)", "Зелёным — густая растительность, коричневым — её нет.",
                           "assets=250m_16_days_NDVI&exitwhenfull=False&skipcovered=False&colormap_name=modis-13A1|Q1", 5),
            "evi": preset("Улучшенный индекс (EVI)", "Как NDVI, но меньше насыщается в густой растительности и меньше зависит от почвы.",
                          "assets=250m_16_days_EVI&exitwhenfull=False&skipcovered=False&colormap_name=modis-13A1|Q1", 5),
        },
    },
    {
        "id": "modis-11A1-061",
        "name": "MODIS: температура поверхности 1 км",
        "description": "Температура земли, а не воздуха: ежедневно днём и ночью, 1 км, с 2000 года. Видны городские острова тепла.",
        "category": "daily",
        "render_type": "mosaic_tiles",
        "bands": [],
        "temporal": ["2000-02-24", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 5,
        "presets": {
            "day": preset("Днём", "Шкала от −18 °C (синий) до +37 °C (красный).",
                          "assets=LST_Day_1km&colormap_name=jet&rescale=255,310&unscale=True", 5),
            "night": preset("Ночью", "Ночью город остывает медленнее окрестностей, поэтому остров тепла заметнее.",
                            "assets=LST_Night_1km&colormap_name=jet&rescale=255,310&unscale=True", 5),
        },
    },
    {
        "id": "modis-14A1-061",
        "name": "MODIS: пожары 1 км",
        "description": "Ежедневные очаги пожаров и горения стерни, 1 км, с 2000 года.",
        "category": "daily",
        "render_type": "mosaic_tiles",
        "bands": [],
        "temporal": ["2000-02-18", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 5,
        "presets": {
            "fire": preset("Очаги пожаров", "Цвет показывает уверенность обнаружения огня.",
                           "assets=FireMask&asset_bidx=FireMask|1&colormap_name=modis-14A1|A2", 5),
        },
    },
    {
        "id": "modis-10A1-061",
        "name": "MODIS: снежный покров 500 м",
        "description": "Ежедневный снег, 500 м, с 2000 года. Видно, как тает снег в горах, питающих реки.",
        "category": "daily",
        "render_type": "mosaic_tiles",
        "bands": [],
        "temporal": ["2000-02-24", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 5,
        "presets": {
            "snow": preset("Снежный покров", "Чем ярче, тем больше доля снега в пикселе.",
                           "assets=NDSI_Snow_Cover&colormap_name=modis-10A1", 5),
        },
    },

    # ---- РАДАР ----
    {
        "id": "sentinel-1-rtc",
        "name": "Sentinel-1: радар 10 м с поправкой на рельеф",
        "description": "Радар видит сквозь облака и ночью, 10 м, снимок каждые 6–12 дней. Поправка на рельеф делает горы и склоны сравнимыми.",
        "category": "radar",
        "render_type": "mosaic_tiles",
        "bands": ["vv", "vh"],
        "temporal": ["2014-10-10", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 8,
        "presets": {
            "vv_vh": preset("Цветной композит", "Вода тёмная, растительность зелёная, застройка яркая.",
                            "expression=0.03 + log (10e-4 - log (0.05 / (0.02 + 2 * vv)));0.05 + exp (0.25 * (log (0.01 + 2 * vv) + log (0.02 + 5 * vh)));1 - log (0.05 / (0.045 - 0.9 * vv))&rescale=0,.8000&rescale=0,1.000&rescale=0,1.000&asset_as_band=true", 8),
            "vv": preset("Поляризация VV", "Чувствительна к шероховатости: вода тёмная, город и рельеф яркие.",
                         "assets=vv&rescale=0,.2&colormap_name=gray", 8),
            "vh": preset("Поляризация VH", "Чувствительна к растительности и объёмным структурам.",
                         "assets=vh&rescale=0,.2&colormap_name=gray", 8),
        },
    },
    {
        "id": "sentinel-1-grd",
        "name": "Sentinel-1: радар 10 м без поправки",
        "description": "Тот же радар Sentinel-1 без поправки на рельеф. Склоны к спутнику выглядят ярче, чем есть.",
        "category": "radar",
        "render_type": "mosaic_tiles",
        "bands": ["vv", "vh", "hh", "hv"],
        "temporal": ["2014-10-10", None],
        "cloud_filter": False,
        "date_required": True,
        "custom_channels": False,
        "min_zoom": 8,
        "presets": {
            "vv_vh": preset("Цветной композит", "VV, VH и их отношение в каналах R, G, B.",
                            "expression=vv;vh;vv/vh&rescale=0,600&rescale=0,270&rescale=0,9&asset_as_band=true", 8),
            "vv": preset("Поляризация VV", "Чувствительна к шероховатости: вода тёмная, город и рельеф яркие.",
                         "assets=vv&rescale=0,250&colormap_name=gray", 8),
            "vh": preset("Поляризация VH", "Чувствительна к растительности и объёмным структурам.",
                         "assets=vh&rescale=0,250&colormap_name=gray", 8),
        },
    },
    {
        "id": "alos-palsar-mosaic",
        "name": "ALOS PALSAR: годовые радарные мозаики 25 м",
        "description": "Радар L-диапазона проникает в растительность глубже Sentinel-1. Годовые мозаики 2015–2021.",
        "category": "radar",
        "render_type": "static_raster",
        "bands": [],
        "temporal": ["2015-01-01", "2021-12-31"],
        "cloud_filter": False,
        "date_required": False,
        "custom_channels": False,
        "min_zoom": 8,
        "presets": year_presets(
            range(2021, 2014, -1), "Цветной композит",
            "HH, HV и их отношение: леса и сады зелёные, вода тёмная, застройка яркая.",
            "expression=HH;HV;HH/HV&rescale=0,9000&rescale=0,4000&rescale=0,2&asset_as_band=true", 8),
    },

    # ---- ЗЕМНОЕ ПОКРЫТИЕ ----
    {
        "id": "esa-worldcover",
        "name": "ESA WorldCover: классы покрова 10 м",
        "description": "Карта 11 классов покрова (лес, поля, застройка, вода и т.д.), 10 м, за 2020 и 2021 годы.",
        "category": "landcover",
        "render_type": "static_raster",
        "bands": ["map"],
        "temporal": ["2020-01-01", "2021-12-31"],
        "cloud_filter": False,
        "date_required": False,
        "custom_channels": False,
        "min_zoom": 6,
        "presets": year_presets([2021, 2020], "Классы покрова",
                                "Цвета классов по легенде ESA WorldCover.", "assets=map&colormap_name=esa-worldcover", 6),
    },
    {
        "id": "io-lulc-annual-v02",
        "name": "Землепользование по годам 10 м",
        "description": "Ежегодная карта 9 классов землепользования (Impact Observatory), 10 м, 2017–2023. Видно, как растёт город и меняются поля.",
        "category": "landcover",
        "render_type": "static_raster",
        "bands": [],
        "temporal": ["2017-01-01", "2023-12-31"],
        "cloud_filter": False,
        "date_required": False,
        "custom_channels": False,
        "min_zoom": 4,
        "presets": year_presets(range(2023, 2016, -1), "Землепользование",
                                "Красным — застройка, зелёным — деревья, жёлтым — поля, синим — вода.",
                                "assets=data&exitwhenfull=False&skipcovered=False&colormap_name=io-lulc-9-class", 4),
    },
    {
        "id": "jrc-gsw",
        "name": "Поверхностные воды с 1984 года",
        "description": "Карта воды по 35 годам снимков Landsat (JRC): где вода есть всегда, где появилась и где исчезла.",
        "category": "landcover",
        "render_type": "static_raster",
        "bands": [],
        "temporal": ["1984-03-01", "2020-12-31"],
        "cloud_filter": False,
        "date_required": False,
        "custom_channels": False,
        "min_zoom": 4,
        "presets": {
            "occurrence": preset("Как часто была вода", "Доля наблюдений с водой за 1984–2020: от редкой до постоянной.",
                                 "assets=occurrence&colormap_name=jrc-occurrence&nodata=0", 4),
            "change": preset("Где вода прибыла или убыла", "Зелёным — вода прибавилась, красным — исчезла (1984–1999 против 2000–2020).",
                             "assets=change&colormap_name=jrc-change&nodata=0", 4),
            "transitions": preset("Переходы вода ↔ суша", "Постоянная, сезонная, новая и исчезнувшая вода.",
                                  "assets=transitions&colormap_name=jrc-transitions&nodata=0", 4),
            "seasonality": preset("Сезонность", "Сколько месяцев в году есть вода.",
                                  "assets=seasonality&colormap_name=jrc-seasonality&nodata=0", 4),
            "extent": preset("Максимальная площадь воды", "Всё, где вода появлялась хотя бы раз.",
                             "assets=extent&colormap_name=jrc-extent&nodata=0", 4),
        },
    },

    # ---- РЕЛЬЕФ ----
    {
        "id": "cop-dem-glo-30",
        "name": "Copernicus: рельеф 30 м",
        "description": "Цифровая модель высот 30 м по всей Земле (Copernicus DEM).",
        "category": "elevation",
        "render_type": "static_raster",
        "bands": ["data"],
        "temporal": ["2021-04-22", "2021-04-22"],
        "cloud_filter": False,
        "date_required": False,
        "custom_channels": False,
        "min_zoom": 8,
        "presets": {
            "hillshade": preset("Теневая отмывка", "Рельеф, освещённый с северо-запада: хорошо видны хребты и долины.",
                                "assets=data&colormap_name=gray&algorithm=hillshade&buffer=3&algorithm_params=%7B%22azimuth%22%3A%20315%2C%20%22angle_altitude%22%3A%2045%7D", 8),
            "terrain": preset("Высоты в цвете", "От зелёного (низины) до белого (высокогорье), от −100 до 4000 м.",
                              "assets=data&colormap_name=terrain&rescale=-100,4000", 8),
            "contours": preset("Изолинии", "Линии равных высот.",
                               "assets=data&algorithm=contours&buffer=3&algorithm_params=%7B%22minz%22%3A-1000%2C%22maxz%22%3A4000%2C%22thickness%22%3A8%7D", 8),
            "grayscale": preset("Оттенки серого", "Чем светлее, тем выше.", "assets=data&colormap_name=gray&rescale=-100,4000", 8),
        },
    },
]


def get_catalog():
    """Возвращает полный каталог для отправки клиенту."""
    return {
        "categories": CATEGORIES,
        "collections": [
            {
                "id": c["id"],
                "name": c["name"],
                "description": c["description"],
                "category": c["category"],
                "render_type": c["render_type"],
                "min_zoom": c["min_zoom"],
                "bands": c["bands"],
                "temporal": c["temporal"],
                "cloud_filter": c["cloud_filter"],
                "date_required": c["date_required"],
                "custom_channels": c["custom_channels"],
                "presets": c["presets"],
            }
            for c in COLLECTIONS
        ],
    }


def find_collection(collection_id):
    return next((c for c in COLLECTIONS if c["id"] == collection_id), None)
