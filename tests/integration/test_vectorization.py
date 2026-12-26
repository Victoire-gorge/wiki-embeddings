"""Tests d'intégration pour app/domain/vectorization.py.

`upsert_units_fn` est toujours une fausse fonction qui enregistre les
points reçus, jamais `upsert_units` pour de vrai (même raison que
`test_units_sync.py` ne mocke pas Qdrant, mais ici c'est la construction
des points qu'on veut vérifier).
"""

import uuid

import psycopg
import pytest

from app.config.settings import settings
from app.domain.diff import DiffResult
from app.domain.embedding import FakeEmbeddingBackend
from app.domain.embedding_budget import SpendingCapExceeded
from app.domain.pages_upsert import upsert_pages
from app.domain.units import Unit
from app.domain.units_upsert import apply_diff
from app.domain.vectorization import embed_pending_units


class _PointsEnregistres:
    def __init__(self):
        self.appels = []

    def __call__(self, client, collection_name, points):
        self.appels.append(points)


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.rollback()
    connexion.close()


def _page(page_id, conn, properties=None):
    upsert_pages(
        [
            {
                "page_id": page_id,
                "title": "Page de test",
                "url": "https://x",
                "lang": "fr",
                "namespace": 0,
                "is_redirect": False,
                "revision_id": 1,
                "wikitext": "texte",
                "properties": properties or {},
                "langlinks": [],
                "categories": [],
            }
        ],
        conn,
    )


def _unite(page_id, suffixe="a"):
    return Unit(
        unit_index=0,
        heading="Titre",
        text=f"un texte à vectoriser {suffixe}",
        content_hash=f"h{suffixe}",
        token_count=5,
        page_id=page_id,
        unit_id=uuid.uuid4(),
    )


def _inserer_unite_en_attente(page_id, conn, suffixe="a"):
    unite = _unite(page_id, suffixe)
    diff = DiffResult(unchanged=[], new=[unite], deleted=[], moved=[], modified=[])
    apply_diff(page_id, diff, conn)
    return unite


def test_embed_pending_units_vectorise_et_marque_embedded_at(conn):
    _page(920201, conn, properties={"page_type": "Pratique"})
    unite = _inserer_unite_en_attente(920201, conn)
    points = _PointsEnregistres()

    resultat = embed_pending_units(
        conn,
        FakeEmbeddingBackend(),
        qdrant_client=None,
        collection_name="test",
        upsert_units_fn=points,
        units_pending_embedding_fn=lambda conn: [unite],
    )

    assert resultat["unit_count"] == 1
    assert resultat["dry_run"] is False
    assert len(points.appels) == 1
    point = points.appels[0][0]
    assert point.id == unite.unit_id
    assert point.payload["page_type"] == "Pratique"

    with conn.cursor() as cur:
        cur.execute(
            "SELECT embedded_at, model_name FROM units WHERE unit_id = %s",
            (unite.unit_id,),
        )
        embedded_at, model_name = cur.fetchone()
    assert embedded_at is not None
    assert model_name == "fake"


def test_embed_pending_units_omet_page_type_si_absent(conn):
    _page(920202, conn)
    unite = _inserer_unite_en_attente(920202, conn)
    points = _PointsEnregistres()

    embed_pending_units(
        conn,
        FakeEmbeddingBackend(),
        qdrant_client=None,
        collection_name="test",
        upsert_units_fn=points,
        units_pending_embedding_fn=lambda conn: [unite],
    )

    assert "page_type" not in points.appels[0][0].payload


def test_embed_pending_units_mode_a_blanc_n_ecrit_rien(conn):
    _page(920203, conn)
    unite = _inserer_unite_en_attente(920203, conn)
    points = _PointsEnregistres()

    resultat = embed_pending_units(
        conn,
        FakeEmbeddingBackend(),
        qdrant_client=None,
        collection_name="test",
        dry_run=True,
        upsert_units_fn=points,
        units_pending_embedding_fn=lambda conn: [unite],
    )

    assert resultat == {"unit_count": 1, "token_count": 5, "dry_run": True}
    assert points.appels == []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT embedded_at FROM units WHERE unit_id = %s", (unite.unit_id,)
        )
        assert cur.fetchone()[0] is None


def test_embed_pending_units_ne_fait_rien_si_aucune_unite_en_attente(conn):
    points = _PointsEnregistres()

    resultat = embed_pending_units(
        conn,
        FakeEmbeddingBackend(),
        qdrant_client=None,
        collection_name="test",
        upsert_units_fn=points,
        units_pending_embedding_fn=lambda conn: [],
    )

    assert resultat == {"unit_count": 0, "token_count": 0, "dry_run": False}
    assert points.appels == []


def test_embed_pending_units_leve_si_le_plafond_est_depasse(conn):
    _page(920204, conn)
    unite = _inserer_unite_en_attente(920204, conn)
    points = _PointsEnregistres()

    with pytest.raises(SpendingCapExceeded):
        embed_pending_units(
            conn,
            FakeEmbeddingBackend(),
            qdrant_client=None,
            collection_name="test",
            max_units=0,
            upsert_units_fn=points,
            units_pending_embedding_fn=lambda conn: [unite],
        )
    assert points.appels == []
