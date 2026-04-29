from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple

class BaseSatelliteFetcher(ABC):
    """
    Абстрактный интерфейс для поиска и загрузки спутниковых данных (STAC).
    """

    @abstractmethod
    def find_items(self, bbox: list, time_period: str, max_cloud_cover: float) -> List[dict]:
        """Поиск сцен (items) по заданным критериям."""
        pass

    @abstractmethod
    def fetch_data(self, bbox: list, time_period: str, max_cloud_cover: float, bands: Optional[List[str]] = None) -> Dict:
        """Скачивание данных в виде массивов."""
        pass
