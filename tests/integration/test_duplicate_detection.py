"""Tests d'intégration pour app/domain/duplicate_detection.py.

`find_page_matches_fn` est toujours une fausse fonction (pas de recherche
Qdrant réelle), même raison que `test_units_sync.py` ne mocke pas Qdrant
mais fausse `delete_points_fn` : ici c'est la boucle par page et
l'agrégation qu'on veut vérifier, pas la recherche elle-même (voir la
docstring de `find_page_matches` — vérifiée manuellement, à part).
"""

import uuid

import psycopg
import pytest

from app.config.settings import settings
from app.domain.aggregation import RawMatch
from app.domain.duplicate_detection import detect_duplicates
from app.domain.pages_upsert import upsert_pages
from app.domain.runs import start_run


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.rollback()
    connexion.close()


@pytest.fixture
def run_id(conn):
    return start_run(conn)


def _page_minimale(page_id, lang="fr"):
    return {
        "page_id": page_id,
        "title": "Page de test",
        "url": "https://x",
        "lang": lang,
        "namespace": 0,
        "is_redirect": False,
        "revision_id": 1,
        "wikitext": "texte",
        "properties": {},
        "langlinks": [],
        "categories": [],
    }


def _inserer_unite(page_id, conn):
    unit_id = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO units (unit_id, page_id, unit_type, unit_index, "
            "text, content_hash, token_count) "
            "VALUES (%s, %s, 'section', 0, 'texte', 'h', 1)",
            (unit_id, page_id),
        )
    return unit_id


def test_detect_duplicates_agrege_et_ecrit_les_candidats(conn, run_id):
    upsert_pages([_page_minimale(950001), _page_minimale(950002)], conn)
    unit_a = _inserer_unite(950001, conn)
    unit_b = _inserer_unite(950002, conn)

    appels = []

    def fake_find_page_matches(
        page_id, lang, conn, qdrant_client, collection_name, limit, score_threshold
    ):
        appels.append(page_id)
        if page_id == 950001:
            return [
                RawMatch(
                    page_a=950001, unit_a=unit_a, page_b=950002, unit_b=unit_b,
                    score=0.9,
                )
            ]
        return []

    candidats = detect_duplicates(
        pages=[_page_minimale(950001), _page_minimale(950002)],
        conn=conn,
        qdrant_client=None,
        collection_name="test",
        run_id=run_id,
        model_name="text-embedding-3-small",
        limit=10,
        score_threshold=0.5,
        seuil_candidat=0.8,
        find_page_matches_fn=fake_find_page_matches,
    )

    assert appels == [950001, 950002]
    assert len(candidats) == 1
    assert (candidats[0].page_a, candidats[0].page_b) == (950001, 950002)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT score FROM duplicate_candidates WHERE page_a = %s AND page_b = %s",
            (950001, 950002),
        )
        assert cur.fetchone() == (pytest.approx(0.9),)


def test_detect_duplicates_n_ecrit_rien_sous_le_seuil_de_candidat(conn, run_id):
    upsert_pages([_page_minimale(950003), _page_minimale(950004)], conn)
    unit_a = _inserer_unite(950003, conn)
    unit_b = _inserer_unite(950004, conn)

    def fake_find_page_matches(
        page_id, lang, conn, qdrant_client, collection_name, limit, score_threshold
    ):
        if page_id == 950003:
            return [
                RawMatch(
                    page_a=950003, unit_a=unit_a, page_b=950004, unit_b=unit_b,
                    score=0.3,
                )
            ]
        return []

    candidats = detect_duplicates(
        pages=[_page_minimale(950003), _page_minimale(950004)],
        conn=conn,
        qdrant_client=None,
        collection_name="test",
        run_id=run_id,
        model_name="text-embedding-3-small",
        limit=10,
        score_threshold=0.5,
        seuil_candidat=0.8,
        find_page_matches_fn=fake_find_page_matches,
    )

    assert candidats == []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM duplicate_candidates "
            "WHERE page_a = %s AND page_b = %s",
            (950003, 950004),
        )
        assert cur.fetchone() == (0,)
