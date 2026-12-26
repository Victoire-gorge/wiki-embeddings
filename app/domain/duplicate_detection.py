"""Détection de doublons : étape 6 (recherche de voisins, Qdrant en
lecture, rien en écriture) puis étape 7 (agrégation et écriture).

Pas encore appelé depuis `app.domain.pipeline.run_incremental` :
`limit`/`score_threshold` (étape 6) et `seuil_candidat` (étape 7) n'ont
aucune valeur établie par mesure (pas de jeu annoté, CLAUDE.md,
« Calibration ») — les câbler maintenant avec un nombre inventé
écrirait des lignes dans `duplicate_candidates`, table qu'on n'a pas le
droit de vider (décisions humaines). Câblage différé, voir docs/todo.md.
"""

import uuid
from collections.abc import Callable

import psycopg
from qdrant_client import QdrantClient

from app.domain.aggregation import PageCandidate, RawMatch, aggregate_candidates
from app.domain.candidates_upsert import upsert_candidates
from app.domain.neighbor_search import search_neighbors
from app.domain.units_upsert import embedded_units_for_page


def find_page_matches(
    page_id: int,
    lang: str,
    conn: psycopg.Connection,
    qdrant_client: QdrantClient,
    collection_name: str,
    limit: int,
    score_threshold: float,
) -> list[RawMatch]:
    """Cherche les voisins de chaque unité déjà vectorisée d'une page.

    Étape 6 : lit `units` (quelles unités chercher) et Qdrant (leurs
    voisins), n'écrit rien nulle part. Non testé unitairement pour la
    partie recherche elle-même (pas de valeur à mocker un appel à
    Qdrant, même raison que `search_neighbors`) ; vérifié manuellement
    contre le Qdrant local.

    Parameters
    ----------
    page_id : int
    lang : str
        Langue de la page, pour filtrer les voisins à la même langue.
    conn : psycopg.Connection
    qdrant_client : QdrantClient
    collection_name : str
    limit, score_threshold : int, float
        Paramètres de `search_neighbors` — pas de valeur par défaut, pas
        encore calibrés.

    Returns
    -------
    list[RawMatch]
    """
    matches = []
    for unite in embedded_units_for_page(page_id, conn):
        voisins = search_neighbors(
            qdrant_client,
            collection_name,
            vector=unite.unit_id,
            exclude_page_id=page_id,
            limit=limit,
            score_threshold=score_threshold,
            lang=lang,
        )
        matches.extend(
            RawMatch(
                page_a=page_id,
                unit_a=unite.unit_id,
                page_b=voisin.payload["page_id"],
                unit_b=uuid.UUID(str(voisin.id)),
                score=voisin.score,
            )
            for voisin in voisins
        )
    return matches


def detect_duplicates(
    pages: list[dict],
    conn: psycopg.Connection,
    qdrant_client: QdrantClient,
    collection_name: str,
    run_id: int,
    model_name: str,
    limit: int,
    score_threshold: float,
    seuil_candidat: float,
    find_page_matches_fn: Callable = find_page_matches,
) -> list[PageCandidate]:
    """Détecte et écrit les candidats de doublon pour les pages d'un run.

    Enchaîne `find_page_matches` (étape 6, par page) → `aggregate_candidates`
    (étape 7, une fois sur l'ensemble des correspondances du run, pas page
    par page — deux pages de ce même run peuvent partager un candidat) →
    `upsert_candidates` (écrit).

    `find_page_matches_fn` est injecté (comme `delete_points_fn` dans
    `app.domain.units_sync`) pour tester la boucle et l'agrégation sans
    appeler Qdrant pour de vrai.

    Parameters
    ----------
    pages : list[dict]
        Pages du run (clés `page_id`, `lang`).
    conn : psycopg.Connection
    qdrant_client : QdrantClient
    collection_name : str
    run_id : int
    model_name : str
    limit, score_threshold, seuil_candidat : int, float, float
        Pas de valeur par défaut, pas encore calibrés.
    find_page_matches_fn : callable, optional

    Returns
    -------
    list[PageCandidate]
        Les candidats écrits.
    """
    toutes_les_correspondances: list[RawMatch] = []
    for page in pages:
        toutes_les_correspondances.extend(
            find_page_matches_fn(
                page["page_id"],
                page["lang"],
                conn,
                qdrant_client,
                collection_name,
                limit,
                score_threshold,
            )
        )

    candidats = aggregate_candidates(toutes_les_correspondances, seuil_candidat)
    upsert_candidates(candidats, model_name, run_id, conn)
    return candidats
