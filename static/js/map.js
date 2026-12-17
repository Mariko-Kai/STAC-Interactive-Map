// ========== Инициализация карты ==========
const initialBbox = window.INITIAL_BBOX;
const centerLat = (initialBbox[1] + initialBbox[3]) / 2;
const centerLon = (initialBbox[0] + initialBbox[2]) / 2;
const map = L.map('map', { attributionControl: false }).setView([centerLat, centerLon], 11);
L.control.attribution({ prefix: false, position: 'bottomleft' }).addTo(map);

// Базовый слой (без подписей)
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}', {
    attribution: 'Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors', maxNativeZoom: 16, maxZoom: 20
}).addTo(map);

// Pane для подписей (поверх спутника), увеличенный шрифт через CSS transform
map.createPane('labels');
map.getPane('labels').style.zIndex = 450;
map.getPane('labels').style.pointerEvents = 'none';

// Используем Stamen/Stadia для крупных подписей, или применяем CSS масштаб
const labelsLayer = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}', {
    pane: 'labels', maxNativeZoom: 16, maxZoom: 20
}).addTo(map);

L.control.scale({ imperial: false, maxWidth: 200, position: 'topleft' }).addTo(map);

const overviewLayer = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    attribution: 'Обзор: &copy; Esri, Maxar, Earthstar Geographics', maxNativeZoom: 19, maxZoom: 20, zIndex: 2
});



// ========== CacheManager ==========
const CACHE_NAME = 'stac-mosaics-cache';
const MAX_CACHE_SIZE = 100 * 1024 * 1024;
const MAX_CACHE_ENTRIES = 3000;
const CACHE_REGISTRY_KEY = 'stac_cache_reg';
const cacheSizeLabel = document.getElementById('cacheSizeLabel');
const loadingLabel = document.getElementById('loadingLabel');
const cursorCoords = document.getElementById('cursorCoords');
const actualDatesList = document.getElementById('actualDatesList');

let cacheAvailable = true;

function readCacheRegistry() {
    try { return JSON.parse(localStorage.getItem(CACHE_REGISTRY_KEY) || '[]'); } catch (e) { return []; }
}

function writeCacheRegistry(reg) {
    try { localStorage.setItem(CACHE_REGISTRY_KEY, JSON.stringify(reg)); } catch (e) {}
}

function updateCacheSizeLabel() {
    if (!cacheAvailable) { cacheSizeLabel.innerHTML = 'Кэш: недоступен'; return; }
    const reg = readCacheRegistry();
    const sizeMB = (reg.reduce((a, b) => a + b.size, 0) / (1024 * 1024)).toFixed(1);
    cacheSizeLabel.innerHTML = `Кэш: ${sizeMB} / ${MAX_CACHE_SIZE / (1024 * 1024)} МБ`;
}

function touchCacheEntry(url) {
    const reg = readCacheRegistry();
    const i = reg.findIndex(e => e.url === url);
    if (i < 0) return;
    const [entry] = reg.splice(i, 1);
    entry.timestamp = Date.now();
    reg.push(entry);
    writeCacheRegistry(reg);
}

async function manageCacheSize(url, newSize, cache) {
    const reg = readCacheRegistry().filter(e => e.url !== url);
    reg.push({url, size: newSize, timestamp: Date.now()});
    let cur = reg.reduce((a, b) => a + b.size, 0);
    while ((cur > MAX_CACHE_SIZE || reg.length > MAX_CACHE_ENTRIES) && reg.length > 0) {
        const o = reg.shift();
        await cache.delete(o.url);
        cur -= o.size;
    }
    writeCacheRegistry(reg);
    updateCacheSizeLabel();
}

function showBlob(tile, blob) {
    const objectUrl = URL.createObjectURL(blob);
    tile.addEventListener('load', () => URL.revokeObjectURL(objectUrl), { once: true });
    tile.addEventListener('error', () => URL.revokeObjectURL(objectUrl), { once: true });
    tile.src = objectUrl;
}

function openTileCache() {
    if (!window.caches) return Promise.reject(new Error("Cache API unavailable"));
    return caches.open(CACHE_NAME);
}

function loadTileDirect(tile, url, done) {
    tile.onload = () => done(null, tile);
    tile.onerror = () => done(new Error("Tile load failed"), tile);
    tile.src = url;
}

L.TileLayer.Cached = L.TileLayer.extend({
    createTile: function(coords, done) {
        var tile = document.createElement('img');
        tile.alt = '';
        var url = this.getTileUrl(coords);
        if (!url) { setTimeout(() => done(null, tile), 0); return tile; }
        openTileCache().catch(() => null).then(async (cache) => {
            if (!cache) {
                if (cacheAvailable) { cacheAvailable = false; updateCacheSizeLabel(); }
                loadTileDirect(tile, url, done);
                return;
            }
            try {
                const r = await cache.match(url);
                if (r) { showBlob(tile, await r.blob()); touchCacheEntry(url); done(null, tile); return; }
                const f = await fetch(url);
                if (!f.ok) throw new Error("HTTP " + f.status);
                const blob = await f.clone().blob();
                manageCacheSize(url, blob.size, cache).then(() => cache.put(url, f));
                showBlob(tile, blob);
                done(null, tile);
            } catch (err) { tile.src = url; done(err, tile); }
        });
        return tile;
    }
});

const cachedLayer = new L.TileLayer.Cached('', {
    attr: "Microsoft Planetary Computer", overlay: true, minZoom: 6, maxNativeZoom: 14, zIndex: 3
}).addTo(map);

const zoomHint = document.getElementById('zoomHint');
const collectionDescription = document.getElementById('collectionDescription');
const presetDescription = document.getElementById('presetDescription');

function collectionMinZoom(col) {
    if (!col || col.render_type === 'server_overlay') return 0;
    const p = col.presets[presetSelect.value];
    if (p && p.min_zoom !== undefined) return p.min_zoom;
    return col.min_zoom || 0;
}

function applyCollectionZoom(col) {
    const minZoom = collectionMinZoom(col);
    cachedLayer.options.minNativeZoom = minZoom;
    cachedLayer.options.minZoom = Math.max(minZoom - 1, 0);
}

