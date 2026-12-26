import uuid

import psycopg
import pytest

from app.config.settings import settings
from app.domain.aggregation import PageCandidate, UnitEvidence
from app.domain.candidates_upsert import upsert_candidates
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


@pytest.fixture
def deux_pages(conn):
    upsert_pages(
        [
            _page_minimale(940001),
            _page_minimale(940002),
        ],
        conn,
    )
    return 940001, 940002


def _page_minimale(page_id):
    return {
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


def _paire_unites(page_a, page_b, conn):
    unit_a = _inserer_unite(page_a, conn)
    unit_b = _inserer_unite(page_b, conn)
    return (unit_a, unit_b) if unit_a < unit_b else (unit_b, unit_a)


def test_upsert_candidates_insere_un_candidat_et_ses_preuves(conn, run_id, deux_pages):
    page_a, page_b = deux_pages
    unit_a, unit_b = _paire_unites(page_a, page_b, conn)
    candidat = PageCandidate(
        page_a=page_a,
        page_b=page_b,
        score=0.9,
        evidence=[UnitEvidence(unit_a=unit_a, unit_b=unit_b, score=0.9)],
    )

    upsert_candidates([candidat], "text-embedding-3-small", run_id, conn)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT score, model_name, run_id, status FROM duplicate_candidates "
            "WHERE page_a = %s AND page_b = %s",
            (page_a, page_b),
        )
        score, model_name, vu_run_id, status = cur.fetchone()
        assert score == pytest.approx(0.9)
        assert model_name == "text-embedding-3-small"
        assert vu_run_id == run_id
        assert status == "new"

        cur.execute(
            "SELECT candidate_id FROM duplicate_candidates "
            "WHERE page_a = %s AND page_b = %s",
            (page_a, page_b),
        )
        candidate_id = cur.fetchone()[0]
        cur.execute(
            "SELECT unit_a, unit_b, score FROM candidate_evidence "
            "WHERE candidate_id = %s",
            (candidate_id,),
        )
        assert cur.fetchone() == (unit_a, unit_b, pytest.approx(0.9))


def test_upsert_candidates_rafraichit_le_score_sans_toucher_au_status(
    conn, run_id, deux_pages
):
    page_a, page_b = deux_pages
    unit_a, unit_b = _paire_unites(page_a, page_b, conn)
    premiere_preuve = UnitEvidence(unit_a=unit_a, unit_b=unit_b, score=0.6)
    upsert_candidates(
        [PageCandidate(page_a, page_b, 0.6, [premiere_preuve])],
        "text-embedding-3-small",
        run_id,
        conn,
    )
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE duplicate_candidates SET status = 'confirmed' "
            "WHERE page_a = %s AND page_b = %s",
            (page_a, page_b),
        )

    nouvelle_preuve = UnitEvidence(unit_a=unit_a, unit_b=unit_b, score=0.95)
    upsert_candidates(
        [PageCandidate(page_a, page_b, 0.95, [nouvelle_preuve])],
        "text-embedding-3-small",
        run_id,
        conn,
    )

    with conn.cursor() as cur:
        cur.execute(
            "SELECT score, status FROM duplicate_candidates "
            "WHERE page_a = %s AND page_b = %s",
            (page_a, page_b),
        )
        assert cur.fetchone() == (pytest.approx(0.95), "confirmed")


def test_upsert_candidates_remplace_les_preuves_qui_ne_ressortent_plus(
    conn, run_id, deux_pages
):
    page_a, page_b = deux_pages
    unit_a1, unit_b1 = _paire_unites(page_a, page_b, conn)
    upsert_candidates(
        [PageCandidate(page_a, page_b, 0.9, [UnitEvidence(unit_a1, unit_b1, 0.9)])],
        "text-embedding-3-small",
        run_id,
        conn,
    )

    unit_a2, unit_b2 = _paire_unites(page_a, page_b, conn)
    upsert_candidates(
        [PageCandidate(page_a, page_b, 0.8, [UnitEvidence(unit_a2, unit_b2, 0.8)])],
        "text-embedding-3-small",
        run_id,
        conn,
    )

    with conn.cursor() as cur:
        cur.execute(
            "SELECT candidate_id FROM duplicate_candidates "
            "WHERE page_a = %s AND page_b = %s",
            (page_a, page_b),
        )
        candidate_id = cur.fetchone()[0]
        cur.execute(
            "SELECT unit_a, unit_b FROM candidate_evidence WHERE candidate_id = %s",
            (candidate_id,),
        )
        assert cur.fetchall() == [(unit_a2, unit_b2)]
