# STAC Interactive Map

**STAC Interactive Map** is a high-performance geospatial framework designed for the scalable visualization and comprehensive analysis of satellite imagery. Built upon the Folium ecosystem and integrated with the SpatioTemporal Asset Catalog (STAC) protocol, the platform provides a robust environment for multi-source data exploration. The application features advanced navigation capabilities, customizable base-layer configurations, and a sophisticated user interface to facilitate efficient scientific and environmental monitoring.

## Tech Stack

- **Backend**: Python 3.12+, Flask
- **Frontend**: HTML5, Vanilla CSS, JavaScript (ES6+), Leaflet.js, Chart.js
- **Data APIs**: Microsoft Planetary Computer (STAC API), TiTiler (Mosaic API)
- **Analysis Libraries**: Xarray, h5netcdf, Matplotlib

## Getting Started

### 1. Prerequisites
Ensure you have Python 3.12 or higher installed on your system. The pinned versions in `requirements.txt` are tested on Python 3.14.

It is highly recommended to use a virtual environment:
```bash
python -m venv venv
# For Windows:
venv\Scripts\activate
# For Linux/macOS:
source venv/bin/activate
```

### 2. Install Dependencies
Install all required packages via pip:
```bash
pip install -r requirements.txt
```

### 3. Run the Application
Launch the server (production WSGI server Waitress, no debug mode):
```bash
python app.py
```

Optional environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `STAC_HOST` | `127.0.0.1` | Interface to listen on. Use `0.0.0.0` only behind a trusted network or proxy. |
| `STAC_PORT` | `5000` | Port. |
| `STAC_THREADS` | `8` | Worker threads. |
| `STAC_LOG_LEVEL` | `INFO` | Log level for `app.log`. |
| `STAC_S5P_CACHE_MB` | `1024` | Size limit of the Sentinel-5P cache in `data/cache/s5p`; oldest files are evicted first. |

Saved layers go to `data/saved_layers` as PNG with `.pgw`/`.prj` (EPSG:3857), so they open in QGIS in place.

### 4. Access the UI
Open your web browser and navigate to:
[http://localhost:5000](http://localhost:5000)

## Usage Guide

1. **Select Collection**: Use the primary dropdown to choose a satellite mission (e.g., Sentinel-2 L2A).
2. **Configure Visualization**: Select a predefined preset or utilize "Configure Channels (RGB)" for specific spectral band analysis.
3. **Temporal Search**: Define the search window and environmental constraints (cloud cover), then execute "Find Available Dates".
4. **Data Rendering**: Select a scene from the chronologically sorted results to render the satellite layer on the interactive map.
5. **Time-Series Analysis**: Access the "Time Series" module, designate a point of interest on the map, and generate quantitative pollutant trends.

---
*Developed as part of the "Satellite Data Analysis" course.*
