import uuid

from qdrant_client import QdrantClient
from qdrant_client.http.models import PointStruct

from app.domain.embedding import Vector
from app.domain.qdrant_collection import DENSE_VECTOR_NAME


def build_point(
    unit_id: uuid.UUID, page_id: int, vector: Vector, unit_type: str = "section"
) -> PointStruct:
    """Construit un point Qdrant pour une unité.

    `id` = `unit_id`, pour que le même identifiant retrouve la ligne
    `units` correspondante en base. Payload volontairement réduit à
    `page_id` et `unit_type` ici : `lang`, `page_type` et `production`
    viennent des propriétés de la page, pas de l'unité elle-même — à
    ajouter quand cette donnée existera en Python (étapes 1-2, pas
    encore écrites).

    Parameters
    ----------
    unit_id : uuid.UUID
        Identifiant de l'unité, partagé avec la ligne `units` en base.
    page_id : int
        Page à laquelle appartient l'unité.
    vector : Vector
        Vecteur dense de l'unité.
    unit_type : str, optional
        Discriminant du schéma d'unités. `"section"` en v1.

    Returns
    -------
    PointStruct
        Point prêt pour `upsert_units`.
    """
    return PointStruct(
        id=unit_id,
        vector={DENSE_VECTOR_NAME: vector},
        payload={"page_id": page_id, "unit_type": unit_type},
    )


def upsert_units(
    client: QdrantClient, collection_name: str, points: list[PointStruct]
) -> None:
    """Écrit des points dans une collection Qdrant.

    Non testé unitairement (pas de valeur à mocker un appel à Qdrant) ;
    vérifié manuellement, voir notebooks/05.

    Parameters
    ----------
    client : QdrantClient
    collection_name : str
    points : list[PointStruct]
    """
    client.upsert(collection_name=collection_name, points=points)
