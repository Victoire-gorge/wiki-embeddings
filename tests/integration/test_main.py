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