function updateZoomCoverage() {
    const col = currentCollection;
    const minZoom = collectionMinZoom(col);
    const visibleFrom = Math.max(minZoom - 1, 0);
    const showOverview = overlayVisible && minZoom > 0 && map.getZoom() < visibleFrom;
    if (showOverview) {
        if (!map.hasLayer(overviewLayer)) overviewLayer.addTo(map);
        zoomHint.innerHTML = `Сейчас обзорный слой Esri. Снимки ${col.name} видны с масштаба ${visibleFrom}, текущий ${map.getZoom()}.`;
        zoomHint.style.display = 'block';
    } else {
        if (map.hasLayer(overviewLayer)) map.removeLayer(overviewLayer);
        zoomHint.style.display = 'none';
    }
}

map.on('zoomend', updateZoomCoverage);

let netcdfOverlay = null;
let overlayVisible = true;

// ========== DOM ==========
const collectionSelect = document.getElementById('collectionSelect');
const presetSelect = document.getElementById('presetSelect');
const searchDateFrom = document.getElementById('searchDateFrom');
const searchDateTo = document.getElementById('searchDateTo');
const cloudCoverGroup = document.getElementById('cloudCoverGroup');
const cloudCoverInput = document.getElementById('cloudCoverInput');
const cloudCoverValue = document.getElementById('cloudCoverValue');
const btnSearchDates = document.getElementById('btnSearchDates');
const availableDatesGroup = document.getElementById('availableDatesGroup');
const availableDatesSelect = document.getElementById('availableDatesSelect');

map.on('mousemove', e => {
    cursorCoords.innerHTML = e.latlng.lat.toFixed(5) + ', ' + e.latlng.lng.toFixed(5);
});

// ========== Каталог ==========
let CATALOG = { collections: [] };
let currentCollection = null;
let currentBbox = window.INITIAL_BBOX;
let currentDateStr = null;
let customParams = "";

const today = new Date();
const d30ago = new Date(); d30ago.setDate(today.getDate() - 30);
searchDateTo.value = today.toISOString().split('T')[0];
searchDateFrom.value = d30ago.toISOString().split('T')[0];

// ========== Overlay Toggle ==========
overlayToggle.addEventListener('change', () => {
    overlayVisible = overlayToggle.checked;
    if (!overlayVisible) {
        cachedLayer.setUrl("");
        if (netcdfOverlay) { map.removeLayer(netcdfOverlay); netcdfOverlay = null; }
    } else {
        renderSelectedDate();
    }
    updateZoomCoverage();
});

const mosaicToggle = document.getElementById('mosaicToggle');

function compositeActive() {
    return mosaicToggle.checked && !!currentCollection && currentCollection.render_type === 'mosaic_tiles';
}

mosaicToggle.addEventListener('change', () => {
    availableDatesSelect.disabled = compositeActive();
    renderSelectedDate();
});

// ========== Заполнение коллекций (без категорий) ==========
function populateCollections() {
    collectionSelect.innerHTML = '';
    const groups = new Map((CATALOG.categories || []).map(c => [c.id, c.name]));
    groups.forEach((name, id) => {
        const cols = CATALOG.collections.filter(col => col.category === id);
        if (!cols.length) return;
        const group = document.createElement('optgroup');
        group.label = name;
        cols.forEach(col => {
            const opt = document.createElement('option');
            opt.value = col.id;
            opt.textContent = col.name;
            group.appendChild(opt);
        });
        collectionSelect.appendChild(group);
    });
    populateTimeseriesProducts();
    onCollectionChange();
}

function onCollectionChange() {
    currentLayerState = null;
    currentCollection = CATALOG.collections.find(c => c.id === collectionSelect.value);
    if (!currentCollection) return;
    applyCollectionZoom(currentCollection);
    updateZoomCoverage();
    
    presetSelect.innerHTML = '';
    
    Object.keys(currentCollection.presets).forEach(key => {
        let opt = document.createElement('option');
        opt.value = key;
        opt.textContent = currentCollection.presets[key].name;
        presetSelect.appendChild(opt);
    });
    collectionDescription.textContent = currentCollection.description || '';
    
    const t = currentCollection.temporal;
    if (t && t[0]) {
        const from = t[0].substring(0, 10);
        const to = t[1] ? t[1].substring(0, 10) : 'сейчас';
        temporalHint.innerHTML = `Доступно: ${from} — ${to}`;
        fitSearchRangeToCollection(from, t[1] ? to : null);
    } else { temporalHint.innerHTML = ''; }
    
    cloudCoverGroup.style.display = currentCollection.cloud_filter ? 'block' : 'none';
    dateGroup.style.display = currentCollection.date_required === false ? 'none' : 'block';
    
    const mosaicRow = document.getElementById('mosaicToggleRow');
    if (mosaicRow) mosaicRow.style.display = currentCollection.render_type === 'mosaic_tiles' ? 'flex' : 'none';
    availableDatesSelect.disabled = compositeActive();

    availableDatesGroup.style.display = 'none';
    availableDatesSelect.innerHTML = '';
    
    checkCustomBands();
    document.getElementById('modalTitle').innerHTML = `Выбор каналов ${currentCollection.name} (от 1 до 3)`;
    bandStates = {};
    if (currentCollection.bands) currentCollection.bands.forEach(b => bandStates[b] = 0);
    customParams = "";
}

function fitSearchRangeToCollection(availableFrom, availableTo) {
    const todayStr = new Date().toISOString().split('T')[0];
    const end = availableTo || todayStr;
    if (searchDateFrom.value <= end && searchDateTo.value >= availableFrom) return;
    searchDateTo.value = end;
    if (availableTo) {
        searchDateFrom.value = availableFrom;
        return;
    }
    const startDate = new Date(end);
    startDate.setDate(startDate.getDate() - 30);
    searchDateFrom.value = startDate.toISOString().split('T')[0];
}

function checkCustomBands() {
    if (!currentCollection) return;
    const p = currentCollection.presets[presetSelect.value];
    presetDescription.textContent = (p && p.description) || '';
    applyCollectionZoom(currentCollection);
    updateZoomCoverage();
    customBandsBtnContainer.style.display = (p && p.params === 'custom' && currentCollection.custom_channels) ? 'block' : 'none';
}

