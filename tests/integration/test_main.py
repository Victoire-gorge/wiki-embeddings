"""Tests d'intégration pour les routes HTTP (app/main.py).

`POST /runs` ne doit jamais vraiment appeler `run_incremental` dans un
test : ça toucherait le vrai wiki. On vérifie seulement que la route
déclenche la tâche de fond attendue (monkeypatch), pas son contenu — déjà
testé dans tests/integration/test_pipeline.py.

`GET /runs/latest` ouvre sa propre connexion (voir `app/main.py`) : une
ligne insérée sans commit sur la connexion du test lui resterait
invisible. Comme `tests/integration/test_pipeline.py`, ce test committe
donc réellement et nettoie explicitement après coup, plutôt que de
compter sur un rollback.
"""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.config.settings import settings


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.close()


def test_post_runs_declenche_la_tache_de_fond_et_repond_202(monkeypatch):
    appels = []
    monkeypatch.setattr(
        app_main, "_run_incremental_background", lambda: appels.append(True)
    )

    client = TestClient(app_main.app)
    response = client.post("/runs")

    assert response.status_code == 202
    assert response.json() == {"status": "started"}
    assert appels == [True]


def test_get_runs_latest_renvoie_le_run_le_plus_recent(conn):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO runs (status, pages_scanned) VALUES ('running', 3) "
            "RETURNING run_id"
        )
        run_id = cur.fetchone()[0]
    conn.commit()

    try:
        client = TestClient(app_main.app)
        response = client.get("/runs/latest")

        assert response.status_code == 200
        body = response.json()
        assert body["run_id"] == run_id
        assert body["status"] == "running"
        assert body["pages_scanned"] == 3
        assert body["finished_at"] is None
    finally:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM runs WHERE run_id = %s", (run_id,))
        conn.commit()


def test_get_review_sans_candidat_affiche_un_message_vide():
    client = TestClient(app_main.app)

    response = client.get("/review?statut=merged")

    assert response.status_code == 200
    assert "Aucun candidat à revoir" in response.text


def test_get_review_affiche_un_candidat_reel(conn):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO pages (page_id, title, url, lang, namespace, "
            "revision_id, wikitext) VALUES "
            "(970001, 'Article A', 'https://x/a', 'fr', 0, 1, 't'), "
            "(970002, 'Article B', 'https://x/b', 'fr', 0, 1, 't')"
        )
        cur.execute(
            "INSERT INTO runs (status) VALUES ('success') RETURNING run_id"
        )
        run_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO duplicate_candidates "
            "(page_a, page_b, score, status, model_name, run_id) "
            "VALUES (970001, 970002, 0.87, 'new', 'text-embedding-3-small', %s) "
            "RETURNING candidate_id",
            (run_id,),
        )
        candidate_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO units (unit_id, page_id, unit_type, unit_index, "
            "heading, text, content_hash, token_count) VALUES "
            "(gen_random_uuid(), 970001, 'section', 0, 'Intro', 'texte A', 'ha', 1) "
            "RETURNING unit_id"
        )
        unit_a = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO units (unit_id, page_id, unit_type, unit_index, "
            "heading, text, content_hash, token_count) VALUES "
            "(gen_random_uuid(), 970002, 'section', 0, 'Intro', 'texte B', 'hb', 1) "
            "RETURNING unit_id"
        )
        unit_b = cur.fetchone()[0]
        unit_a, unit_b = sorted([unit_a, unit_b])
        cur.execute(
            "INSERT INTO candidate_evidence (candidate_id, unit_a, unit_b, score) "
            "VALUES (%s, %s, %s, 0.87)",
            (candidate_id, unit_a, unit_b),
        )
    conn.commit()

    try:
        client = TestClient(app_main.app)
        response = client.get("/review")

        assert response.status_code == 200
        assert "Article A" in response.text
        assert "Article B" in response.text
        assert "0.87" in response.text
        assert "texte A" in response.text
        assert "texte B" in response.text
    finally:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM candidate_evidence WHERE candidate_id = %s",
                (candidate_id,),
            )
            cur.execute(
                "DELETE FROM duplicate_candidates WHERE candidate_id = %s",
                (candidate_id,),
            )
            cur.execute("DELETE FROM units WHERE page_id IN (970001, 970002)")
            cur.execute("DELETE FROM pages WHERE page_id IN (970001, 970002)")
            cur.execute("DELETE FROM runs WHERE run_id = %s", (run_id,))
        conn.commit()
