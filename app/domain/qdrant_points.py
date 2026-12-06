import uuid

from qdrant_client import QdrantClient
from qdrant_client.http.models import PointStruct

from app.domain.embedding import Vector
from app.domain.qdrant_collection import DENSE_VECTOR_NAME, PAYLOAD_FIELDS


def build_payload(page_id: int, unit_type: str = "section") -> dict:
    """Construit le payload Qdrant d'une unité.

    Volontairement réduit à `page_id` et `unit_type` ici : `lang`,
    `page_type` et `production` viennent des propriétés de la page, pas
    de l'unité elle-même — à ajouter ici (et nulle part ailleurs) quand
    cette donnée existera en Python (étapes 1-2, pas encore écrites).

    L'assertion vérifie que les clés restent un sous-ensemble de
    `PAYLOAD_FIELDS` (`qdrant_collection.py`) — la même liste sert à
    créer les index de payload à la création de la collection. Les deux
    listes ne peuvent pas diverger silencieusement : si l'une évolue sans
    l'autre, ça casse ici plutôt que de produire un filtre qui ne trouve
    jamais rien.

    Parameters
    ----------
    page_id : int
        Page à laquelle appartient l'unité.
    unit_type : str, optional
        Discriminant du schéma d'unités. `"section"` en v1.

    Returns
    -------
    dict
    """
    payload = {"page_id": page_id, "unit_type": unit_type}
    cles_inconnues = set(payload) - set(PAYLOAD_FIELDS)
    assert not cles_inconnues, f"clés hors de PAYLOAD_FIELDS : {cles_inconnues}"
    return payload


def build_point(unit_id: uuid.UUID, vector: Vector, payload: dict) -> PointStruct:
    """Assemble un point Qdrant à partir d'un id, d'un vecteur et d'un payload.

    `id` = `unit_id`, pour que le même identifiant retrouve la ligne
    `units` correspondante en base. Ne connaît rien des noms de champs
    du payload — c'est `build_payload` qui en répond, pour que cette
    fonction n'ait rien à changer quand le payload s'enrichit.

    Parameters
    ----------
    unit_id : uuid.UUID
        Identifiant de l'unité, partagé avec la ligne `units` en base.
    vector : Vector
        Vecteur dense de l'unité.
    payload : dict
        Construit par `build_payload`.

    Returns
    -------
    PointStruct
        Point prêt pour `upsert_units`.
    """
    return PointStruct(
        id=unit_id, vector={DENSE_VECTOR_NAME: vector}, payload=payload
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
