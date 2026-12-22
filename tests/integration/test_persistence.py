"""Tests d'intégration contre le vrai PostgreSQL local (pas de mock : on
contrôle entièrement cette base, contrairement à l'API du wiki).

Chaque test tourne dans une transaction jamais commitée — `rollback()` en
fin de test efface tout, la base locale n'accumule rien.
"""

import psycopg
import pytest

from app.config.settings import settings
from app.domain.pages_upsert import upsert_pages
from app.domain.run_errors import enregistrer_erreurs
from app.domain.runs import demarrer_run


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.rollback()
    connexion.close()


def _page_minimale(page_id, **overrides):
    page = {
        "page_id": page_id,
        "title": "Page de test",
        "url": "https://x",
        "lang": "fr",
        "namespace": 0,
        "is_redirect": False,
        "revision_id": 1,
        "wikitext": "texte",
        "properties": {"page_type": "Fiche technique"},
        "langlinks": [],
        "categories": [],
    }
    page.update(overrides)
    return page


def test_demarrer_run_cree_une_ligne_en_statut_running(conn):
    run_id = demarrer_run(conn)

    with conn.cursor() as cur:
        cur.execute("SELECT status FROM runs WHERE run_id = %s", (run_id,))
        assert cur.fetchone() == ("running",)


def test_upsert_pages_insere_une_nouvelle_page(conn):
    upsert_pages([_page_minimale(900001)], conn)

    with conn.cursor() as cur:
        cur.execute("SELECT title, page_type FROM pages WHERE page_id = %s", (900001,))
        assert cur.fetchone() == ("Page de test", "Fiche technique")


def test_upsert_pages_met_a_jour_une_page_existante_sans_la_dupliquer(conn):
    upsert_pages([_page_minimale(900002, title="Avant")], conn)
    upsert_pages([_page_minimale(900002, title="Après")], conn)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*), max(title) FROM pages WHERE page_id = %s", (900002,)
        )
        assert cur.fetchone() == (1, "Après")


def test_upsert_pages_rafraichit_last_seen_at_sur_un_conflit(conn):
    upsert_pages([_page_minimale(900003)], conn)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE pages SET last_seen_at = now() - interval '1 day' "
            "WHERE page_id = %s",
            (900003,),
        )

    upsert_pages([_page_minimale(900003)], conn)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT now() - last_seen_at < interval '1 minute' FROM pages "
            "WHERE page_id = %s",
            (900003,),
        )
        assert cur.fetchone() == (True,)


def test_enregistrer_erreurs_ecrit_chaque_erreur_avec_son_run_id(conn):
    # run_errors.page_id référence pages(page_id) : il faut une page réelle
    # pour tester le cas où elle est connue.
    upsert_pages([_page_minimale(900004)], conn)
    run_id = demarrer_run(conn)
    erreurs = [
        {"step": "fetch", "title": "X", "page_id": None, "message": "boom"},
        {
            "step": "assemble_page",
            "title": "Y",
            "page_id": 900004,
            "message": "disparue",
        },
    ]

    enregistrer_erreurs(erreurs, run_id, conn)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT page_id, step, message FROM run_errors "
            "WHERE run_id = %s ORDER BY error_id",
            (run_id,),
        )
        assert cur.fetchall() == [
            (None, "fetch", "boom"),
            (900004, "assemble_page", "disparue"),
        ]


def test_enregistrer_erreurs_leve_si_le_run_id_n_existe_pas(conn):
    erreurs = [{"step": "fetch", "title": "X", "page_id": None, "message": "boom"}]

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        enregistrer_erreurs(erreurs, run_id=999999999, conn=conn)