// ========== Рендеринг ==========
async function renderLayer(dateStr) {
    if (!currentCollection || !overlayVisible) return;
    const col = currentCollection;
    const presetData = col.presets[presetSelect.value];
    currentDateStr = dateStr;
    loadingLabel.innerHTML = "Рендеринг...";
    loadingLabel.style.color = "orange";
    
    if (netcdfOverlay) { map.removeLayer(netcdfOverlay); netcdfOverlay = null; }
    if (s5pRequest) { s5pRequest.abort(); s5pRequest = null; }
    currentLayerState = null;
    showLegend(col.render_type === 'server_overlay' ? presetData.legend : null, presetData.name);

    if (col.render_type === 'server_overlay') {
        cachedLayer.setUrl("");
        await renderS5P(presetData.product || presetSelect.value, dateStr);
        return;
    }
    
    let params = presetData.params;
    if (params === 'custom') {
        if (!customParams) { loadingLabel.innerHTML = "Укажите каналы"; loadingLabel.style.color = "red"; cachedLayer.setUrl(""); return; }
        params = customParams;
    }
    
    const searchPayload = { "collections": [col.id] };
    if (col.render_type !== 'static_raster' && dateStr) searchPayload["datetime"] = dateStr;
    else if (col.render_type === 'static_raster' && presetData.datetime) searchPayload["datetime"] = presetData.datetime;
    if (col.cloud_filter) searchPayload["query"] = { "eo:cloud_cover": { "lt": parseInt(cloudCoverInput.value) } };
    
    try {
        const res = await fetch("https://planetarycomputer.microsoft.com/api/data/v1/mosaic/register", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(searchPayload)
        });
        const data = await res.json();
        if (data.searchid) {
            cachedLayer.setUrl(`https://planetarycomputer.microsoft.com/api/data/v1/mosaic/${data.searchid}/tiles/WebMercatorQuad/{z}/{x}/{y}@1x?collection=${col.id}&${params}&format=png`);
            currentLayerState = {
                sat: col.id, searchid: data.searchid, params, preset: presetSelect.value,
                label: layerLabel(col, dateStr, presetData),
            };
            loadingLabel.innerHTML = "Готово"; loadingLabel.style.color = "green";
            autoSaveIfEnabled();
        } else { loadingLabel.innerHTML = "Ошибка мозаики"; loadingLabel.style.color = "red"; }
    } catch (e) { loadingLabel.innerHTML = "Ошибка API"; loadingLabel.style.color = "red"; }
}

let s5pRequest = null;
let currentLayerState = null;
const btnSaveImage = document.getElementById('btnSaveImage');
const autoSaveToggle = document.getElementById('autoSaveToggle');
const s5pLegend = document.getElementById('s5pLegend');

function bboxString(b) {
    const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
    return [clamp(b.getWest(), -180, 180), clamp(b.getSouth(), -85, 85), clamp(b.getEast(), -180, 180), clamp(b.getNorth(), -85, 85)]
        .map(v => v.toFixed(5)).join(',');
}

function boundsFromBbox(bbox) {
    const [w, s, e, n] = bbox.split(',').map(Number);
    return L.latLngBounds([s, w], [n, e]);
}

function formatValue(v) {
    if (v === 0) return '0';
    const a = Math.abs(v);
    return (a >= 0.01 && a < 10000) ? String(+v.toPrecision(3)) : v.toExponential(1);
}

function formatSeconds(sec) {
    if (sec < 60) return `${Math.max(1, Math.round(sec))} с`;
    return `${Math.floor(sec / 60)} мин ${Math.round(sec % 60)} с`;
}

function showLegend(legend, title) {
    if (!legend) { s5pLegend.style.display = 'none'; return; }
    document.getElementById('s5pLegendTitle').textContent = `${title}, ${legend.unit}`;
    document.getElementById('s5pLegendBar').style.background = `linear-gradient(to right, ${legend.colors.join(', ')})`;
    document.getElementById('s5pLegendMin').textContent = formatValue(legend.min);
    document.getElementById('s5pLegendMax').textContent = formatValue(legend.max) + '+';
    s5pLegend.style.display = 'block';
}

function layerLabel(col, dateStr, presetData) {
    if (col.render_type === 'static_raster') return presetData.datetime ? presetData.datetime.substring(0, 4) : 'static';
    if (!dateStr) return 'layer';
    const parts = dateStr.split('/').map(p => p.substring(0, 10));
    return parts[0] === parts[1] || parts.length === 1 ? parts[0] : `${parts[0]}_${parts[1]}`;
}

async function renderS5P(product, dateStr) {
    const bbox = bboxString(map.getBounds());
    const query = `date=${dateStr}&product=${product}&bbox=${bbox}`;
    const controller = new AbortController();
    s5pRequest = controller;
    try {
        const est = await (await fetch(`/api/render_netcdf/estimate?${query}`, { signal: controller.signal })).json();
        if (est.granules !== undefined) {
            loadingLabel.innerHTML = est.uncached
                ? `Sentinel-5P: ${est.granules} пролёт(ов) за ${est.date}, скачивание ≈ ${formatSeconds(est.seconds)}–${formatSeconds(est.seconds_high)}`
                : `Sentinel-5P: ${est.granules} пролёт(ов) за ${est.date}, из кэша`;
        }
        const res = await fetch(`/api/render_netcdf?${query}`, { signal: controller.signal });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            loadingLabel.innerHTML = err.error || `Ошибка Sentinel-5P (HTTP ${res.status})`;
            loadingLabel.style.color = "red";
            return;
        }
        const blob = await res.blob();
        if (s5pRequest !== controller) return;
        const objectUrl = URL.createObjectURL(blob);
        netcdfOverlay = L.imageOverlay(objectUrl, boundsFromBbox(bbox), { opacity: 0.7 }).addTo(map);
        netcdfOverlay.on('remove', () => URL.revokeObjectURL(objectUrl));
        const day = res.headers.get('X-S5P-Date');
        const granules = res.headers.get('X-S5P-Granules');
        actualDatesList.innerHTML = day === dateStr ? `${day} (${granules} пролёт.)` : `${day} — ближайшая дата к ${dateStr} (${granules} пролёт.)`;
        currentLayerState = { sat: currentCollection.id, product, date: dateStr, bbox };
        loadingLabel.innerHTML = "Готово (Sentinel-5P)"; loadingLabel.style.color = "green";
        autoSaveIfEnabled();
    } catch (e) {
        if (e.name === 'AbortError') return;
        loadingLabel.innerHTML = "Ошибка сети Sentinel-5P"; loadingLabel.style.color = "red";
    } finally {
        if (s5pRequest === controller) s5pRequest = null;
    }
}

