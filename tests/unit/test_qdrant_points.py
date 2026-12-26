import uuid

from app.domain.qdrant_collection import DENSE_VECTOR_NAME
from app.domain.qdrant_points import build_payload, build_point


def test_build_payload_contient_page_id_lang_et_unit_type():
    assert build_payload(page_id=42, lang="fr") == {
        "page_id": 42,
        "lang": "fr",
        "unit_type": "section",
    }


def test_build_payload_accepte_un_unit_type_different():
    payload = build_payload(page_id=1, lang="fr", unit_type="autre")
    assert payload["unit_type"] == "autre"


def test_build_payload_omet_page_type_et_production_quand_absents():
    payload = build_payload(page_id=42, lang="fr")
    assert "page_type" not in payload
    assert "production" not in payload


def test_build_payload_inclut_page_type_et_production_quand_connus():
    payload = build_payload(
        page_id=42, lang="fr", page_type="Pratique", production=["Blé", "Maïs"]
    )
    assert payload["page_type"] == "Pratique"
    assert payload["production"] == ["Blé", "Maïs"]


def test_build_point_assemble_id_vecteur_et_payload():
    unit_id = uuid.uuid4()
    payload = build_payload(page_id=42, lang="fr")
    point = build_point(unit_id=unit_id, vector=[0.1, 0.2, 0.3], payload=payload)
    assert point.id == unit_id
    assert point.vector == {DENSE_VECTOR_NAME: [0.1, 0.2, 0.3]}
    assert point.payload == payload
