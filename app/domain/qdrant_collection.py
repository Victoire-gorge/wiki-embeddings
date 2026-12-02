from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Distance,
    PayloadSchemaType,
    SparseVectorParams,
    VectorParams,
)

DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"

# Uniquement ce sur quoi on filtre pendant la recherche — jamais de titre,
# d'URL ni de texte (CLAUDE.md, « Qdrant — index jetable »). Liste unique :
# sert à la fois à créer les index ici et, plus tard, à construire le
# payload des points à l'étape 5.
PAYLOAD_FIELDS: dict[str, PayloadSchemaType] = {
    "page_id": PayloadSchemaType.INTEGER,
    "unit_type": PayloadSchemaType.KEYWORD,
    "lang": PayloadSchemaType.KEYWORD,
    "page_type": PayloadSchemaType.KEYWORD,
    "production": PayloadSchemaType.KEYWORD,
}


def collection_name(model_name: str, dimension: int) -> str:
    """Un nom par modèle : changer de modèle crée une collection plutôt que
    d'écraser l'ancienne, ce qui permet d'en faire tourner deux en
    parallèle pour les comparer (CLAUDE.md, « Qdrant — index jetable »).

    Le slug est taillé pour les noms `text-embedding-*` d'OpenAI, seul cas
    réel aujourd'hui — pas conçu pour un futur modèle local qui n'existe
    pas encore.
    """
    slug = model_name.removeprefix("text-embedding-").replace("-", "")
    return f"wiki_units_{slug}_{dimension}"


def ensure_collection(client: QdrantClient, model_name: str, dimension: int) -> str:
    """Crée la collection si elle n'existe pas encore (idempotent — on
    vérifie avant de créer, pas de retry/except autour d'une erreur "existe
    déjà"). Non testé unitairement : vérifié manuellement contre le Qdrant
    local (`docker compose up qdrant`), voir le notebook d'exploration.

    Le sparse est déclaré vide dès la création : Qdrant fige la
    configuration des vecteurs à la création d'une collection, l'ajouter
    après coup imposerait de tout recréer.
    """
    name = collection_name(model_name, dimension)
    if not client.collection_exists(name):
        client.create_collection(
            collection_name=name,
            vectors_config={
                DENSE_VECTOR_NAME: VectorParams(
                    size=dimension, distance=Distance.COSINE
                ),
            },
            sparse_vectors_config={
                SPARSE_VECTOR_NAME: SparseVectorParams(),
            },
        )
        for field_name, field_schema in PAYLOAD_FIELDS.items():
            client.create_payload_index(
                collection_name=name,
                field_name=field_name,
                field_schema=field_schema,
            )
    return name
