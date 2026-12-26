"""Tests d'intégration pour l'orchestrateur de run (app/domain/pipeline.py).

Comme les autres tests de ce dossier : vraie base Postgres locale, pas de
mock du réseau (fausses fonctions injectées à la place). Particularité ici :
`run_incremental` commit réellement (c'est son rôle — voir son docstring).
Chaque test nettoie donc explicitement ce qu'il a écrit, plutôt que de
compter sur un rollback en fin de test.
"""

import uuid
from datetime import datetime, timezone

import psycopg
import pytest

from app.config.settings import settings
from app.domain.diff import DiffResult
from app.domain.embedding import FakeEmbeddingBackend
from app.domain.pages_upsert import upsert_pages
from app.domain.pipeline import run_incremental
from app.domain.units import Unit


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.close()


def _aucune_collection(client, model_name, dimension):
    return "test-collection"


def _aucune_synchronisation_d_unites(
    page, cible, plancher, compte_tokens, conn, qdrant_client, collection_name
):
    return DiffResult(unchanged=[], new=[], deleted=[], moved=[], modified=[])


def _aucune_vectorisation(conn, embedding_backend, qdrant_client, collection_name):
    return {"unit_count": 0, "token_count": 0, "dry_run": False}


# Arguments communs à tous les tests de ce module : évitent tout appel à un
# vrai Qdrant (pas nécessaire pour tester l'orchestration de pipeline.py —
# voir app/domain/units_sync.py et vectorization.py pour ce qui touche
# vraiment Qdrant, avec leurs propres tests).
_SANS_QDRANT = {
    "embedding_backend": FakeEmbeddingBackend(),
    "qdrant_client": None,
    "ensure_collection_fn": _aucune_collection,
    "sync_page_units_fn": _aucune_synchronisation_d_unites,
    "embed_pending_units_fn": _aucune_vectorisation,
}


def _cleanup(conn, run_ids=(), page_ids=()):
    with conn.cursor() as cur:
        if run_ids:
            cur.execute(
                "DELETE FROM run_errors WHERE run_id = ANY(%s)", (list(run_ids),)
            )
            cur.execute("DELETE FROM runs WHERE run_id = ANY(%s)", (list(run_ids),))
        if page_ids:
            cur.execute("DELETE FROM pages WHERE page_id = ANY(%s)", (list(page_ids),))
    conn.commit()


def _page(page_id, **overrides):
    page = {
        "page_id": page_id,
        "title": "Page de test",
        "url": "https://x",
        "lang": "fr",
        "namespace": 0,
        "is_redirect": False,
        "revision_id": 1,
        "wikitext": "texte",
        "properties": {},
        "langlinks": [],
        "categories": [],
    }
    page.update(overrides)
    return page


def _aucun_evenement_de_suppression(since, api_url):
    return []


def test_run_incremental_premier_run_part_de_l_epoque(conn):
    vus = []

    def fake_fetch_recent_changes(since, api_url):
        vus.append(since)
        return []

    def fake_extract_pages(titles, lang, api_url):
        return [], []

    resultat = run_incremental(
        conn,
        api_url="x",
        lang="fr",
        fetch_recent_changes_fn=fake_fetch_recent_changes,
        fetch_delete_events_fn=_aucun_evenement_de_suppression,
        extract_pages_fn=fake_extract_pages,
        **_SANS_QDRANT,
    )
    try:
        assert vus[0].year == 2000
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status, watermark FROM runs WHERE run_id = %s",
                (resultat["run_id"],),
            )
            status, watermark = cur.fetchone()
            assert status == "success"
            assert watermark is not None
    finally:
        _cleanup(conn, run_ids=[resultat["run_id"]])


def test_run_incremental_utilise_le_watermark_du_dernier_succes(conn):
    ancien_watermark = datetime(2026, 6, 1, tzinfo=timezone.utc)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO runs (status, watermark) VALUES ('success', %s) "
            "RETURNING run_id",
            (ancien_watermark,),
        )
        premier_run_id = cur.fetchone()[0]
    conn.commit()

    vus = []

    def fake_fetch_recent_changes(since, api_url):
        vus.append(since)
        return []

    def fake_extract_pages(titles, lang, api_url):
        return [], []

    resultat = run_incremental(
        conn,
        api_url="x",
        lang="fr",
        fetch_recent_changes_fn=fake_fetch_recent_changes,
        fetch_delete_events_fn=_aucun_evenement_de_suppression,
        extract_pages_fn=fake_extract_pages,
        **_SANS_QDRANT,
    )
    try:
        assert vus[0] == ancien_watermark
    finally:
        _cleanup(conn, run_ids=[premier_run_id, resultat["run_id"]])