function autoSaveIfEnabled() {
    if (autoSaveToggle.checked) saveCurrentLayer(false);
}

async function saveCurrentLayer(download) {
    if (!currentLayerState) {
        loadingLabel.innerHTML = "Сначала покажите слой на карте"; loadingLabel.style.color = "red";
        return;
    }
    const body = Object.assign({}, currentLayerState);
    if (!body.bbox) body.bbox = bboxString(map.getBounds());
    btnSaveImage.disabled = true;
    const previous = loadingLabel.innerHTML;
    loadingLabel.innerHTML = "Сохранение снимка..."; loadingLabel.style.color = "orange";
    try {
        const res = await fetch('/api/download', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        const data = await res.json();
        if (data.status !== 'success') {
            loadingLabel.innerHTML = data.error || "Не удалось сохранить"; loadingLabel.style.color = "red";
            return;
        }
        loadingLabel.innerHTML = `Сохранено: ${data.width}×${data.height} px` + (data.zoom !== null ? `, масштаб ${data.zoom}` : '');
        loadingLabel.style.color = "green";
        loadingLabel.title = data.file;
        if (download) {
            const link = document.createElement('a');
            link.href = data.url;
            link.download = data.file;
            document.body.appendChild(link);
            link.click();
            link.remove();
        }
    } catch (e) {
        loadingLabel.innerHTML = previous; loadingLabel.style.color = "red";
    } finally {
        btnSaveImage.disabled = false;
    }
}

// ========== Очистка ==========
async function clearAllCaches() {
    try { if (window.caches) await caches.delete(CACHE_NAME); } catch (e) {}
    writeCacheRegistry([]);
    updateCacheSizeLabel();
}

cacheSizeLabel.addEventListener('click', () => {
    if (confirm('Очистить кэш тайлов в браузере?')) clearAllCaches();
});
updateCacheSizeLabel();

// ========== Поиск ==========
async function searchAvailableDates() {
    if (!currentCollection || !overlayVisible) return;
    const col = currentCollection;
    
    if (col.render_type === 'static_raster') {
        availableDatesGroup.style.display = 'none';
        renderSelectedDate();
        return;
    }

    if (compositeActive()) {
        availableDatesGroup.style.display = 'none';
        renderSelectedDate();
        return;
    }
    
    const dFrom = searchDateFrom.value;
    const dTo = searchDateTo.value;
    if (!dFrom || !dTo) { loadingLabel.innerHTML = "Укажите период"; return; }
    
    const searchFromZoom = col.render_type === 'server_overlay' ? 3 : Math.max(collectionMinZoom(col) - 1, 3);
    if (map.getZoom() < searchFromZoom) {
        loadingLabel.innerHTML = `Приблизьте карту до масштаба ${searchFromZoom}`; loadingLabel.style.color = "orange";
        cachedLayer.setUrl(""); if (netcdfOverlay) { map.removeLayer(netcdfOverlay); netcdfOverlay = null; }
        actualDatesList.innerHTML = "Нет данных"; return;
    }
    
    loadingLabel.innerHTML = "Поиск дат..."; loadingLabel.style.color = "blue";
    availableDatesSelect.innerHTML = '';
    availableDatesGroup.style.display = 'none';
    
    const bounds = map.getBounds();
    currentBbox = [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()];
    
    let query = {};
    if (col.cloud_filter) query["eo:cloud_cover"] = { "lt": parseInt(cloudCoverInput.value) };
    
    const dateRange = `${dFrom}T00:00:00Z/${dTo}T23:59:59Z`;
    const payload = { "collections": [col.id], "bbox": currentBbox, "datetime": dateRange, "limit": 100 };
    if (Object.keys(query).length > 0) payload["query"] = query;
    
    try {
        const res = await fetch("https://planetarycomputer.microsoft.com/api/stac/v1/search", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
        });
        const data = await res.json();
        let items = data.features || [];
        
        if (items.length === 0) {
            loadingLabel.innerHTML = "Нет дат"; loadingLabel.style.color = "red";
            actualDatesList.innerHTML = "Нет данных";
            return;
        }
        
        let dateMap = new Map();
        items.forEach(i => {
            const dateStr = i.properties.datetime.split('T')[0];
            const cc = i.properties["eo:cloud_cover"];
            if (!dateMap.has(dateStr)) dateMap.set(dateStr, []);
            if (cc !== undefined) dateMap.get(dateStr).push(cc);
        });
        
        const sortedDates = Array.from(dateMap.keys()).sort().reverse();
        sortedDates.forEach(d => {
            let opt = document.createElement('option');
            opt.value = d;
            let ccList = dateMap.get(d);
            if (ccList && ccList.length > 0) {
                let avgCc = ccList.reduce((a,b)=>a+b,0) / ccList.length;
                opt.innerHTML = `${d} (Облачность: ~${Math.round(avgCc)}%)`;
            } else {
                opt.innerHTML = d;
            }
            availableDatesSelect.appendChild(opt);
        });
        
        availableDatesGroup.style.display = 'block';
        loadingLabel.innerHTML = "Выберите дату"; loadingLabel.style.color = "green";
        actualDatesList.innerHTML = "Ожидание выбора даты";
        
        renderSelectedDate();
    } catch (e) {
        loadingLabel.innerHTML = "Ошибка сети"; loadingLabel.style.color = "red";
    }
}

