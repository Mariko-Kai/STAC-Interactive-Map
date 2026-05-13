// ========== Инициализация карты ==========
const initialBbox = window.INITIAL_BBOX;
const centerLat = (initialBbox[1] + initialBbox[3]) / 2;
const centerLon = (initialBbox[0] + initialBbox[2]) / 2;
const map = L.map('map').setView([centerLat, centerLon], 11);

// Базовый слой (без подписей)
L.tileLayer('https://{s}.basemaps.cartocdn.com/light_nolabels/{z}/{x}/{y}{r}.png', {
    attribution: '&copy; OpenStreetMap &copy; CARTO', subdomains: 'abcd', maxZoom: 20
}).addTo(map);

// Pane для подписей (поверх спутника), увеличенный шрифт через CSS transform
map.createPane('labels');
map.getPane('labels').style.zIndex = 450;
map.getPane('labels').style.pointerEvents = 'none';

// Используем Stamen/Stadia для крупных подписей, или применяем CSS масштаб
const labelsLayer = L.tileLayer('https://{s}.basemaps.cartocdn.com/light_only_labels/{z}/{x}/{y}{r}.png', {
    pane: 'labels', subdomains: 'abcd', maxZoom: 20
}).addTo(map);



// ========== CacheManager ==========
const CACHE_NAME = 'stac-mosaics-cache';
const MAX_CACHE_SIZE = 300 * 1024 * 1024;
const cacheSizeLabel = document.getElementById('cacheSizeLabel');
const loadingLabel = document.getElementById('loadingLabel');
const cursorCoords = document.getElementById('cursorCoords');
const actualDatesList = document.getElementById('actualDatesList');

async function updateCacheSizeLabel() {
    let reg = JSON.parse(localStorage.getItem('stac_cache_reg') || '[]');
    let sizeMB = (reg.reduce((a, b) => a + b.size, 0) / (1024 * 1024)).toFixed(1);
    cacheSizeLabel.innerHTML = `Кэш: ${sizeMB}МБ`;
}
async function manageCacheSize(url, newSize, cache) {
    let reg = JSON.parse(localStorage.getItem('stac_cache_reg') || '[]');
    reg.push({url, size: newSize, timestamp: Date.now()});
    let cur = reg.reduce((a, b) => a + b.size, 0);
    while (cur > MAX_CACHE_SIZE && reg.length > 0) { const o = reg.shift(); await cache.delete(o.url); cur -= o.size; }
    localStorage.setItem('stac_cache_reg', JSON.stringify(reg));
    updateCacheSizeLabel();
}

L.TileLayer.Cached = L.TileLayer.extend({
    createTile: function(coords, done) {
        var tile = document.createElement('img');
        var url = this.getTileUrl(coords);
        if (!url) { setTimeout(() => done(null, tile), 0); return tile; }
        caches.open(CACHE_NAME).then(async (cache) => {
            try {
                const r = await cache.match(url);
                if (r) { tile.src = URL.createObjectURL(await r.blob()); done(null, tile); return; }
                const f = await fetch(url);
                if (!f.ok) throw new Error("HTTP " + f.status);
                const blob = await f.clone().blob();
                manageCacheSize(url, blob.size, cache).then(() => cache.put(url, f));
                tile.src = URL.createObjectURL(blob);
                done(null, tile);
            } catch (err) { tile.src = url; done(err, tile); }
        });
        return tile;
    }
});

const cachedLayer = new L.TileLayer.Cached('', {
    attr: "Microsoft Planetary Computer", overlay: true, minZoom: 6, maxNativeZoom: 14
}).addTo(map);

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
});

const mosaicToggle = document.getElementById('mosaicToggle');
mosaicToggle.addEventListener('change', () => {
    if (mosaicToggle.checked) {
        availableDatesSelect.disabled = true;
    } else {
        availableDatesSelect.disabled = false;
    }
    clearAllCaches();
    renderSelectedDate();
});

