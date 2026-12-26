"""Étape 5 du pipeline : vectorisation.

Tourne une seule fois par run, sur l'ensemble des unités `embedded_at IS
NULL` (`units_pending_embedding`) — pas seulement les pages traitées par ce
run (CLAUDE.md : le `NULL` sert de mécanisme de reprise après incident).

Ordre d'écriture obligatoire : Qdrant d'abord, `embedded_at` ensuite
(CLAUDE.md, « ordre d'écriture à l'étape 5 ») — une interruption entre les
deux laisse `embedded_at` à `NULL`, donc le vecteur manquant est retraité
au run suivant, jamais perdu silencieusement.
"""

import logging
from collections.abc import Callable

import psycopg
from qdrant_client import QdrantClient

from app.domain.embedding import EmbeddingBackend
from app.domain.embedding_budget import assert_within_cap, estimate_spending
from app.domain.pages_upsert import fetch_page_context
from app.domain.qdrant_points import build_payload, build_point, upsert_units
from app.domain.units_upsert import mark_embedded, units_pending_embedding

logger = logging.getLogger(__name__)

# Anomalie, pas une histoire de coût : le backfill complet du corpus entier
# (68 433 unités, 19,4M tokens) coûte 0,39 $ (docs/calibration.md). Un run
# incrémental normal traite quelques dizaines à quelques centaines
# d'unités ; au-delà de ces plafonds, mieux vaut arrêter et journaliser que
# retraiter tout le wiki par accident (watermark mal réinitialisé, par
# exemple) — CLAUDE.md, « garde-fous de dépense à l'étape 5 ».
MAX_UNITS_PER_RUN = 2000
MAX_TOKENS_PER_RUN = 1_000_000


def embed_pending_units(
    conn: psycopg.Connection,
    embedding_backend: EmbeddingBackend,
    qdrant_client: QdrantClient,
    collection_name: str,
    dry_run: bool = False,
    max_units: int = MAX_UNITS_PER_RUN,
    max_tokens: int = MAX_TOKENS_PER_RUN,
    upsert_units_fn: Callable = upsert_units,
    units_pending_embedding_fn: Callable = units_pending_embedding,
) -> dict:
    """Vectorise toutes les unités en attente et marque `embedded_at`.

    `upsert_units_fn` est injecté (comme `delete_points_fn` dans
    `app.domain.units_sync`) pour tester la construction des points sans
    appeler Qdrant pour de vrai.

    En mode à blanc (`dry_run=True`), compte et chiffre sans appeler
    l'API ni toucher Qdrant ou la base — le plafond de dépense n'est alors
    pas vérifié, puisque rien n'est dépensé (CLAUDE.md : à utiliser avant
    un backfill ou un changement de découpage, justement pour mesurer un
    volume qui dépasserait le plafond en conditions réelles).

    Parameters
    ----------
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    embedding_backend : EmbeddingBackend
    qdrant_client : QdrantClient
    collection_name : str
    dry_run : bool, optional
    max_units, max_tokens : int, optional
        Plafonds passés à `assert_within_cap`.
    upsert_units_fn : callable, optional
    units_pending_embedding_fn : callable, optional
        Injecté pour les tests, pour ne pas dépendre de l'état global de
        la table `units` (cette étape n'est pas scopée à des pages
        précises, contrairement à `units_sync.sync_page_units`).

    Returns
    -------
    dict
        `unit_count`, `token_count`, `dry_run`.
    """
    unites = units_pending_embedding_fn(conn)
    estimation = estimate_spending(unites)

    if dry_run or not unites:
        return {
            "unit_count": estimation.unit_count,
            "token_count": estimation.token_count,
            "dry_run": dry_run,
        }

    assert_within_cap(estimation, max_units, max_tokens)

    contexte = fetch_page_context([unite.page_id for unite in unites], conn)
    vecteurs = embedding_backend.embed([unite.text for unite in unites])

    points = []
    for unite, vecteur in zip(unites, vecteurs):
        page_ctx = contexte[unite.page_id]
        payload = build_payload(
            page_id=unite.page_id,
            lang=page_ctx["lang"],
            page_type=page_ctx["page_type"],
            production=page_ctx["production"],
        )
        points.append(build_point(unite.unit_id, vecteur, payload))

    upsert_units_fn(qdrant_client, collection_name, points)
    mark_embedded(
        [unite.unit_id for unite in unites], embedding_backend.model_name, conn
    )

    return {
        "unit_count": estimation.unit_count,
        "token_count": estimation.token_count,
        "dry_run": False,
    }
