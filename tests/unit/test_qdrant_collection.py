from app.domain.qdrant_collection import PAYLOAD_FIELDS, collection_name


def test_collection_name_pour_text_embedding_3_small():
    assert collection_name("text-embedding-3-small", 1536) == "wiki_units_3small_1536"


def test_collection_name_change_avec_la_dimension():
    petite = collection_name("text-embedding-3-small", 768)
    grande = collection_name("text-embedding-3-small", 1536)
    assert petite != grande


def test_collection_name_change_avec_le_modele():
    small = collection_name("text-embedding-3-small", 1536)
    large = collection_name("text-embedding-3-large", 1536)
    assert small != large


def test_payload_fields_couvre_les_champs_de_claude_md():
    assert set(PAYLOAD_FIELDS) == {
        "page_id",
        "unit_type",
        "lang",
        "page_type",
        "production",
    }
