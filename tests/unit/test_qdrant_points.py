import uuid

from app.domain.qdrant_collection import DENSE_VECTOR_NAME
from app.domain.qdrant_points import build_point


def test_build_point_porte_id_vecteur_et_payload():
    unit_id = uuid.uuid4()
    point = build_point(unit_id=unit_id, page_id=42, vector=[0.1, 0.2, 0.3])
    assert point.id == unit_id
    assert point.vector == {DENSE_VECTOR_NAME: [0.1, 0.2, 0.3]}
    assert point.payload == {"page_id": 42, "unit_type": "section"}


def test_build_point_accepte_un_unit_type_different():
    point = build_point(
        unit_id=uuid.uuid4(), page_id=1, vector=[0.0], unit_type="autre"
    )
    assert point.payload["unit_type"] == "autre"
