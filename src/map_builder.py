import folium
import os
import matplotlib.pyplot as plt
import io
import base64
import numpy as np

from core.map_interface import BaseMapBuilder

class InteractiveMapBuilder(BaseMapBuilder):
    def __init__(self, center_lat, center_lon, zoom=11, tiles=None):
        """Инициализирует карту. tiles=None позволяет самому настраивать порядок слоев."""
        self.map = folium.Map(location=[center_lat, center_lon], zoom_start=zoom, tiles=tiles)
        
    def add_vector_boundary(self, geojson_path, name="Boundary", color="#333333"):
        """Добавляет векторную границу из кэшированного GeoJSON файла."""
        if os.path.exists(geojson_path):
            print(f"Наложение векторных границ: {geojson_path}")
            folium.GeoJson(
                geojson_path,
                name=name,
                style_function=lambda feature: {
                    'fillColor': 'transparent',
                    'color': color,
                    'weight': 2.5,
                    'dashArray': '4, 4'
                },
                tooltip=folium.GeoJsonTooltip(fields=['name'], aliases=['Регион:'])
            ).add_to(self.map)
        else:
            print(f"Внимание: Файл векторных границ не найден: {geojson_path}")
            
    def add_bbox_rectangle(self, bbox, name="Bounding Box", color="#ff0000"):
        """Рисует прямоугольник, описывающий пределы BBOX."""
        min_lon, min_lat, max_lon, max_lat = bbox
        folium.Rectangle(
            bounds=[[min_lat, min_lon], [max_lat, max_lon]],
            color=color,
            weight=2,
            fill=False,
            dash_array='5, 5',
            tooltip=name
        ).add_to(self.map)
        
    def add_raster_layer(self, val_matrix, lon_matrix, lat_matrix, bbox, name="Raster Layer", cmap='viridis', opacity=0.8, vmin=None, vmax=None):
        """
        Универсально рендерит любую 2D матрицу (xarray / numpy) 
        в прозрачный растр Matplotlib и накладывает на карту.
        """
        print(f"Рендеринг честного растра ({name}) через Matplotlib...")
        min_lon, min_lat, max_lon, max_lat = bbox
        
        # Если не заданы лимиты, используем min/max из матрицы игнорируя NaN
        if vmin is None:
            vmin = np.nanmin(val_matrix)
        if vmax is None:
            vmax = np.nanmax(val_matrix)
            
        fig = plt.figure(figsize=(10, 10), dpi=150)
        ax = plt.Axes(fig, [0., 0., 1., 1.])
        ax.set_axis_off()
        fig.add_axes(ax)
        
        # shading='gouraud' убирает резкие границы пикселей
        ax.pcolormesh(lon_matrix, lat_matrix, val_matrix, cmap=cmap, vmin=vmin, vmax=vmax, shading='gouraud', alpha=opacity)
        
        ax.set_xlim(min_lon, max_lon)
        ax.set_ylim(min_lat, max_lat)
        
        img_buffer = io.BytesIO()
        plt.savefig(img_buffer, format='png', transparent=True, bbox_inches='tight', pad_inches=0)
        plt.close(fig)
        img_buffer.seek(0)
        
        img_b64 = "data:image/png;base64," + base64.b64encode(img_buffer.read()).decode('utf-8')
        
        folium.raster_layers.ImageOverlay(
            image=img_b64,
            name=name,
            bounds=[[min_lat, min_lon], [max_lat, max_lon]],
            opacity=1.0, # Общая непрозрачность слоя
            interactive=False,
            zindex=1
        ).add_to(self.map)
        
    def add_rgb_layer(self, r, g, b, bbox, name="RGB Layer",
                      lo_pct=2, hi_pct=98, opacity=1.0, actual_bounds=None):
        """
        Накладывает True Color (RGB) или любой 3-канальный композит на карту.

        r, g, b        — 2D numpy-массивы одинаковой формы (float32)
        bbox           — [min_lon, min_lat, max_lon, max_lat] (запрошенная область)
        actual_bounds  — реальные границы данных из xarray; если переданы,
                         PNG будет помещен по ним — без смещения
        lo_pct/hi_pct  — процентили для автояркостного охвата
        """
        print(f"RGB рендеринг — {name}...")

        # Для рендеринга и Folium используем actual_bounds если они есть
        bounds = actual_bounds if actual_bounds is not None else bbox
        min_lon, min_lat, max_lon, max_lat = bounds

        def normalize(band):
            """Percentile stretch + gamma 0.5 (осветляет тени)."""
            lo = np.nanpercentile(band, lo_pct)
            hi = np.nanpercentile(band, hi_pct)
            return np.clip((band - lo) / (hi - lo), 0, 1) ** 0.5

        rgb  = np.dstack([normalize(r), normalize(g), normalize(b)])
        alpha = (~np.isnan(r) & ~np.isnan(g) & ~np.isnan(b)).astype(np.float32)
        rgba = np.dstack([rgb, alpha])

        fig = plt.figure(figsize=(12, 10), dpi=150)
        ax  = plt.Axes(fig, [0., 0., 1., 1.])
        ax.set_axis_off()
        fig.add_axes(ax)
        # extent использует реальные координаты — пиксели встают на своё место
        ax.imshow(rgba, extent=[min_lon, max_lon, min_lat, max_lat],
                  aspect='auto', interpolation='bilinear', origin='upper')

        img_buffer = io.BytesIO()
        plt.savefig(img_buffer, format='png', transparent=True,
                    bbox_inches='tight', pad_inches=0)
        plt.close(fig)
        img_buffer.seek(0)

        img_b64 = ("data:image/png;base64," +
                   base64.b64encode(img_buffer.read()).decode('utf-8'))

        folium.raster_layers.ImageOverlay(
            image=img_b64,
            name=name,
            bounds=[[min_lat, min_lon], [max_lat, max_lon]],
            opacity=opacity,
            interactive=False,
            zindex=1
        ).add_to(self.map)
        print(f"  OK: RGB-слой '{name}' наложен по реальным границам: {bounds}")

    def add_tile_layer(self, tiles="CartoDB positron", name="Map Layer", opacity=0.5):
        """
        Добавляет слой карты (дороги/подписи) как оверлей.
        Позволяет видеть карту ПОВЕРХ спутникового снимка.
        """
        folium.TileLayer(
            tiles=tiles,
            name=name,
            opacity=opacity,
            overlay=True,
            control=True
        ).add_to(self.map)

    def add_stac_tile_layer(self, item_id: str, collection_id: str, name: str, assets: str = "visual") -> None:
        """
        Использует Planetary Computer Data API для рендеринга тайлов спутника напрямую,
        минуя локальную загрузку растра и Matplotlib. Это работает мгновенно.
        """
        print(f"Подключение нативного STAC TileLayer ({name})...")
        tile_url = f"https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x?collection={collection_id}&item={item_id}&assets={assets}&format=png"
        
        folium.TileLayer(
            tiles=tile_url,
            attr="Microsoft Planetary Computer",
            name=name,
            overlay=True,
            control=True
        ).add_to(self.map)

    def add_advanced_stac_layer(self, bbox: list, name: str = "Advanced STAC") -> None:
        import json
        bbox_json = json.dumps(bbox)
        
        # 1. Создаем пустой базовый слой-заглушку в Folium
        # Реальный слой будет создан в JS (Cached TileLayer)
        dummy_layer = folium.TileLayer(
            tiles="",
            attr="Microsoft Planetary Computer",
            name=name,
            overlay=True,
            control=True
        )
        dummy_layer.add_to(self.map)
        
        html = f"""
        <div id="stac-control-panel" style="
            position: absolute; 
            bottom: 30px; left: 50px; 
            z-index: 9999; 
            background: white; 
            padding: 15px; 
            border-radius: 8px; 
            box-shadow: 0 2px 5px rgba(0,0,0,0.3);
            font-family: Arial, sans-serif;
            width: 350px;
        ">
            <h4 style="margin: 0 0 10px 0;">{name}</h4>
            
            <div style="margin-bottom: 10px;">
                <label style="font-size: 12px; font-weight: bold;">Спутник:</label>
                <select id="satSelect" style="width: 100%; padding: 4px; border-radius: 4px; border: 1px solid #ccc;"></select>
            </div>
            
            <div style="margin-bottom: 10px;">
                <label style="font-size: 12px; font-weight: bold;">Пресет (Каналы):</label>
                <select id="presetSelect" style="width: 100%; padding: 4px; border-radius: 4px; border: 1px solid #ccc;"></select>
            </div>

            <div style="margin-bottom: 10px;">
                <label style="font-size: 12px; font-weight: bold;">Доступные даты:</label>
                <select id="dateSelect" style="width: 100%; padding: 4px; border-radius: 4px; border: 1px solid #ccc;"></select>
            </div>
            
            <div style="display: flex; justify-content: space-between; font-size: 12px; color: #666;">
                <span id="loadingLabel">Ожидание...</span>
                <span id="cacheSizeLabel">Кэш: 0МБ</span>
            </div>
        </div>
        """

        js = f"""
        setTimeout(function() {{
            const timeLayerName = '{dummy_layer.get_name()}';
            
            // --- CacheManager: Логика кэша 300МБ ---
            const CACHE_NAME = 'stac-mosaics-cache';
            const MAX_CACHE_SIZE = 300 * 1024 * 1024; // 300 MB
            const cacheSizeLabel = document.getElementById('cacheSizeLabel');
            
            async function updateCacheSizeLabel() {{
                let reg = JSON.parse(localStorage.getItem('stac_cache_reg') || '[]');
                let sizeMB = (reg.reduce((a, b) => a + b.size, 0) / (1024*1024)).toFixed(1);
                cacheSizeLabel.innerHTML = `Кэш: ${{sizeMB}}МБ`;
            }}
            
            async function manageCacheSize(url, newSize, cache) {{
                let reg = JSON.parse(localStorage.getItem('stac_cache_reg') || '[]');
                reg.push({{url: url, size: newSize, timestamp: Date.now()}});
                
                let currentSize = reg.reduce((a, b) => a + b.size, 0);
                
                // Удаляем самые старые записи, если превысили лимит в 300 МБ
                while (currentSize > MAX_CACHE_SIZE && reg.length > 0) {{
                    const oldest = reg.shift();
                    await cache.delete(oldest.url);
                    currentSize -= oldest.size;
                }}
                
                localStorage.setItem('stac_cache_reg', JSON.stringify(reg));
                updateCacheSizeLabel();
            }}

            // Создаем кастомный Leaflet TileLayer с кэшем
            L.TileLayer.Cached = L.TileLayer.extend({{
                createTile: function(coords, done) {{
                    var tile = document.createElement('img');
                    var url = this.getTileUrl(coords);
                    
                    if (!url) {{
                        setTimeout(() => done(null, tile), 0);
                        return tile;
                    }}
                    
                    caches.open(CACHE_NAME).then(async (cache) => {{
                        try {{
                            const response = await cache.match(url);
                            if (response) {{
                                // Cache HIT
                                const blob = await response.blob();
                                tile.src = URL.createObjectURL(blob);
                                done(null, tile);
                                return;
                            }}
                            
                            // Cache MISS
                            const fetchRes = await fetch(url);
                            if (!fetchRes.ok) throw new Error("HTTP " + fetchRes.status);
                            const blob = await fetchRes.clone().blob();
                            
                            manageCacheSize(url, blob.size, cache).then(() => {{
                                cache.put(url, fetchRes);
                            }});
                            
                            tile.src = URL.createObjectURL(blob);
                            done(null, tile);
                            
                        }} catch (err) {{
                            tile.src = url; // Fallback
                            done(err, tile);
                        }}
                    }});
                    return tile;
                }}
            }});
            
            // Находим инстанс карты
            let mapInstance = null;
            for (var key in window) {{
                if (key.startsWith('map_') && window[key] instanceof L.Map) {{
                    mapInstance = window[key];
                    break;
                }}
            }}
            if (!mapInstance) return;

            // Удаляем пустышку Folium и ставим наш Cached слой
            let foliumLayer = window[timeLayerName];
            if (foliumLayer) mapInstance.removeLayer(foliumLayer);
            
            const cachedLayer = new L.TileLayer.Cached('', {{
                attr: "Microsoft Planetary Computer",
                name: "{name}",
                overlay: true,
                minZoom: 9,
                maxNativeZoom: 14
            }}).addTo(mapInstance);
            
            // --- Конец кэша ---

            const SATELLITES = {{
                "sentinel-2-l2a": {{
                    name: "Sentinel-2 L2A (10m)",
                    presets: {{
                        "true_color": {{ name: "True Color", params: "assets=visual" }},
                        "false_color": {{ name: "False Color", params: "assets=B08&assets=B04&assets=B03" }},
                        "ndvi": {{ name: "NDVI", params: "expression=(B08-B04)/(B08%2BB04)&colormap_name=rdylgn&rescale=-1,1" }}
                    }}
                }},
                "landsat-c2-l2": {{
                    name: "Landsat 8/9 C2 L2 (30m)",
                    presets: {{
                        "true_color": {{ name: "True Color", params: "assets=rendered_preview" }},
                        "false_color": {{ name: "False Color", params: "assets=SR_B5&assets=SR_B4&assets=SR_B3" }},
                        "ndvi": {{ name: "NDVI", params: "expression=(SR_B5-SR_B4)/(SR_B5%2BSR_B4)&colormap_name=rdylgn&rescale=-1,1" }}
                    }}
                }}
            }};
            
            const satSelect = document.getElementById('satSelect');
            const presetSelect = document.getElementById('presetSelect');
            const dateSelect = document.getElementById('dateSelect');
            const loadingLabel = document.getElementById('loadingLabel');
            
            let availableDates = [];
            let currentBbox = {bbox_json};
            let currentDateStr = null;
            
            for (let sat in SATELLITES) {{
                let opt = document.createElement('option');
                opt.value = sat;
                opt.innerHTML = SATELLITES[sat].name;
                satSelect.appendChild(opt);
            }}
            
            function updatePresets() {{
                presetSelect.innerHTML = '';
                const sat = satSelect.value;
                const presets = SATELLITES[sat].presets;
                
                const keys = Object.keys(presets);
                let trueColorKey = null;
                let others = [];
                
                keys.forEach(key => {{
                    const p = presets[key];
                    if (key === 'true_color' || p.name.toLowerCase().includes('true color')) {{
                        trueColorKey = key;
                    }} else {{
                        others.push(key);
                    }}
                }});
                
                others.sort((a, b) => presets[a].name.localeCompare(presets[b].name));
                
                const sortedKeys = [];
                if (trueColorKey) sortedKeys.push(trueColorKey);
                sortedKeys.push(...others);
                
                sortedKeys.forEach(key => {{
                    let opt = document.createElement('option');
                    opt.value = key;
                    opt.innerHTML = presets[key].name;
                    presetSelect.appendChild(opt);
                }});
            }}
            
            function updateDateOptions() {{
                dateSelect.innerHTML = '';
                if (availableDates.length === 0) {{
                    let opt = document.createElement('option');
                    opt.innerHTML = "Нет данных";
                    opt.disabled = true;
                    dateSelect.appendChild(opt);
                    return;
                }}
                
                // Сортировка по убыванию (новые сверху)
                const sortedDates = [...availableDates].sort((a, b) => new Date(b) - new Date(a));
                
                sortedDates.forEach(date => {{
                    let opt = document.createElement('option');
                    opt.value = date;
                    opt.innerHTML = date;
                    if (date === currentDateStr) opt.selected = true;
                    dateSelect.appendChild(opt);
                }});
            }}
            
            async function registerMosaicAndRender(dateStr) {{
                const sat = satSelect.value;
                const preset = presetSelect.value;
                const params = SATELLITES[sat].presets[preset].params;
                const customQuery = SATELLITES[sat].presets[preset].query || {{}};
                
                loadingLabel.innerHTML = "Склейка (Mosaic)...";
                loadingLabel.style.color = "orange";
                
                // Запрос STAC Search на конкретный день с объединением кастомного query
                const baseQuery = {{ "eo:cloud_cover": {{ "lt": 30 }} }};
                const finalQuery = Object.assign({{}}, sat === 'sentinel-2-l2a' ? baseQuery : {{}}, customQuery);
                
                // Делаем мозаику ГЛОБАЛЬНОЙ (без bbox), чтобы не перерисовывать при каждом движении камеры
                const searchPayload = {{
                    "collections": [sat],
                    "datetime": dateStr + "T00:00:00Z/" + dateStr + "T23:59:59Z",
                    "query": Object.keys(finalQuery).length > 0 ? finalQuery : undefined
                }};
                
                try {{
                    const res = await fetch("https://planetarycomputer.microsoft.com/api/data/v1/mosaic/register", {{
                        method: "POST",
                        headers: {{ "Content-Type": "application/json" }},
                        body: JSON.stringify(searchPayload)
                    }});
                    const data = await res.json();
                    
                    if (data.searchid) {{
                        const tileUrl = `https://planetarycomputer.microsoft.com/api/data/v1/mosaic/tiles/${{data.searchid}}/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x?collection=${{sat}}&${{params}}&format=png`;
                        cachedLayer.setUrl(tileUrl);
                        
                        currentDateStr = dateStr;
                        loadingLabel.innerHTML = "Готово";
                        loadingLabel.style.color = "green";
                    }} else {{
                        loadingLabel.innerHTML = "Ошибка мозаики";
                    }}
                }} catch (e) {{
                    loadingLabel.innerHTML = "Ошибка API";
                }}
            }}
            
            async function fetchSTAC(forceRender = false) {{
                const sat = satSelect.value;
                const preset = presetSelect.value;
                const customQuery = SATELLITES[sat].presets[preset].query || {{}};
                const currentZoom = mapInstance.getZoom();
                
                if (currentZoom < 9) {{
                    loadingLabel.innerHTML = "Приблизьте карту (Zoom < 9)";
                    loadingLabel.style.color = "orange";
                    dateSelect.disabled = true;
                    cachedLayer.setUrl("");
                    return;
                }}
                
                loadingLabel.innerHTML = "Поиск сцен...";
                loadingLabel.style.color = "blue";
                dateSelect.disabled = true;
                
                const baseQuery = {{ "eo:cloud_cover": {{ "lt": 30 }} }};
                const finalQuery = Object.assign({{}}, sat === 'sentinel-2-l2a' ? baseQuery : {{}}, customQuery);
                
                const payload = {{
                    "collections": [sat],
                    "bbox": currentBbox,
                    "query": Object.keys(finalQuery).length > 0 ? finalQuery : undefined,
                    "sortby": [{{"field": "datetime", "direction": "desc"}}],
                    "limit": 100
                }};
                
                try {{
                    const res = await fetch("https://planetarycomputer.microsoft.com/api/stac/v1/search", {{
                        method: "POST",
                        headers: {{ "Content-Type": "application/json" }},
                        body: JSON.stringify(payload)
                    }});
                    const data = await res.json();
                    
                    availableDates = [];
                    (data.features || []).forEach(item => {{
                        const dateStr = item.properties.datetime.split('T')[0];
                        if (!availableDates.includes(dateStr)) availableDates.push(dateStr);
                    }});
                    
                    if (availableDates.length > 0) {{
                        dateSelect.disabled = false;
                        
                        let shouldRender = forceRender;
                        
                        if (!currentDateStr || !availableDates.includes(currentDateStr)) {{
                            currentDateStr = availableDates.sort((a, b) => new Date(b) - new Date(a))[0];
                            shouldRender = true;
                        }}
                        
                        updateDateOptions();
                        
                        if (shouldRender) {{
                            registerMosaicAndRender(currentDateStr);
                        }} else {{
                            loadingLabel.innerHTML = "Готово (Кэш мозаики)";
                            loadingLabel.style.color = "green";
                        }}
                    }} else {{
                        loadingLabel.innerHTML = "Нет данных";
                        loadingLabel.style.color = "red";
                        cachedLayer.setUrl("");
                        updateDateOptions();
                    }}
                }} catch (e) {{
                    loadingLabel.innerHTML = "Ошибка сети";
                }}
            }}
            
            // Эвенты UI
            satSelect.addEventListener('change', () => {{ updatePresets(); fetchSTAC(true); }});
            presetSelect.addEventListener('change', () => {{ fetchSTAC(true); }});
            
            dateSelect.addEventListener('change', (e) => {{
                currentDateStr = e.target.value;
                registerMosaicAndRender(currentDateStr);
            }});
            
            // Эвент движения карты
            mapInstance.on('moveend', () => {{
                const bounds = mapInstance.getBounds();
                currentBbox = [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()];
                fetchSTAC(false); // Не форсируем ререндер, если дата не сменилась
            }});
            
            // Инит
            updateCacheSizeLabel();
            updatePresets();
            fetchSTAC();
            
        }}, 1000);
        """

        self.map.get_root().html.add_child(folium.Element(html))
        self.map.get_root().script.add_child(folium.Element(js))
        print(f"Добавлен STAC Mosaic слой '{name}' (Клиентский рендеринг, Cache 100MB)")

    def save(self, filepath):
        """Добавляет контроллер слоев и сохраняет карту."""
        folium.LayerControl().add_to(self.map)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        self.map.save(filepath)
        print(f"Интерактивная веб-карта сохранена: {filepath}")
