from flask import Flask, render_template, request, jsonify, send_file, send_from_directory
import csv
import os
import sys
import logging
import tempfile
import threading

# Настройка логирования в файл
logging.basicConfig(
    level=os.environ.get("STAC_LOG_LEVEL", "INFO").upper(),
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler("app.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
for noisy in ("fsspec", "urllib3", "matplotlib", "h5py", "PIL"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

sys.path.append(os.path.join(os.path.dirname(__file__), 'src'))

from netcdf_processor import estimate_overlay, render_overlay
from downloader import SAVE_DIR, DownloadError, save_layer_data
from pollution_analyzer import PollutionAnalyzer
from satellite_catalog import get_catalog
from s5p import DEFAULT_PRODUCT, S5P_COLLECTION
from validation import (
    InvalidParameter,
    parse_agg,
    parse_bbox,
    parse_date,
    parse_point,
    parse_product,
    parse_range,
    require,
)

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "output")
_export_lock = threading.Lock()

app = Flask(__name__)
app.json.sort_keys = False
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

logger = logging.getLogger("stac")


@app.errorhandler(InvalidParameter)
def handle_invalid_parameter(exc):
    return jsonify({"error": str(exc)}), 400


@app.errorhandler(DownloadError)
def handle_download_error(exc):
    return jsonify({"status": "error", "error": str(exc)}), 422


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


def internal_error(message):
    logger.exception(message)
    return jsonify({"status": "error", "error": "Внутренняя ошибка сервера, подробности в app.log."}), 500


def timeseries_location():
    bbox_str = request.args.get('bbox')
    if bbox_str:
        return parse_bbox(bbox_str), None
    point = parse_point(request.args.get('lat', type=float), request.args.get('lng', type=float))
    if point is None:
        raise InvalidParameter("Укажите bbox или точку (lat, lng).")
    return None, point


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
    date_str = parse_date(request.args.get('date'))
    product = parse_product(request.args.get('product'))
    bbox = parse_bbox(request.args.get('bbox'))
    try:
        img_buf, meta, err = render_overlay(date_str, product, bbox)
    except Exception:
        return internal_error("NetCDF Rendering Exception")
    if err:
        return jsonify({"error": err}), 404
    logger.info("NetCDF render %s %s -> %s, %s granules", date_str, product, meta["date"], meta["granules"])
    response = send_file(img_buf, mimetype='image/png')
    response.headers["X-S5P-Date"] = meta["date"]
    response.headers["X-S5P-Granules"] = str(meta["granules"])
    return response

@app.route('/api/render_netcdf/estimate')
def api_render_netcdf_estimate():
    date_str = parse_date(request.args.get('date'))
    product = parse_product(request.args.get('product'))
    bbox = parse_bbox(request.args.get('bbox'))
    try:
        return jsonify(estimate_overlay(date_str, product, bbox))
    except Exception:
        return internal_error("NetCDF estimate exception")

@app.route('/api/timeseries/estimate')
def api_timeseries_estimate():
    date_from, date_to = parse_range(request.args.get('date_from'), request.args.get('date_to'))
    product = parse_product(request.args.get('product', DEFAULT_PRODUCT))
    bbox, point = timeseries_location()
    try:
        return jsonify(PollutionAnalyzer(product=product).estimate(date_from, date_to, bbox=bbox, point=point))
    except Exception:
        return internal_error("Timeseries estimate exception")

def export_timeseries(analyzer, raw_result):
    with _export_lock:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        fd, tmp_csv = tempfile.mkstemp(dir=OUTPUT_DIR, suffix=".csv")
        # Сохранение в CSV
        with os.fdopen(fd, mode='w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            unit_label = raw_result.get("unit", "mol/m²")
            writer.writerow(["Date", f"Value ({unit_label})"])
            for d, v in zip(raw_result.get("dates", []), raw_result.get("values", [])):
                writer.writerow([d, v])
        os.replace(tmp_csv, os.path.join(OUTPUT_DIR, "timeseries.csv"))
        # Рендеринг и сохранение PNG-графика
        if raw_result.get("dates"):
            analyzer.plot_chart(raw_result, save_path=os.path.join(OUTPUT_DIR, "timeseries_chart.png"))

@app.route('/api/timeseries')
def api_timeseries():
    """Возвращает временной ряд значений S5P для указанной точки или зоны (BBox)."""
    date_from, date_to = parse_range(request.args.get('date_from'), request.args.get('date_to'))
    product = parse_product(request.args.get('product', DEFAULT_PRODUCT))
    agg_method = parse_agg(request.args.get('agg_method', 'mean'))
    bbox, point = timeseries_location()

    analyzer = PollutionAnalyzer(product=product)
    try:
        raw_result = analyzer.get_timeseries(
            date_from=date_from,
            date_to=date_to,
            bbox=bbox,
            point=point,
            agg_method=agg_method
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        return internal_error("Timeseries Exception")

    # Преобразуем формат PollutionAnalyzer в формат, ожидаемый фронтендом
    points = [
        {"date": d, "value": round(float(v), 10)}
        for d, v in zip(raw_result.get("dates", []), raw_result.get("values", []))
    ]
    result = {
        "points": points,
        "product_info": {
            "label": analyzer.label,
            "unit": raw_result.get("unit", analyzer.unit)
        },
        "count": len(points)
    }
    # Автоматически сохраняем данные в CSV и PNG график на сервере
    try:
        export_timeseries(analyzer, raw_result)
    except Exception as export_err:
        logger.error("Error exporting timeseries files on server: %s", export_err)
    return jsonify(result)

@app.route('/api/download', methods=['POST'])
def api_download():
    body = request.get_json(silent=True) or {}
    sat = require(body.get('sat'), 'sat')
    bbox = parse_bbox(body.get('bbox'))
    if sat == S5P_COLLECTION:
        label = parse_date(body.get('date'))
        product = parse_product(body.get('product'))
    else:
        label = str(body.get('label') or 'layer')[:80]
        product = ''
    try:
        saved = save_layer_data(
            sat, label, bbox, product,
            searchid=body.get('searchid'), params=body.get('params'), preset=body.get('preset'),
        )
    except DownloadError:
        raise
    except Exception:
        return internal_error("Download exception")
    logger.info("Saved layer %s", saved["file"])
    return jsonify({"status": "success", **saved, "url": f"/api/saved/{saved['file']}"})

@app.route('/api/saved/<path:name>')
def api_saved(name):
    return send_from_directory(SAVE_DIR, name, as_attachment=True)

@app.route('/api/clear_saved_data', methods=['POST'])
def api_clear_saved_data():
    count = 0
    if os.path.isdir(SAVE_DIR):
        for entry in os.scandir(SAVE_DIR):
            if entry.is_file():
                os.unlink(entry.path)
                count += 1
    logger.info("Cleared %s files from saved_layers", count)
    return jsonify({"status": "success", "cleared": count})

if __name__ == '__main__':
    from waitress import serve

    os.makedirs(SAVE_DIR, exist_ok=True)
    host = os.environ.get("STAC_HOST", "127.0.0.1")
    port = int(os.environ.get("STAC_PORT", "5000"))
    logger.info("Serving on http://%s:%s", host, port)
    serve(app, host=host, port=port, threads=int(os.environ.get("STAC_THREADS", "8")))