async function renderSelectedDate() {
    if (!currentCollection || !overlayVisible) return;
    const col = currentCollection;
    
    if (col.render_type === 'static_raster') {
        actualDatesList.innerHTML = "Фиксированный датасет";
        renderLayer(null);
        return;
    }

    if (compositeActive()) {
        const dFrom = searchDateFrom.value;
        const dTo = searchDateTo.value;
        if (!dFrom || !dTo) return;
        actualDatesList.innerHTML = `Композиция слоев за выбранный период: ${dFrom} — ${dTo}`;
        const fullRange = `${dFrom}T00:00:00Z/${dTo}T23:59:59Z`;
        renderLayer(fullRange);
        return;
    }
    
    const selectedDate = availableDatesSelect.value;
    if (!selectedDate) {
        // Fallback for S5P or if select is empty but required
        if (col.render_type === 'server_overlay') {
            actualDatesList.innerHTML = `Запрос: ${searchDateTo.value} (±7 дн)`;
            renderLayer(searchDateTo.value);
        }
        return;
    }
    
    actualDatesList.innerHTML = selectedDate;
    
    if (col.render_type === 'server_overlay') {
        renderLayer(selectedDate);
    } else {
        const dayRange = `${selectedDate}T00:00:00Z/${selectedDate}T23:59:59Z`;
        renderLayer(dayRange);
    }
}

// ========== События ==========
cloudCoverInput.addEventListener('input', () => { cloudCoverValue.innerText = cloudCoverInput.value; });
btnSearchDates.addEventListener('click', () => { searchAvailableDates(); });
availableDatesSelect.addEventListener('change', () => { renderSelectedDate(); });

collectionSelect.addEventListener('change', () => { onCollectionChange(); searchAvailableDates(); });
presetSelect.addEventListener('change', () => { checkCustomBands(); renderSelectedDate(); });
btnRefresh.addEventListener('click', () => { searchAvailableDates(); });
btnSaveImage.addEventListener('click', () => { saveCurrentLayer(true); });

// ========== Модалка каналов ==========
const modal = document.getElementById("customBandsModal");
const btnCustomBands = document.getElementById("btnCustomBands");
const bandList = document.getElementById("bandList");
const warning = document.getElementById("customBandWarning");
let bandStates = {};

function getCurrentBands() { return (currentCollection && currentCollection.bands) ? currentCollection.bands : []; }

function renderBandButtons() {
    bandList.innerHTML = '';
    getCurrentBands().forEach(b => {
        let btn = document.createElement('button');
        btn.innerHTML = b;
        let state = bandStates[b] || 0;
        btn.className = "band-btn";
        if (state === 1) btn.classList.add("band-btn-red");
        else if (state === 2) btn.classList.add("band-btn-green");
        else if (state === 3) btn.classList.add("band-btn-blue");
        
        btn.onclick = () => {
            if (state === 0) {
                let taken = Object.values(bandStates);
                if (!taken.includes(1)) bandStates[b] = 1;
                else if (!taken.includes(2)) bandStates[b] = 2;
                else if (!taken.includes(3)) bandStates[b] = 3;
                else { for (let o in bandStates) { if (bandStates[o]===1) bandStates[o]=0; } bandStates[b]=1; }
            } else {
                let ns = (state+1)%4;
                if (ns!==0) { for (let o in bandStates) { if (o!==b && bandStates[o]===ns) bandStates[o]=0; } }
                bandStates[b] = ns;
            }
            renderBandButtons();
        };
        btn.oncontextmenu = (e) => { e.preventDefault(); bandStates[b]=0; renderBandButtons(); };
        bandList.appendChild(btn);
    });
}

btnCustomBands.addEventListener('click', () => {
    const bands = getCurrentBands();
    if (Object.keys(bandStates).length === 0 || bands.length !== Object.keys(bandStates).length) {
        bandStates = {}; bands.forEach(b => bandStates[b] = 0);
    }
    renderBandButtons(); modal.style.display = "block";
});
document.getElementById("btnCloseCustomBands").addEventListener('click', () => { modal.style.display = "none"; });
document.getElementById("btnClearCustomBands").addEventListener('click', () => {
    for (let b in bandStates) bandStates[b] = 0; renderBandButtons();
});
document.getElementById("btnApplyCustomBands").addEventListener('click', () => {
    let r=null, g=null, bl=null;
    for (let band in bandStates) { if (bandStates[band]===1) r=band; if (bandStates[band]===2) g=band; if (bandStates[band]===3) bl=band; }
    let sel = [];
    if (r) sel.push(`assets=${r}`); if (g) sel.push(`assets=${g}`); if (bl) sel.push(`assets=${bl}`);
    
    if (sel.length === 3) {
        customParams = sel.join('&') + "&color_formula=" + encodeURIComponent("gamma RGB 3.2, saturation 1.5, sigmoidal RGB 15 0.35");
    } else if (sel.length > 0) {
        customParams = sel.join('&') + "&rescale=0,7000";
    } else {
        customParams = "";
    }
    
    warning.style.display = "none"; modal.style.display = "none"; renderSelectedDate();
});

// ========== Временной ряд (Timeseries) ==========
const tsPanel = document.getElementById("timeseriesPanel");
const tsPointInput = document.getElementById("tsPointInput");
const tsProductSelect = document.getElementById("tsProductSelect");
const tsDateFrom = document.getElementById("tsDateFrom");
const tsDateTo = document.getElementById("tsDateTo");
const tsStatus = document.getElementById("tsStatus");
const btnBuildTs = document.getElementById("btnBuildTimeseries");
const btnCloseTs = document.getElementById("btnCloseTimeseries");
const btnTimeseries = document.getElementById("btnTimeseries");

let tsChart = null;
let tsSelectedPoint = null;
let tsPickMode = false;
let tsMarker = null;

// Установить период по умолчанию (последние 30 дней)
tsDateFrom.value = d30ago.toISOString().split('T')[0];
tsDateTo.value = today.toISOString().split('T')[0];

btnTimeseries.addEventListener('click', () => {
    if (typeof togglePanel === 'function') togglePanel(document.getElementById('timeseriesPanel'), document.getElementById('iconTs'), true);
    else tsPanel.style.display = "block";
    
    tsPickMode = true;
    tsStatus.innerHTML = "Кликните по карте для выбора точки (ЛКМ)";
    tsStatus.style.color = "#1565c0";
});