// ========== Заполнение коллекций (без категорий) ==========
function populateCollections() {
    collectionSelect.innerHTML = '';
    CATALOG.collections.forEach(col => {
        let opt = document.createElement('option');
        opt.value = col.id;
        opt.innerHTML = `${col.name} [${col.render_label}]`;
        collectionSelect.appendChild(opt);
    });
    onCollectionChange();
}

function onCollectionChange() {
    currentCollection = CATALOG.collections.find(c => c.id === collectionSelect.value);
    if (!currentCollection) return;
    
    presetSelect.innerHTML = '';
    
    // Сортировка пресетов: True Color -> Алфавитный порядок -> Custom Channels
    const keys = Object.keys(currentCollection.presets);
    let trueColorKey = null;
    let customKey = null;
    let others = [];
    
    keys.forEach(key => {
        const p = currentCollection.presets[key];
        // Ищем True Color по ключу или названию
        if (key === 'true_color' || p.name.toLowerCase().includes('true color')) {
            trueColorKey = key;
        } 
        // Ищем Custom по ключу или параметру 'custom'
        else if (key === 'custom' || p.params === 'custom') {
            customKey = key;
        } 
        else {
            others.push(key);
        }
    });
    
    // Сортируем остальные по алфавиту (названию)
    others.sort((a, b) => {
        return currentCollection.presets[a].name.localeCompare(currentCollection.presets[b].name);
    });
    
    const sortedKeys = [];
    if (trueColorKey) sortedKeys.push(trueColorKey);
    sortedKeys.push(...others);
    if (customKey) sortedKeys.push(customKey);
    
    sortedKeys.forEach(key => {
        let opt = document.createElement('option');
        opt.value = key;
        opt.innerHTML = currentCollection.presets[key].name;
        presetSelect.appendChild(opt);
    });
    
    const t = currentCollection.temporal;
    if (t && t[0]) {
        const from = t[0].substring(0, 10);
        const to = t[1] ? t[1].substring(0, 10) : 'сейчас';
        temporalHint.innerHTML = `Доступно: ${from} — ${to}`;
    } else { temporalHint.innerHTML = ''; }
    
    cloudCoverGroup.style.display = currentCollection.cloud_filter ? 'block' : 'none';
    dateGroup.style.display = currentCollection.date_required === false ? 'none' : 'block';
    
    const mosaicRow = document.getElementById('mosaicToggleRow');
    if (mosaicRow) mosaicRow.style.display = currentCollection.render_type === 'static_raster' ? 'none' : 'flex';

    availableDatesGroup.style.display = 'none';
    availableDatesSelect.innerHTML = '';
    
    checkCustomBands();
    document.getElementById('modalTitle').innerHTML = `Выбор каналов ${currentCollection.name} (от 1 до 3)`;
    bandStates = {};
    if (currentCollection.bands) currentCollection.bands.forEach(b => bandStates[b] = 0);
    customParams = "";
}

