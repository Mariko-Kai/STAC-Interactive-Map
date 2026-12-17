from datetime import datetime

from s5p import S5P_PRODUCTS

AGG_METHODS = ("mean", "max", "p90")
MAX_RANGE_DAYS = 366


class InvalidParameter(ValueError):
    pass


def require(value, name):
    if value is None or value == "":
        raise InvalidParameter(f"Не указан параметр '{name}'.")
    return value


def parse_date(value, name="date"):
    require(value, name)
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise InvalidParameter(f"Параметр '{name}' должен быть датой ГГГГ-ММ-ДД.") from None


def parse_range(date_from, date_to):
    start = parse_date(date_from, "date_from")
    end = parse_date(date_to, "date_to")
    days = (datetime.strptime(end, "%Y-%m-%d") - datetime.strptime(start, "%Y-%m-%d")).days
    if days < 0:
        raise InvalidParameter("Начало периода позже конца.")
    if days > MAX_RANGE_DAYS:
        raise InvalidParameter(f"Период длиннее {MAX_RANGE_DAYS} дней.")
    return start, end


def parse_bbox(value, name="bbox"):
    try:
        bbox = [float(x) for x in str(require(value, name)).split(",")]
    except ValueError:
        raise InvalidParameter(f"Параметр '{name}' должен быть четырьмя числами через запятую.") from None
    if len(bbox) != 4 or any(x != x for x in bbox):
        raise InvalidParameter(f"Параметр '{name}' должен быть четырьмя числами через запятую.")
    west, south, east, north = bbox
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise InvalidParameter(f"Параметр '{name}' вне допустимых границ.")
    return bbox


def parse_point(lat, lng):
    if lat is None or lng is None:
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise InvalidParameter("Координаты точки вне допустимых границ.")
    return (lat, lng)


def parse_product(value):
    if value not in S5P_PRODUCTS:
        raise InvalidParameter("Неизвестный продукт Sentinel-5P.")
    return value


def parse_agg(value):
    if value not in AGG_METHODS:
        raise InvalidParameter("Неизвестный метод агрегации.")
    return value
