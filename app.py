from flask import Flask, render_template, request, jsonify, send_file
import os

import sys
import logging

# Настройка логирования в файл
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler("app.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from netcdf_processor import generate_netcdf_overlay
from downloader import save_layer_data
from satellite_catalog import get_catalog

app = Flask(__name__)

@app.route('/api/catalog')
def api_catalog():
    return jsonify(get_catalog())

@app.route('/')
def index():
    # Начальный BBox для Ташкента
    bbox = [69.12, 41.155, 69.525, 41.425]
    return render_template("index.html", initial_bbox=bbox)

@app.route('/api/render_netcdf')
def api_render_netcdf():
    date_str = request.args.get('date')
    product = request.args.get('product')
    bbox_str = request.args.get('bbox')
    collection = request.args.get('collection', 'sentinel-5p-l2-netcdf')
    
    if not all([date_str, product, bbox_str]):
        return jsonify({"error": "Missing parameters"}), 400
        
    try:
        bbox = [float(x) for x in bbox_str.split(',')]
        img_buf, err = generate_netcdf_overlay(date_str, product, bbox, collection=collection)
        
        if err or img_buf is None:
            app.logger.error(f"NetCDF Render Error [{collection}]: {err}")
            return jsonify({"error": err}), 500
            
        app.logger.info(f"NetCDF Render Success [{collection}]: {date_str} {product}")
        return send_file(img_buf, mimetype='image/png')
    except Exception as e:
        app.logger.exception(f"NetCDF Rendering Exception [{collection}]")
        return jsonify({"error": str(e)}), 500

@app.route('/api/timeseries')
def api_timeseries():
    """Возвращает временной ряд значений S5P для указанной точки."""
    lat = request.args.get('lat', type=float)
    lng = request.args.get('lng', type=float)
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    product = request.args.get('product', 'L2__NO2___')
    
    if not all([lat, lng, date_from, date_to]):
        return jsonify({"error": "Missing parameters (lat, lng, date_from, date_to)"}), 400
    
    try:
        from timeseries_processor import get_timeseries
        result = get_timeseries(lat, lng, date_from, date_to, product)
        return jsonify(result)
    except Exception as e:
        app.logger.exception("Timeseries Exception")
        return jsonify({"error": str(e)}), 500

# Обратная совместимость: старый эндпоинт
@app.route('/api/render_s5p')
def api_render_s5p():
    return api_render_netcdf()

@app.route('/api/download')
def api_download():
    sat = request.args.get('sat')
    date_str = request.args.get('date')
    bbox_str = request.args.get('bbox')
    product = request.args.get('product', '')
    searchid = request.args.get('searchid', '')
    params = request.args.get('params', '')
    
    if not all([sat, date_str, bbox_str]):
        return jsonify({"error": "Missing parameters", "status": "error"}), 400
        
    try:
        bbox = [float(x) for x in bbox_str.split(',')]
        success, msg, filepath = save_layer_data(sat, date_str, bbox, product, searchid, params)
        
        if success:
            return jsonify({"status": "success", "filepath": os.path.abspath(filepath)})
        else:
            return jsonify({"status": "error", "error": msg}), 500
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500

@app.route('/api/clear_saved_data')
def api_clear_saved_data():
    try:
        folder = os.path.join("data", "saved_layers")
        count = 0
        for filename in os.listdir(folder):
            file_path = os.path.join(folder, filename)
            if os.path.isfile(file_path):
                os.unlink(file_path)
                count += 1
        app.logger.info(f"Cleared {count} files from saved_layers")
        return jsonify({"status": "success", "cleared": count})
    except Exception as e:
        app.logger.error(f"Error clearing saved data: {e}")
        return jsonify({"status": "error", "error": str(e)}), 500

if __name__ == '__main__':
    os.makedirs(os.path.join("data", "saved_layers"), exist_ok=True)
    app.run(debug=True, port=5000)
