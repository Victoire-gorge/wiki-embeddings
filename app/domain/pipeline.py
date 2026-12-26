"""Orchestration d'un run incrémental complet (étapes 1 à 5, et le minimum
de l'étape 8 — clore la ligne `runs`, sans la détection de pic
d'anomalies).

Relie `start_run` → `last_watermark` → `fetch_recent_changes` +
`fetch_delete_events` → `modified_page_titles` + `deleted_page_titles` →
`extract_pages` → `upsert_pages` + `record_errors` → `delete_pages_by_title`
→ `sync_page_units` (par page) → `embed_pending_units` (une fois, sur tout
le run) → `finish_run`. `start_run` est commité tout de suite (pour que la
ligne `runs` survive même si le reste échoue et doit être annulé) ; le
reste du travail n'est commité qu'une fois en fin de run si tout réussit,
sinon annulé entièrement (CLAUDE.md, « le curseur n'avance qu'en cas de run
complet réussi »).

`embed_pending_units` est volontairement dans le même bloc `try` que le
reste : une panne (API indisponible, plafond de dépense dépassé) fait
échouer le run entier, comme n'importe quelle panne réseau wiki déjà
observée (voir docs/todo.md, « 500 intermittents »). Ce n'est pas une perte
: `sync_page_units` est idempotent (rejouer produit un diff « inchangé »),
le watermark n'avance pas, et `embedded_at IS NULL` reste le mécanisme de
reprise — rien à redévelopper pour qu'un run suivant rattrape tout.

Les titres candidats à suppression (`deleted_page_titles`, d'après le
journal de suppression) sont fusionnés avec les titres modifiés avant
l'appel à `extract_pages`, pas traités à part : seul cet appel vérifie en
direct si le titre est encore manquant au moment du run (une page
supprimée puis restaurée dans la même fenêtre ne doit pas être effacée à
tort — mesuré sur le vrai wiki, voir docs/todo.md). Une page confirmée
absente (`step == "missing"` dans les erreurs d'`extract_pages`) est
supprimée de `pages` ; `delete_pages_by_title` ne purge pas les points
Qdrant correspondants (voir sa docstring).

Pas encore relié à un point d'entrée déclenchable de l'extérieur (HTTP) :
appelé directement pour l'instant — le choix d'un framework web est une
décision à part (voir docs/todo.md).
"""

import logging
from datetime import datetime, timezone

import psycopg
from qdrant_client import QdrantClient

from app.domain.embedding import EmbeddingBackend
from app.domain.extraction import extract_pages
from app.domain.pages_upsert import delete_pages_by_title, upsert_pages
from app.domain.qdrant_collection import ensure_collection
from app.domain.recent_changes import deleted_page_titles, modified_page_titles
from app.domain.run_errors import record_errors
from app.domain.runs import finish_run, last_watermark, start_run
from app.domain.units_sync import sync_page_units
from app.domain.vectorization import embed_pending_units
from app.domain.wiki_api import fetch_delete_events, fetch_recent_changes

logger = logging.getLogger(__name__)

# Premier run (aucun watermark en base) : traite tout le wiki comme modifié,
# depuis cette date très ancienne. Sans risque tant que ce run est déclenché
# à la main — voir docs/todo.md, à revisiter avant tout déclenchement
# automatique (n8n/HTTP).
_EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)

# Reprises des notebooks d'exploration 03 et 05 (docs/calibration.md) :
# valeurs utilisées en pratique, pas encore une calibration au sens de ce
# document (pas de comparaison sur le jeu annoté).
_CIBLE = 500
_PLANCHER = 50


def run_incremental(
    conn: psycopg.Connection,
    api_url: str,
    lang: str,
    embedding_backend: EmbeddingBackend,
    qdrant_client: QdrantClient,
    fetch_recent_changes_fn=fetch_recent_changes,
    fetch_delete_events_fn=fetch_delete_events,
    extract_pages_fn=extract_pages,
    ensure_collection_fn=ensure_collection,
    sync_page_units_fn=sync_page_units,
    embed_pending_units_fn=embed_pending_units,
) -> dict:
    """Exécute un run incrémental complet.

    Parameters
    ----------
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL.
    api_url : str
        URL de `api.php` du wiki interrogé.
    lang : str
        Langue du wiki interrogé.
    embedding_backend : EmbeddingBackend
        Utilisé pour compter les tokens (étape 3) et vectoriser (étape 5) —
        les deux doivent rester le même modèle, d'où un seul paramètre.
    qdrant_client : QdrantClient
    fetch_recent_changes_fn, fetch_delete_events_fn, extract_pages_fn,
    ensure_collection_fn, sync_page_units_fn, embed_pending_units_fn : callable
        Optionnels, injectés pour les tests (simuler le wiki ou Qdrant sans
        réseau réel) ; par défaut les vraies fonctions.

    Returns
    -------
    dict
        `run_id`, `pages_scanned`, `pages_assembled`, `pages_deleted`,
        `errors`, `units_created`, `units_embedded`.
    """
    run_id = start_run(conn)
    conn.commit()

    since = last_watermark(conn)
    if since is None:
        since = _EPOCH
        logger.warning(
            "run %d : aucun watermark trouvé, import complet du wiki depuis "
            "%s (premier run, pas un incrément)",
            run_id,
            since,
        )

    new_watermark = datetime.now(timezone.utc)
    titles: list[str] = []
    units_created = 0

    try:
        raw_recentchanges = fetch_recent_changes_fn(since, api_url)
        raw_delete_events = fetch_delete_events_fn(since, api_url)
        modified = modified_page_titles(raw_recentchanges)
        candidats_supprimes = deleted_page_titles(raw_delete_events)
        titles = list(dict.fromkeys(modified + candidats_supprimes))

        pages, errors = extract_pages_fn(titles, lang, api_url)
        upsert_pages(pages, conn)
        record_errors(errors, run_id, conn)

        titres_absents = [e["title"] for e in errors if e["step"] == "missing"]
        delete_pages_by_title(titres_absents, conn)

        collection_name = ensure_collection_fn(
            qdrant_client, embedding_backend.model_name, embedding_backend.dimension
        )
        for page in pages:
            diff = sync_page_units_fn(
                page,
                _CIBLE,
                _PLANCHER,
                embedding_backend.count_tokens,
                conn,
                qdrant_client,
                collection_name,
            )
            units_created += len(diff.new) + len(diff.modified)

        resultat_embedding = embed_pending_units_fn(
            conn, embedding_backend, qdrant_client, collection_name
        )
    except Exception:
        conn.rollback()
        finish_run(conn, run_id, status="failed", pages_scanned=len(titles))
        conn.commit()
        raise

    finish_run(
        conn,
        run_id,
        status="success",
        watermark=new_watermark,
        pages_scanned=len(titles),
        units_created=units_created,
        units_embedded=resultat_embedding["unit_count"],
    )
    conn.commit()

    return {
        "run_id": run_id,
        "pages_scanned": len(titles),
        "pages_assembled": len(pages),
        "pages_deleted": len(titres_absents),
        "errors": len(errors),
        "units_created": units_created,
        "units_embedded": resultat_embedding["unit_count"],
    }
