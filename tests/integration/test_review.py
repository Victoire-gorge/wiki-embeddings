import uuid

import psycopg
import pytest

from app.config.settings import settings
from app.domain.pages_upsert import upsert_pages
from app.domain.review import fetch_review_candidates
from app.domain.runs import start_run


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.rollback()
    connexion.close()


def _page(page_id, title):
    return {
        "page_id": page_id,
        "title": title,
        "url": f"https://x/{page_id}",
        "lang": "fr",
        "namespace": 0,
        "is_redirect": False,
        "revision_id": 1,
        "wikitext": "texte",
        "properties": {},
        "langlinks": [],
        "categories": [],
    }


def _inserer_unite(page_id, heading, text, conn, unit_id=None):
    unit_id = unit_id or uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO units (unit_id, page_id, unit_type, unit_index, "
            "heading, text, content_hash, token_count) "
            "VALUES (%s, %s, 'section', 0, %s, %s, %s, 1)",
            (unit_id, page_id, heading, text, str(unit_id)),
        )
    return unit_id


def _inserer_candidat(page_a, page_b, score, status, run_id, conn):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO duplicate_candidates "
            "(page_a, page_b, score, status, model_name, run_id) "
            "VALUES (%s, %s, %s, %s, 'text-embedding-3-small', %s) "
            "RETURNING candidate_id",
            (page_a, page_b, score, status, run_id),
        )
        return cur.fetchone()[0]


def _inserer_preuve(candidate_id, unit_a, unit_b, score, conn):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO candidate_evidence (candidate_id, unit_a, unit_b, score) "
            "VALUES (%s, %s, %s, %s)",
            (candidate_id, unit_a, unit_b, score),
        )


def test_fetch_review_candidates_assemble_pages_et_preuves(conn):
    upsert_pages([_page(960001, "Article A"), _page(960002, "Article B")], conn)
    run_id = start_run(conn)
    unit_a, unit_b = sorted(
        [
            _inserer_unite(960001, "Intro", "texte nettoye A", conn),
            _inserer_unite(960002, "Intro", "texte nettoye B", conn),
        ]
    )
    candidate_id = _inserer_candidat(960001, 960002, 0.9, "new", run_id, conn)
    _inserer_preuve(candidate_id, unit_a, unit_b, 0.9, conn)

    candidats = fetch_review_candidates(conn)

    candidat = next(c for c in candidats if c["candidate_id"] == candidate_id)
    assert candidat["score"] == pytest.approx(0.9)
    assert candidat["page_a"]["title"] == "Article A"
    assert candidat["page_b"]["title"] == "Article B"
    assert len(candidat["evidence"]) == 1
    preuve = candidat["evidence"][0]
    assert preuve["score"] == pytest.approx(0.9)
    assert preuve["text_a"] == "texte nettoye A"
    assert preuve["text_b"] == "texte nettoye B"


def test_fetch_review_candidates_aligne_le_texte_sur_page_a_et_page_b(conn):
    # Le plus petit UUID (unit_a en stockage) appartient à la page B, pas
    # à la page A — vérifie que l'alignement text_a/text_b se fait par
    # page_id, pas par l'ordre de stockage unit_a/unit_b (qui ne leur
    # correspond pas forcément, voir CHECK unit_a < unit_b).
    upsert_pages([_page(960010, "Article A"), _page(960011, "Article B")], conn)
    run_id = start_run(conn)

    petit_id = uuid.UUID(int=1)
    grand_id = uuid.UUID(int=2)
    _inserer_unite(960011, "Intro", "nettoye B", conn, unit_id=petit_id)
    _inserer_unite(960010, "Intro", "nettoye A", conn, unit_id=grand_id)

    candidate_id = _inserer_candidat(960010, 960011, 0.9, "new", run_id, conn)
    _inserer_preuve(candidate_id, petit_id, grand_id, 0.9, conn)

    candidats = fetch_review_candidates(conn)
    candidat = next(c for c in candidats if c["candidate_id"] == candidate_id)
    preuve = candidat["evidence"][0]

    assert preuve["text_a"] == "nettoye A"
    assert preuve["text_b"] == "nettoye B"


def _ids(candidats):
    return {c["candidate_id"] for c in candidats}


def test_fetch_review_candidates_filtre_par_statut(conn):
    upsert_pages([_page(960003, "A"), _page(960004, "B")], conn)
    run_id = start_run(conn)
    candidate_id = _inserer_candidat(960003, 960004, 0.9, "confirmed", run_id, conn)

    # Scopé sur candidate_id : ne suppose rien sur le reste de la table,
    # qui peut contenir d'autres candidats 'new' par ailleurs.
    assert candidate_id not in _ids(fetch_review_candidates(conn, status="new"))
    assert candidate_id in _ids(fetch_review_candidates(conn, status="confirmed"))
    assert candidate_id in _ids(fetch_review_candidates(conn, status=None))


def test_fetch_review_candidates_trie_par_score_decroissant(conn):
    upsert_pages(
        [_page(960005, "A"), _page(960006, "B"), _page(960007, "C")], conn
    )
    run_id = start_run(conn)
    id_bas = _inserer_candidat(960005, 960006, 0.6, "new", run_id, conn)
    id_haut = _inserer_candidat(960006, 960007, 0.95, "new", run_id, conn)

    candidats = fetch_review_candidates(conn, status="new")

    # Scopé sur nos deux candidats : d'autres candidats 'new' peuvent
    # être entremêlés dans la liste complète, seul leur ordre relatif
    # compte ici.
    nos_ids = [
        c["candidate_id"] for c in candidats if c["candidate_id"] in (id_bas, id_haut)
    ]
    assert nos_ids == [id_haut, id_bas]


def test_fetch_review_candidates_rend_une_liste_sans_le_candidat_d_un_autre_statut(
    conn,
):
    upsert_pages([_page(960008, "A"), _page(960009, "B")], conn)
    run_id = start_run(conn)
    candidate_id = _inserer_candidat(960008, 960009, 0.9, "new", run_id, conn)

    assert candidate_id not in _ids(fetch_review_candidates(conn, status="rejected"))