def test_run_incremental_persiste_les_pages_et_les_erreurs_en_cas_de_succes(conn):
    def fake_fetch_recent_changes(since, api_url):
        return []

    def fake_extract_pages(titles, lang, api_url):
        pages = [_page(910001)]
        errors = [
            {"step": "fetch", "title": "X", "page_id": None, "message": "boom"}
        ]
        return pages, errors

    resultat = run_incremental(
        conn,
        api_url="x",
        lang="fr",
        fetch_recent_changes_fn=fake_fetch_recent_changes,
        fetch_delete_events_fn=_aucun_evenement_de_suppression,
        extract_pages_fn=fake_extract_pages,
        **_SANS_QDRANT,
    )
    try:
        assert resultat["pages_assembled"] == 1
        assert resultat["errors"] == 1
        with conn.cursor() as cur:
            cur.execute("SELECT title FROM pages WHERE page_id = %s", (910001,))
            assert cur.fetchone() == ("Page de test",)
            cur.execute(
                "SELECT message FROM run_errors WHERE run_id = %s",
                (resultat["run_id"],),
            )
            assert cur.fetchone() == ("boom",)
    finally:
        _cleanup(conn, run_ids=[resultat["run_id"]], page_ids=[910001])


def test_run_incremental_echec_ne_fait_pas_avancer_le_watermark(conn):
    def fake_fetch_recent_changes(since, api_url):
        return []

    def fake_extract_pages(titles, lang, api_url):
        raise RuntimeError("panne simulée")

    captured_run_id = None
    try:
        with pytest.raises(RuntimeError):
            run_incremental(
                conn,
                api_url="x",
                lang="fr",
                fetch_recent_changes_fn=fake_fetch_recent_changes,
                fetch_delete_events_fn=_aucun_evenement_de_suppression,
                extract_pages_fn=fake_extract_pages,
                **_SANS_QDRANT,
            )
        with conn.cursor() as cur:
            cur.execute(
                "SELECT run_id, status, watermark FROM runs "
                "ORDER BY run_id DESC LIMIT 1"
            )
            captured_run_id, status, watermark = cur.fetchone()
            assert status == "failed"
            assert watermark is None
    finally:
        if captured_run_id is not None:
            _cleanup(conn, run_ids=[captured_run_id])


def test_run_incremental_supprime_une_page_confirmee_absente(conn):
    # La page existe déjà en base (upsertée par un run précédent). Un
    # événement de suppression (logevents, pageid 0) en fait un candidat ;
    # extract_pages confirme qu'elle est toujours manquante (PageNotFound,
    # step "missing") ; run_incremental la supprime de `pages`.
    upsert_pages([_page(910002, title="Page à supprimer")], conn)
    conn.commit()

    def fake_fetch_recent_changes(since, api_url):
        return []

    def fake_fetch_delete_events(since, api_url):
        return [{"title": "Page à supprimer", "pageid": 0}]

    titres_vus = []

    def fake_extract_pages(titles, lang, api_url):
        titres_vus.extend(titles)
        erreurs = [
            {
                "step": "missing",
                "title": "Page à supprimer",
                "page_id": None,
                "message": "Page à supprimer",
            }
        ]
        return [], erreurs

    resultat = run_incremental(
        conn,
        api_url="x",
        lang="fr",
        fetch_recent_changes_fn=fake_fetch_recent_changes,
        fetch_delete_events_fn=fake_fetch_delete_events,
        extract_pages_fn=fake_extract_pages,
        **_SANS_QDRANT,
    )
    try:
        assert "Page à supprimer" in titres_vus
        assert resultat["pages_deleted"] == 1
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM pages WHERE page_id = %s", (910002,))
            assert cur.fetchone() == (0,)
    finally:
        _cleanup(conn, run_ids=[resultat["run_id"]], page_ids=[910002])


def test_run_incremental_agrege_units_created_et_units_embedded(conn):
    def fake_fetch_recent_changes(since, api_url):
        return []

    def fake_extract_pages(titles, lang, api_url):
        return [_page(910003), _page(910004)], []

    pages_vues = []

    def fake_sync_page_units(
        page, cible, plancher, compte_tokens, conn, qdrant_client, collection_name
    ):
        pages_vues.append(page["page_id"])
        nouvelle = Unit(
            unit_index=0,
            heading=None,
            text="texte",
            content_hash="h",
            token_count=5,
            page_id=page["page_id"],
            unit_id=uuid.uuid4(),
        )
        return DiffResult(
            unchanged=[], new=[nouvelle], deleted=[], moved=[], modified=[]
        )

    def fake_embed_pending_units(
        conn, embedding_backend, qdrant_client, collection_name
    ):
        return {"unit_count": 7, "token_count": 100, "dry_run": False}

    sans_qdrant = {
        **_SANS_QDRANT,
        "sync_page_units_fn": fake_sync_page_units,
        "embed_pending_units_fn": fake_embed_pending_units,
    }

    resultat = run_incremental(
        conn,
        api_url="x",
        lang="fr",
        fetch_recent_changes_fn=fake_fetch_recent_changes,
        fetch_delete_events_fn=_aucun_evenement_de_suppression,
        extract_pages_fn=fake_extract_pages,
        **sans_qdrant,
    )
    try:
        assert pages_vues == [910003, 910004]
        assert resultat["units_created"] == 2
        assert resultat["units_embedded"] == 7
        with conn.cursor() as cur:
            cur.execute(
                "SELECT units_created, units_embedded FROM runs WHERE run_id = %s",
                (resultat["run_id"],),
            )
            assert cur.fetchone() == (2, 7)
    finally:
        _cleanup(conn, run_ids=[resultat["run_id"]], page_ids=[910003, 910004])