function checkCustomBands() {
    if (!currentCollection) return;
    const p = currentCollection.presets[presetSelect.value];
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

    if (col.render_type === 'server_overlay') {
        cachedLayer.setUrl("");
        const b = map.getBounds();
        const bbox_str = `${b.getWest()},${b.getSouth()},${b.getEast()},${b.getNorth()}`;
        const product = presetData.product || presetSelect.value;
        const url = `/api/render_netcdf?date=${dateStr}&product=${product}&bbox=${bbox_str}&collection=${col.id}`;
        netcdfOverlay = L.imageOverlay(url, b, {opacity: 0.7}).addTo(map);
        netcdfOverlay.on('load', () => { loadingLabel.innerHTML = "Готово (NetCDF)"; loadingLabel.style.color = "green"; });
        netcdfOverlay.on('error', () => { loadingLabel.innerHTML = "Ошибка NetCDF"; loadingLabel.style.color = "red"; });
        return;
    }
    
    let params = presetData.params;
    if (params === 'custom') {
        if (!customParams) { loadingLabel.innerHTML = "Укажите каналы"; loadingLabel.style.color = "red"; cachedLayer.setUrl(""); return; }
        params = customParams;
    }
    
    const searchPayload = { "collections": [col.id] };
    if (col.render_type !== 'static_raster' && dateStr) searchPayload["datetime"] = dateStr;
    if (col.cloud_filter) searchPayload["query"] = { "eo:cloud_cover": { "lt": parseInt(cloudCoverInput.value) } };
    
    try {
        const res = await fetch("https://planetarycomputer.microsoft.com/api/data/v1/mosaic/register", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(searchPayload)
        });
        const data = await res.json();
        if (data.searchid) {
            cachedLayer.setUrl(`https://planetarycomputer.microsoft.com/api/data/v1/mosaic/tiles/${data.searchid}/WebMercatorQuad/{z}/{x}/{y}@1x?collection=${col.id}&${params}&format=png`);
            loadingLabel.innerHTML = "Готово"; loadingLabel.style.color = "green";
        } else { loadingLabel.innerHTML = "Ошибка мозаики"; loadingLabel.style.color = "red"; }
    } catch (e) { loadingLabel.innerHTML = "Ошибка API"; loadingLabel.style.color = "red"; }
}

// ========== Очистка ==========
async function clearAllCaches() {
    await caches.delete(CACHE_NAME);
    localStorage.setItem('stac_cache_reg', '[]');
    updateCacheSizeLabel();
    try { await fetch('/api/clear_saved_data'); } catch(e) {}
}