btnCloseTs.addEventListener('click', () => {
    if (typeof togglePanel === 'function') togglePanel(document.getElementById('timeseriesPanel'), document.getElementById('iconTs'), false);
    else tsPanel.style.display = "none";
    
    tsPickMode = false;
    if (tsMarker) { map.removeLayer(tsMarker); tsMarker = null; }
});

// ЛКМ по карте — выбор точки для временного ряда
map.on('click', (e) => {
    if (!tsPickMode || suppressNextClick || isSelecting) return;
    tsSelectedPoint = { lat: e.latlng.lat, lng: e.latlng.lng };
    tsPointInput.value = `${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}`;
    if (tsMarker) map.removeLayer(tsMarker);
    tsMarker = L.marker(e.latlng, {
        icon: L.divIcon({ className: '', html: '<div style="width:12px;height:12px;background:#c62828;border:2px solid white;border-radius:50%;box-shadow:0 0 4px rgba(0,0,0,0.5);"></div>', iconSize:[16,16], iconAnchor:[8,8] })
    }).addTo(map);
    tsStatus.innerHTML = "Точка выбрана. Нажмите 'Построить график'.";
    tsStatus.style.color = "green";
    updateTimeseriesEstimate();
});

// Переменные для управления выделением в map.js
let selectionRect = null;
let startLatLng = null;
let isSelecting = false;
let zoneSelectActive = false;
let tsMode = 'point'; // 'point' или 'bbox'

// Кнопка активации режима выделения и поле BBox
const btnSelectZone = document.getElementById('btnSelectZone');
const tsBboxInput = document.getElementById('tsBboxInput');

// DOM элементы для управления вкладками/режимами
const tsModePointBtn = document.getElementById('tsModePointBtn');
const tsModeBboxBtn = document.getElementById('tsModeBboxBtn');
const tsPointRow = document.getElementById('tsPointRow');
const tsBboxRow = document.getElementById('tsBboxRow');
const tsAggRow = document.getElementById('tsAggRow');
const tsAggSelect = document.getElementById('tsAggSelect');

if (tsModePointBtn && tsModeBboxBtn) {
    tsModePointBtn.addEventListener('click', () => {
        tsMode = 'point';
        tsModePointBtn.style.background = '#4CAF50';
        tsModeBboxBtn.style.background = '#9e9e9e';
        tsPointRow.style.display = 'block';
        tsBboxRow.style.display = 'none';
        tsAggRow.style.display = 'none';
        tsStatus.innerHTML = "Кликните по карте для выбора точки (ЛКМ)";
        tsStatus.style.color = "#1565c0";
        tsPickMode = true;
        if (selectionRect) { map.removeLayer(selectionRect); selectionRect = null; }
        if (tsBboxInput) tsBboxInput.value = "";
    });

    tsModeBboxBtn.addEventListener('click', () => {
        tsMode = 'bbox';
        tsModeBboxBtn.style.background = '#4CAF50';
        tsModePointBtn.style.background = '#9e9e9e';
        tsPointRow.style.display = 'none';
        tsBboxRow.style.display = 'block';
        tsAggRow.style.display = 'block';
        tsStatus.innerHTML = "Зажмите Shift и выделите область на карте, либо нажмите 'Выбрать зону'";
        tsStatus.style.color = "#1565c0";
        tsPickMode = false;
        if (tsMarker) { map.removeLayer(tsMarker); tsMarker = null; }
        tsPointInput.value = "";
        tsSelectedPoint = null;
    });
}

if (btnSelectZone) {
    btnSelectZone.addEventListener('click', (e) => {
        e.preventDefault();
        zoneSelectActive = !zoneSelectActive;
        if (zoneSelectActive) {
            btnSelectZone.style.background = '#e53935';
            btnSelectZone.innerHTML = "Выделение...";
            tsStatus.innerHTML = "Зажмите левую кнопку мыши и тяните для выделения области";
            tsStatus.style.color = "#1565c0";
            map.dragging.disable();
        } else {
            btnSelectZone.style.background = '#9e9e9e';
            btnSelectZone.innerHTML = "Выбрать зону";
            map.dragging.enable();
        }
    });
}

map.boxZoom.disable();
let suppressNextClick = false;
const MIN_SELECTION_PX = 6;

function finishSelection(e) {
    if (!isSelecting) return;
    isSelecting = false;
    map.dragging.enable();
    document.removeEventListener('mouseup', finishSelection);
    suppressNextClick = true;
    setTimeout(() => { suppressNextClick = false; }, 0);

    const bounds = selectionRect.getBounds();
    const sw = map.latLngToContainerPoint(bounds.getSouthWest());
    const ne = map.latLngToContainerPoint(bounds.getNorthEast());
    if (Math.abs(ne.x - sw.x) < MIN_SELECTION_PX || Math.abs(ne.y - sw.y) < MIN_SELECTION_PX) {
        map.removeLayer(selectionRect);
        selectionRect = null;
        tsStatus.innerHTML = "Зона слишком маленькая: тяните мышью, удерживая кнопку";
        tsStatus.style.color = "orange";
        return;
    }
    const bboxArray = bboxString(bounds).split(',').map(Number);
    if (tsBboxInput) tsBboxInput.value = bboxArray.join(', ');
    if (zoneSelectActive) {
        zoneSelectActive = false;
        btnSelectZone.style.background = '#9e9e9e';
        btnSelectZone.innerHTML = "Выбрать зону";
    }
    tsStatus.innerHTML = "Зона выбрана. Нажмите 'Построить график'.";
    tsStatus.style.color = "green";
    updateTimeseriesEstimate();
}

// Логика выделения
map.on('mousedown', (e) => {
    if (e.originalEvent.button !== 0) return;
    // Включаем режим, если зажат Shift или активирована кнопка выделения зоны
    if (e.originalEvent.shiftKey || zoneSelectActive) {
        if (tsMode !== 'bbox' && tsModeBboxBtn) tsModeBboxBtn.click();
        e.originalEvent.preventDefault();
        isSelecting = true;
        document.addEventListener('mouseup', finishSelection);
        startLatLng = e.latlng;
        
        // Отключаем стандартное перемещение карты, чтобы оно не мешало
        map.dragging.disable();
        
        if (selectionRect) map.removeLayer(selectionRect);
        
        selectionRect = L.rectangle([startLatLng, startLatLng], {
            color: "#4CAF50",
            weight: 2,
            fillOpacity: 0.2,
            dashArray: '5, 5'
        }).addTo(map);
    }
});

