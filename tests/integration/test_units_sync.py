"""Tests d'intégration pour app/domain/units_sync.py.

`delete_points_fn` est toujours une fausse fonction qui enregistre ses
arguments, jamais `delete_points` pour de vrai : même raison que
`units_upsert.py` ne mocke pas Qdrant, mais ici c'est le calcul des
`unit_id` à purger qu'on veut vérifier, pas l'appel réseau lui-même."""

import psycopg
import pytest

from app.config.settings import settings
from app.domain.pages_upsert import upsert_pages
from app.domain.units_sync import sync_page_units


def _compte_mots(texte: str) -> int:
    return len(texte.split())


class _PurgesEnregistrees:
    def __init__(self):
        self.appels = []

    def __call__(self, client, collection_name, unit_ids):
        self.appels.append(unit_ids)


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.rollback()
    connexion.close()


def _upsert_page(page_id, wikitext, conn):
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
                "wikitext": wikitext,
                "properties": {},
                "langlinks": [],
                "categories": [],
            }
        ],
        conn,
    )
    return {"page_id": page_id, "wikitext": wikitext}


def test_sync_page_units_insere_les_unites_d_une_page_nouvelle(conn):
    page = _upsert_page(920101, "== Section ==\nDu texte avec plusieurs mots.", conn)
    purges = _PurgesEnregistrees()

    diff = sync_page_units(
        page,
        cible=20,
        plancher=1,
        compte_tokens=_compte_mots,
        conn=conn,
        qdrant_client=None,
        collection_name="test",
        delete_points_fn=purges,
    )

    assert len(diff.new) == 1
    assert purges.appels == [[]]


def test_sync_page_units_purge_les_unites_disparues(conn):
    page = _upsert_page(920102, "== Section ==\nDu texte avec plusieurs mots.", conn)
    purges = _PurgesEnregistrees()
    sync_page_units(
        page, 20, 1, _compte_mots, conn, None, "test", delete_points_fn=purges
    )

    page_sans_contenu = {"page_id": 920102, "wikitext": ""}
    purges2 = _PurgesEnregistrees()

    diff = sync_page_units(
        page_sans_contenu,
        cible=20,
        plancher=1,
        compte_tokens=_compte_mots,
        conn=conn,
        qdrant_client=None,
        collection_name="test",
        delete_points_fn=purges2,
    )

    assert len(diff.deleted) == 1
    assert purges2.appels == [[diff.deleted[0].unit_id]]


def test_sync_page_units_ne_purge_rien_si_rien_n_a_disparu(conn):
    page = _upsert_page(920103, "== Section ==\nDu texte avec plusieurs mots.", conn)
    purges = _PurgesEnregistrees()

    sync_page_units(
        page, 20, 1, _compte_mots, conn, None, "test", delete_points_fn=purges
    )

    assert purges.appels == [[]]
