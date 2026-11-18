"""YOLO-treningsserver for rørinspeksjonsvideoer.

Egen tjeneste atskilt fra ``server/`` (operativ inferens) og ``vlm_server/``.
Bygger YOLO-datasett fra videoer, håndhever fryseporten i
``server/dataset_taxonomies.json`` og starter trening først når porten er
bestått. Testsettet brukes aldri til modellvalg.
"""

__version__ = "0.1.0"