// ========== Поиск ==========
async function searchAvailableDates() {
    if (!currentCollection || !overlayVisible) return;
    const col = currentCollection;
    
    if (col.render_type === 'static_raster') {
        availableDatesGroup.style.display = 'none';
        renderSelectedDate();
        return;
    }

    if (mosaicToggle && mosaicToggle.checked) {
        availableDatesGroup.style.display = 'none';
        renderSelectedDate();
        return;
    }
    
    const dFrom = searchDateFrom.value;
    const dTo = searchDateTo.value;
    if (!dFrom || !dTo) { loadingLabel.innerHTML = "Укажите период"; return; }
    
    if (map.getZoom() < 6) {
        loadingLabel.innerHTML = "Приблизьте карту"; loadingLabel.style.color = "orange";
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

    if (mosaicToggle && mosaicToggle.checked) {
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
btnSearchDates.addEventListener('click', () => { clearAllCaches(); searchAvailableDates(); });
availableDatesSelect.addEventListener('change', () => { clearAllCaches(); renderSelectedDate(); });

collectionSelect.addEventListener('change', () => { clearAllCaches(); onCollectionChange(); searchAvailableDates(); });
presetSelect.addEventListener('change', () => { clearAllCaches(); checkCustomBands(); renderSelectedDate(); });
btnRefresh.addEventListener('click', () => { clearAllCaches(); searchAvailableDates(); });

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
    if (!tsPickMode) return;
    tsSelectedPoint = { lat: e.latlng.lat, lng: e.latlng.lng };
    tsPointInput.value = `${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}`;
    if (tsMarker) map.removeLayer(tsMarker);
    tsMarker = L.marker(e.latlng, {
        icon: L.divIcon({ className: '', html: '<div style="width:12px;height:12px;background:#c62828;border:2px solid white;border-radius:50%;box-shadow:0 0 4px rgba(0,0,0,0.5);"></div>', iconSize:[16,16], iconAnchor:[8,8] })
    }).addTo(map);
    tsStatus.innerHTML = "Точка выбрана. Нажмите 'Построить график'.";
    tsStatus.style.color = "green";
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

// Логика выделения
map.on('mousedown', (e) => {
    // Включаем режим, если зажат Shift или активирована кнопка выделения зоны
    if (e.originalEvent.shiftKey || zoneSelectActive) {
        isSelecting = true;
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

map.on('mouseup', (e) => {
    if (isSelecting) {
        isSelecting = false;
        map.dragging.enable();
        
        const bounds = selectionRect.getBounds();
        const west = bounds.getWest().toFixed(5);
        const south = bounds.getSouth().toFixed(5);
        const east = bounds.getEast().toFixed(5);
        const north = bounds.getNorth().toFixed(5);
        
        // Формируем BBox массив для ваших API-запросов
        const bboxArray = [parseFloat(west), parseFloat(south), parseFloat(east), parseFloat(north)];
        if (tsBboxInput) tsBboxInput.value = bboxArray.join(', ');
        
        console.log("Выбранная зона BBox:", bboxArray);
        
        if (zoneSelectActive) {
            zoneSelectActive = false;
            btnSelectZone.style.background = '#9e9e9e';
            btnSelectZone.innerHTML = "Выбрать зону";
            tsStatus.innerHTML = "Зона выбрана. Нажмите 'Построить график'.";
            tsStatus.style.color = "green";
        }
    }
});


btnBuildTs.addEventListener('click', async () => {
    if (tsMode === 'point') {
        if (!tsSelectedPoint) { tsStatus.innerHTML = "Сначала выберите точку на карте (ЛКМ)"; tsStatus.style.color = "red"; return; }
    } else {
        if (!tsBboxInput || !tsBboxInput.value) { tsStatus.innerHTML = "Сначала выделите зону на карте (Shift + Drag)"; tsStatus.style.color = "red"; return; }
    }
    if (!tsDateFrom.value || !tsDateTo.value) { tsStatus.innerHTML = "Укажите период"; tsStatus.style.color = "red"; return; }
    
    const product = tsProductSelect.value;
    const productLabel = tsProductSelect.options[tsProductSelect.selectedIndex].text;
    
    tsStatus.innerHTML = "Загрузка данных... Это может занять 30-60 секунд.";
    tsStatus.style.color = "blue";
    btnBuildTs.disabled = true;
    
    try {
        let url = `/api/timeseries?date_from=${tsDateFrom.value}&date_to=${tsDateTo.value}&product=${product}`;
        if (tsMode === 'point') {
            url += `&lat=${tsSelectedPoint.lat}&lng=${tsSelectedPoint.lng}`;
        } else {
            const bboxVal = tsBboxInput.value.replace(/\s+/g, '');
            url += `&bbox=${bboxVal}&agg_method=${tsAggSelect.value}`;
        }
        
        const res = await fetch(url);
        const data = await res.json();
        
        if (data.error) { tsStatus.innerHTML = `Ошибка: ${data.error}`; tsStatus.style.color = "red"; btnBuildTs.disabled = false; return; }
        if (!data.points || data.points.length === 0) { tsStatus.innerHTML = "Нет данных за указанный период"; tsStatus.style.color = "orange"; btnBuildTs.disabled = false; return; }
        
        tsStatus.innerHTML = `Найдено ${data.points.length} точек. ${data.product_info.label} (${data.product_info.unit})`;
        tsStatus.style.color = "green";
        
        // Построить график
        const ctx = document.getElementById('tsChart').getContext('2d');
        if (tsChart) tsChart.destroy();
        
        const colorMap = { 'L2__NO2___': '#e53935', 'L2__CO____': '#fb8c00', 'L2__O3____': '#1e88e5' };
        const lineColor = colorMap[product] || '#333';
        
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
        tsStatus.innerHTML = `Ошибка сети: ${e.message}`;
        tsStatus.style.color = "red";
        const tsExportRow = document.getElementById('tsExportRow');
        if (tsExportRow) tsExportRow.style.display = 'none';
    }
    btnBuildTs.disabled = false;
});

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