map.on('mousemove', (e) => {
    if (isSelecting && selectionRect) {
        const currentLatLng = e.latlng;
        selectionRect.setBounds(L.latLngBounds(startLatLng, currentLatLng));
    }
});

map.on('mouseup', finishSelection);


btnBuildTs.addEventListener('click', async () => {
    if (tsMode === 'point') {
        if (!tsSelectedPoint) { tsStatus.innerHTML = "Сначала выберите точку на карте (ЛКМ)"; tsStatus.style.color = "red"; return; }
    } else {
        if (!tsBboxInput || !tsBboxInput.value) { tsStatus.innerHTML = "Сначала выделите зону на карте (Shift + Drag)"; tsStatus.style.color = "red"; return; }
    }
    if (!tsDateFrom.value || !tsDateTo.value) { tsStatus.innerHTML = "Укажите период"; tsStatus.style.color = "red"; return; }
    
    const product = tsProductSelect.value;
    const productLabel = tsProductSelect.options[tsProductSelect.selectedIndex].text;
    
    btnBuildTs.disabled = true;
    tsStatus.style.color = "blue";
    tsStatus.innerHTML = "Поиск снимков...";
    const est = await fetchTimeseriesEstimate();
    if (est && est.granules > est.limit) {
        tsStatus.innerHTML = `Слишком много снимков: ${est.granules} (предел ${est.limit}). Сократите период или зону.`;
        tsStatus.style.color = "red";
        btnBuildTs.disabled = false;
        return;
    }
    const started = Date.now();
    const tick = () => {
        const elapsed = (Date.now() - started) / 1000;
        if (!est) { tsStatus.innerHTML = `Загрузка данных... прошло ${formatSeconds(elapsed)}`; return; }
        const left = est.seconds - elapsed;
        tsStatus.innerHTML = `Загрузка ${est.granules} снимков (${est.cached} в кэше): прошло ${formatSeconds(elapsed)}, ` +
            (left > 0 ? `осталось ≈ ${formatSeconds(left)}` : `дольше обычного, до ≈ ${formatSeconds(est.seconds_high)}`);
    };
    tick();
    const timer = setInterval(tick, 1000);
    
    try {
        let url = `/api/timeseries?${timeseriesQuery()}`;
        if (tsMode === 'bbox') url += `&agg_method=${tsAggSelect.value}`;
        
        const res = await fetch(url);
        clearInterval(timer);
        const data = await res.json();
        
        if (data.error) { tsStatus.innerHTML = `Ошибка: ${data.error}`; tsStatus.style.color = "red"; btnBuildTs.disabled = false; return; }
        if (!data.points || data.points.length === 0) { tsStatus.innerHTML = "Нет данных за указанный период"; tsStatus.style.color = "orange"; btnBuildTs.disabled = false; return; }
        
        tsStatus.innerHTML = `Найдено ${data.points.length} точек за ${formatSeconds((Date.now() - started) / 1000)}. ${data.product_info.label} (${data.product_info.unit})`;
        tsStatus.style.color = "green";
        
        // Построить график
        const ctx = document.getElementById('tsChart').getContext('2d');
        if (tsChart) tsChart.destroy();
        
        const palette = ['#e53935', '#fb8c00', '#1e88e5', '#8e24aa', '#43a047', '#6d4c41', '#00897b', '#546e7a'];
        const lineColor = palette[tsProductSelect.selectedIndex % palette.length];
        
        tsChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: data.points.map(p => p.date),
                datasets: [{
                    label: productLabel + (tsMode === 'bbox' ? ` (${tsAggSelect.value})` : ''),
                    data: data.points.map(p => p.value),
                    borderColor: lineColor,
                    backgroundColor: lineColor + '20',
                    fill: true,
                    tension: 0.3,
                    pointRadius: 4,
                    pointHoverRadius: 6,
                }]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: { legend: { display: true, position: 'top' } },
                scales: {
                    x: { title: { display: true, text: 'Дата' } },
                    y: { title: { display: true, text: data.product_info.unit } }
                }
            }
        });
        // Сохраняем полученные данные во временную переменную и показываем блок экспорта
        currentTimeseriesData = data;
        const tsExportRow = document.getElementById('tsExportRow');
        if (tsExportRow) tsExportRow.style.display = 'flex';
        
    } catch (e) {
        clearInterval(timer);
        tsStatus.innerHTML = `Ошибка сети: ${e.message}`;
        tsStatus.style.color = "red";
        const tsExportRow = document.getElementById('tsExportRow');
        if (tsExportRow) tsExportRow.style.display = 'none';
    }
    btnBuildTs.disabled = false;
});

function timeseriesQuery() {
    let q = `date_from=${tsDateFrom.value}&date_to=${tsDateTo.value}&product=${tsProductSelect.value}`;
    if (tsMode === 'point') return q + `&lat=${tsSelectedPoint.lat}&lng=${tsSelectedPoint.lng}`;
    return q + `&bbox=${tsBboxInput.value.replace(/\s+/g, '')}`;
}

function timeseriesReady() {
    if (!tsDateFrom.value || !tsDateTo.value) return false;
    return tsMode === 'point' ? !!tsSelectedPoint : !!(tsBboxInput && tsBboxInput.value);
}

async function fetchTimeseriesEstimate() {
    if (!timeseriesReady()) return null;
    try {
        const res = await fetch(`/api/timeseries/estimate?${timeseriesQuery()}`);
        const data = await res.json();
        return res.ok ? data : null;
    } catch (e) { return null; }
}

