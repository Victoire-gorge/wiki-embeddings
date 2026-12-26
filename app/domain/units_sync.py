"""Orchestration des étapes 3 et 4 du pipeline pour une page : construire
ses unités, les comparer à ce qui est déjà en base, écrire le résultat et
purger dans Qdrant les points des unités disparues.

Ne vectorise rien ici : l'écriture Qdrant que cette fonction déclenche est
une suppression (purge), jamais une création de point — les nouveaux
vecteurs sont la responsabilité de l'étape 5 (`app.domain.vectorization`),
qui tourne séparément sur l'ensemble des unités `embedded_at IS NULL`, pas
seulement celles de ce run.
"""

from collections.abc import Callable

import psycopg
from qdrant_client import QdrantClient

from app.domain.diff import DiffResult, diff_units
from app.domain.qdrant_points import delete_points
from app.domain.unit_construction import build_page_units
from app.domain.units_upsert import apply_diff, units_for_page


def sync_page_units(
    page: dict,
    cible: int,
    plancher: int,
    compte_tokens: Callable[[str], int],
    conn: psycopg.Connection,
    qdrant_client: QdrantClient,
    collection_name: str,
    delete_points_fn: Callable = delete_points,
) -> DiffResult:
    """Construit, diffe, écrit et purge les unités d'une page.

    `delete_points_fn` est injecté (comme les callables de
    `app.domain.pipeline`) pour pouvoir tester le calcul des `unit_id` à
    purger sans appeler Qdrant pour de vrai.

    Parameters
    ----------
    page : dict
        Un élément rendu par `extract_pages` (clés `page_id`, `wikitext`,
        ...).
    cible, plancher : int
        Paramètres de `build_page_units` (voir `docs/calibration.md`).
    compte_tokens : callable
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    qdrant_client : QdrantClient
    collection_name : str
    delete_points_fn : callable, optional

    Returns
    -------
    DiffResult
        Pour que l'appelant puisse compter les unités créées/supprimées.
    """
    unites = build_page_units(
        page["page_id"], page["wikitext"], cible, plancher, compte_tokens
    )
    existantes = units_for_page(page["page_id"], conn)
    diff = diff_units(unites, existantes)

    apply_diff(page["page_id"], diff, conn)

    a_purger = [unite.unit_id for unite in diff.deleted]
    a_purger.extend(ancienne.unit_id for ancienne, _ in diff.modified)
    delete_points_fn(qdrant_client, collection_name, a_purger)

    return diff
