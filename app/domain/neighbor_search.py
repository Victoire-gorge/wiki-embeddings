from qdrant_client import QdrantClient
from qdrant_client.http.models import FieldCondition, Filter, MatchValue, ScoredPoint

from app.domain.embedding import Vector
from app.domain.qdrant_collection import DENSE_VECTOR_NAME


def build_neighbor_filter(exclude_page_id: int, lang: str | None = None) -> Filter:
    """Construit le filtre Qdrant de la recherche de voisins.

    Exclut toujours la page elle-même — jamais une page avec elle-même,
    ni deux unités d'une même page (CLAUDE.md, « Exclusions ») — et
    filtre sur `lang` seulement quand il est fourni, puisque ce champ
    n'est pas encore dans le payload simplifié utilisé par les
    notebooks d'exploration.

    Parameters
    ----------
    exclude_page_id : int
        Page à exclure des résultats.
    lang : str, optional
        Langue à filtrer, si fournie.

    Returns
    -------
    Filter
    """
    must = [FieldCondition(key="lang", match=MatchValue(value=lang))] if lang else None
    exclude_page = FieldCondition(
        key="page_id", match=MatchValue(value=exclude_page_id)
    )
    return Filter(must=must, must_not=[exclude_page])


def search_neighbors(
    client: QdrantClient,
    collection_name: str,
    vector: Vector,
    exclude_page_id: int,
    limit: int,
    score_threshold: float,
    lang: str | None = None,
) -> list[ScoredPoint]:
    """Cherche les unités les plus proches d'un vecteur dans Qdrant.

    Non testé unitairement (pas de valeur à mocker un appel à Qdrant) ;
    vérifié manuellement, voir notebooks/05.

    `score_threshold` comme critère et `limit` comme garde-fou (CLAUDE.md,
    « Calibration ») : une unité qui atteint la limite est un signal à
    examiner, probablement du texte répétitif.

    Parameters
    ----------
    client : QdrantClient
    collection_name : str
    vector : Vector
        Vecteur de requête.
    exclude_page_id : int
        Page à exclure des résultats (voir `build_neighbor_filter`).
    limit : int
        Garde-fou, pas un critère de pertinence.
    score_threshold : float
        Critère de pertinence.
    lang : str, optional

    Returns
    -------
    list[ScoredPoint]
    """
    query_filter = build_neighbor_filter(exclude_page_id, lang)
    response = client.query_points(
        collection_name=collection_name,
        query=vector,
        using=DENSE_VECTOR_NAME,
        query_filter=query_filter,
        limit=limit,
        score_threshold=score_threshold,
    )
    return response.points
