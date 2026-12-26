"""Point d'entrée du service : sert les routes HTTP que n8n appelle
(CLAUDE.md, « Le run incrémental doit être déclenchable de l'extérieur ») —
déclencher un run incrémental, consulter l'état du dernier run — ainsi que
la page de revue humaine des candidats de doublon.
"""

import logging
from pathlib import Path

import psycopg
import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.templating import Jinja2Templates
from qdrant_client import QdrantClient

from app.config.settings import settings
from app.domain.openai_embedding import OpenAIEmbeddingBackend
from app.domain.pipeline import run_incremental
from app.domain.review import fetch_review_candidates

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def _run_incremental_background() -> None:
    """Exécute un run incrémental complet, après l'envoi de la réponse
    HTTP. Ne doit jamais lever : `run_incremental` marque déjà le run en
    échec en base avant de relever son exception (voir
    `app.domain.pipeline`) ; ici, une tâche de fond en échec ne doit pas
    faire planter le serveur, donc on se contente de logger.
    """
    conn = psycopg.connect(settings.database_url)
    try:
        resultat = run_incremental(
            conn,
            settings.wiki_api_url,
            settings.wiki_lang,
            OpenAIEmbeddingBackend(),
            QdrantClient(url=settings.qdrant_url),
        )
        logger.info("run %s terminé avec succès : %s", resultat["run_id"], resultat)
    except Exception:
        logger.exception("run_incremental a échoué")
    finally:
        conn.close()


@app.post("/runs", status_code=202)
def trigger_run(background_tasks: BackgroundTasks) -> dict:
    """Démarre un run incrémental en tâche de fond et répond tout de
    suite, sans attendre la fin du traitement (CLAUDE.md : sinon la
    requête expire).
    """
    background_tasks.add_task(_run_incremental_background)
    return {"status": "started"}


@app.get("/runs/latest")
def get_latest_run() -> dict:
    """Renvoie l'état du dernier run (CLAUDE.md : l'avancement se
    consulte séparément, via un point d'état alimenté par `runs`).
    """
    conn = psycopg.connect(settings.database_url)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT run_id, status, started_at, finished_at, watermark, "
                "pages_scanned FROM runs ORDER BY run_id DESC LIMIT 1"
            )
            row = cur.fetchone()
    finally:
        conn.close()

    if row is None:
        raise HTTPException(status_code=404, detail="aucun run enregistré")

    run_id, status, started_at, finished_at, watermark, pages_scanned = row
    return {
        "run_id": run_id,
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "watermark": watermark,
        "pages_scanned": pages_scanned,
    }


@app.get("/review")
def review(request: Request, statut: str | None = "new"):
    """Page de revue humaine des candidats de doublon : score, liens des
    deux pages, et les passages qui se ressemblent (lecture seule — la
    décision se prend pour l'instant directement en base, voir
    `app.domain.review`).

    `statut` par défaut à `"new"` (candidats jamais vus) ; `?statut=` vide
    ou toute autre valeur de `duplicate_candidates.status` les affiche
    tous ou filtre différemment.
    """
    conn = psycopg.connect(settings.database_url)
    try:
        candidats = fetch_review_candidates(conn, status=statut or None)
    finally:
        conn.close()

    return templates.TemplateResponse(
        request, "review.html", {"candidats": candidats, "statut": statut}
    )


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=settings.app_port)


if __name__ == "__main__":
    main()
