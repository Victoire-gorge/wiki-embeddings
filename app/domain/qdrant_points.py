import uuid

from qdrant_client import QdrantClient
from qdrant_client.http.models import PointStruct

from app.domain.embedding import Vector
from app.domain.qdrant_collection import DENSE_VECTOR_NAME, PAYLOAD_FIELDS


def build_payload(
    page_id: int,
    lang: str,
    page_type: str | None = None,
    production: str | list[str] | None = None,
    unit_type: str = "section",
) -> dict:
    """Construit le payload Qdrant d'une unité.

    `lang` est une propriété du wiki interrogé, pas du contenu de la page
    (CLAUDE.md : « colonne réelle : vient du wiki interrogé, pas des
    propriétés ») — obligatoire, pas de défaut : une unité réelle a toujours
    une langue connue, un défaut silencieux masquerait un appelant qui l'a
    oubliée plutôt que de le signaler.

    `page_type` et `production` sont optionnels, eux, parce que la page dont
    vient l'unité peut réellement ne pas les avoir (CLAUDE.md : « chaque
    propriété est optionnelle » — mesuré, `page_type` absent sur ~3 % des
    pages). Omis du payload quand `None`, jamais stocké comme `null` : une
    propriété absente de la page doit rester absente du payload.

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
    lang : str
        Langue du wiki interrogé (ex. `"fr"`).
    page_type : str, optional
        Propriété SMW `page_type` de la page, si elle existe.
    production : str or list[str], optional
        Propriété SMW `production` de la page, si elle existe (multivaluée
        possible).
    unit_type : str, optional
        Discriminant du schéma d'unités. `"section"` en v1.

    Returns
    -------
    dict
    """
    payload = {"page_id": page_id, "lang": lang, "unit_type": unit_type}
    if page_type is not None:
        payload["page_type"] = page_type
    if production is not None:
        payload["production"] = production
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


def delete_points(
    client: QdrantClient, collection_name: str, unit_ids: list[uuid.UUID]
) -> None:
    """Supprime des points d'une collection Qdrant, par `unit_id`.

    Purge les unités disparues (CLAUDE.md : « les unités disparues
    doivent voir leurs points supprimés dans Qdrant, sinon des vecteurs
    orphelins remontent indéfiniment »). Ne fait rien si `unit_ids` est
    vide : `client.delete` avec une liste vide est un no-op côté Qdrant,
    mais autant l'éviter plutôt que de dépendre de ce détail.

    Non testé unitairement (même raison que `upsert_units`) ; vérifié
    manuellement contre le Qdrant local.

    Parameters
    ----------
    client : QdrantClient
    collection_name : str
    unit_ids : list[uuid.UUID]
    """
    if not unit_ids:
        return
    client.delete(collection_name=collection_name, points_selector=unit_ids)
