import os

# Координаты большого прямоугольника для контекста (Ташкент и пригороды)
MAP_BBOX = [67.5, 40.0, 71.5, 42.5]

# Узкий bbox для загрузки Sentinel-2 (10м/пикс)
# Ĝентр Ташкента ~69.28E, 41.30N. Сядвинут западнее для попадания в тайл T42TWM
SENTINEL2_BBOX = [69.12, 41.155, 69.525, 41.425]

# Центр карты для первоначальной загрузки Folium
CENTER_LAT = 41.3111
CENTER_LON = 69.2406
DEFAULT_ZOOM = 11

# Пути к данным
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SRC_DIR, '..', 'data')
CACHE_DIR = os.path.join(DATA_DIR, 'cache')
OUTPUT_DIR = os.path.join(DATA_DIR, 'output')

CITY_GEOJSON = os.path.join(CACHE_DIR, 'tashkent_city.geojson')
DEFAULT_HTML_OUT = os.path.join(OUTPUT_DIR, 'interactive_map.html')