let estimateSeq = 0;
async function updateTimeseriesEstimate() {
    const seq = ++estimateSeq;
    const est = await fetchTimeseriesEstimate();
    if (seq !== estimateSeq || !est || btnBuildTs.disabled) return;
    const base = tsStatus.innerHTML.split('<br>')[0];
    let note;
    if (est.granules === 0) note = 'Снимков за период нет.';
    else if (est.granules > est.limit) note = `Снимков ${est.granules}, предел ${est.limit}: сократите период или зону.`;
    else if (!est.uncached) note = `${est.granules} снимков, все в кэше: ≈ ${formatSeconds(est.seconds)}.`;
    else note = `${est.granules} снимков, ${est.uncached} скачать: ≈ ${formatSeconds(est.seconds)}–${formatSeconds(est.seconds_high)}.`;
    tsStatus.innerHTML = `${base}<br><span style="color:#555">${note}</span>`;
}

[tsDateFrom, tsDateTo, tsProductSelect].forEach(el => el.addEventListener('change', updateTimeseriesEstimate));

// Переменная для хранения последних данных временного ряда
let currentTimeseriesData = null;

const btnDownloadCSV = document.getElementById('btnDownloadCSV');
const btnDownloadPNG = document.getElementById('btnDownloadPNG');

if (btnDownloadCSV) {
    btnDownloadCSV.addEventListener('click', () => {
        if (!currentTimeseriesData || !currentTimeseriesData.points || !currentTimeseriesData.points.length) return;
        
        let csvRows = [];
        const unit = currentTimeseriesData.product_info ? currentTimeseriesData.product_info.unit : 'mol/m²';
        csvRows.push(`Date,Value (${unit})`);
        
        currentTimeseriesData.points.forEach(p => {
            csvRows.push(`${p.date},${p.value}`);
        });
        
        const csvString = "\uFEFF" + csvRows.join("\n"); // Добавляем UTF-8 BOM для корректного отображения кириллицы в Excel
        const blob = new Blob([csvString], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        
        const link = document.createElement("a");
        link.href = url;
        const filename = `timeseries_${tsProductSelect.value}_${tsMode}.csv`;
        link.setAttribute("download", filename);
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
    });
}

if (btnDownloadPNG) {
    btnDownloadPNG.addEventListener('click', () => {
        const canvas = document.getElementById('tsChart');
        if (!canvas) return;
        
        // Создаем временный холст для наложения белой подложки (чтобы график не сливался с черным фоном просмотра)
        const tempCanvas = document.createElement('canvas');
        tempCanvas.width = canvas.width;
        tempCanvas.height = canvas.height;
        const ctx = tempCanvas.getContext('2d');
        
        ctx.fillStyle = '#FFFFFF';
        ctx.fillRect(0, 0, tempCanvas.width, tempCanvas.height);
        ctx.drawImage(canvas, 0, 0);
        
        const url = tempCanvas.toDataURL('image/png');
        const link = document.createElement("a");
        link.href = url;
        const filename = `timeseries_chart_${tsProductSelect.value}_${tsMode}.png`;
        link.setAttribute("download", filename);
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    });
}

function populateTimeseriesProducts() {
    const s5p = CATALOG.collections.find(c => c.render_type === 'server_overlay');
    if (!s5p) return;
    tsProductSelect.innerHTML = '';
    Object.entries(s5p.presets).forEach(([key, p]) => {
        const opt = document.createElement('option');
        opt.value = key;
        opt.textContent = p.name;
        opt.title = p.description || '';
        tsProductSelect.appendChild(opt);
    });
}

// ========== Инициализация ==========
async function initCatalog() {
    try {
        const res = await fetch('/api/catalog');
        CATALOG = await res.json();
        populateCollections();
        updateCacheSizeLabel();
        searchAvailableDates();
    } catch (e) {
        loadingLabel.innerHTML = "Ошибка загрузки каталога";
        loadingLabel.style.color = "red";
    }
}
initCatalog();

// ========== Drag and Drop Panels ==========
function makeDraggable(element, header) {
    if (!element || !header) return;
    let pos1 = 0, pos2 = 0, pos3 = 0, pos4 = 0;
    header.onmousedown = dragMouseDown;

    function dragMouseDown(e) {
        e.preventDefault();
        pos3 = e.clientX;
        pos4 = e.clientY;
        document.onmouseup = closeDragElement;
        document.onmousemove = elementDrag;
    }

    function elementDrag(e) {
        e.preventDefault();
        pos1 = pos3 - e.clientX;
        pos2 = pos4 - e.clientY;
        pos3 = e.clientX;
        pos4 = e.clientY;
        element.style.top = (element.offsetTop - pos2) + "px";
        element.style.left = (element.offsetLeft - pos1) + "px";
        element.style.bottom = "auto";
        element.style.right = "auto";
    }

    function closeDragElement() {
        document.onmouseup = null;
        document.onmousemove = null;
    }
}

// Управление панелями
const cpElement = document.getElementById('controlPanel');
const tsPnlElement = document.getElementById('timeseriesPanel');
const iStac = document.getElementById('iconStac');
const iTs = document.getElementById('iconTs');
const cpClose = document.getElementById('closeControlPanel');
const tsClose = document.getElementById('closeTsPanel');

makeDraggable(cpElement, document.getElementById('controlPanelHeader'));
makeDraggable(tsPnlElement, document.getElementById('tsPanelHeader'));

function togglePanel(panel, icon, show) {
    if (!panel || !icon) return;
    if (show === undefined) {
        show = panel.style.display === "none";
    }
    if (show) {
        panel.style.display = "block";
        icon.classList.add("active");
    } else {
        panel.style.display = "none";
        icon.classList.remove("active");
    }
}

if (iStac) iStac.addEventListener('click', () => togglePanel(cpElement, iStac));
if (iTs) iTs.addEventListener('click', () => {
    togglePanel(tsPnlElement, iTs);
    if (tsPnlElement && tsPnlElement.style.display === "block") {
        tsPickMode = true;
        tsStatus.innerHTML = "Кликните по карте для выбора точки (ЛКМ)";
        tsStatus.style.color = "#1565c0";
    } else {
        tsPickMode = false;
        if (tsMarker) { map.removeLayer(tsMarker); tsMarker = null; }
    }
});

if (cpClose) cpClose.addEventListener('click', () => togglePanel(cpElement, iStac, false));
if (tsClose) tsClose.addEventListener('click', () => {
    togglePanel(tsPnlElement, iTs, false);
    tsPickMode = false;
    if (tsMarker) { map.removeLayer(tsMarker); tsMarker = null; }
});
