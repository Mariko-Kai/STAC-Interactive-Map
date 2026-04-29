from abc import ABC, abstractmethod

class BaseMapBuilder(ABC):
    """
    Абстрактный интерфейс для построителя интерактивных карт.
    """

    @abstractmethod
    def add_vector_boundary(self, geojson_path: str, name: str, color: str) -> None:
        pass

    @abstractmethod
    def add_bbox_rectangle(self, bbox: list, name: str, color: str) -> None:
        pass

    @abstractmethod
    def add_raster_layer(self, val_matrix, lon_matrix, lat_matrix, bbox: list, name: str, **kwargs) -> None:
        pass

    @abstractmethod
    def add_stac_tile_layer(self, item_id: str, collection_id: str, name: str, assets: str = "visual") -> None:
        """Добавляет слой напрямую через Tile Server STAC (например, Microsoft Planetary Computer)"""
        pass

    @abstractmethod
    def add_advanced_stac_layer(self, bbox: list, name: str) -> None:
        """Добавляет слой с клиентским интерфейсом для выбора спутников и пресетов."""
        pass

    @abstractmethod
    def save(self, filepath: str) -> None:
        pass
