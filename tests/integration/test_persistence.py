"""Tests d'intégration contre le vrai PostgreSQL local (pas de mock : on
contrôle entièrement cette base, contrairement à l'API du wiki).

Chaque test tourne dans une transaction jamais commitée — `rollback()` en
fin de test efface tout, la base locale n'accumule rien.
"""

import psycopg
import pytest

from app.config.settings import settings
from app.domain.pages_upsert import delete_pages_by_title, upsert_pages
from app.domain.run_errors import record_errors
from app.domain.runs import finish_run, start_run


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


def test_start_run_cree_une_ligne_en_statut_running(conn):
    run_id = start_run(conn)

    with conn.cursor() as cur:
        cur.execute("SELECT status FROM runs WHERE run_id = %s", (run_id,))
        assert cur.fetchone() == ("running",)


def test_finish_run_enregistre_les_agregats_unites(conn):
    run_id = start_run(conn)

    finish_run(
        conn, run_id, status="success", units_created=3, units_embedded=5
    )

    with conn.cursor() as cur:
        cur.execute(
            "SELECT units_created, units_embedded FROM runs WHERE run_id = %s",
            (run_id,),
        )
        assert cur.fetchone() == (3, 5)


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


def test_record_errors_ecrit_chaque_erreur_avec_son_run_id(conn):
    # run_errors.page_id référence pages(page_id) : il faut une page réelle
    # pour tester le cas où elle est connue.
    upsert_pages([_page_minimale(900004)], conn)
    run_id = start_run(conn)
    erreurs = [
        {"step": "fetch", "title": "X", "page_id": None, "message": "boom"},
        {
            "step": "assemble_page",
            "title": "Y",
            "page_id": 900004,
            "message": "disparue",
        },
    ]

    record_errors(erreurs, run_id, conn)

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


def test_record_errors_leve_si_le_run_id_n_existe_pas(conn):
    erreurs = [{"step": "fetch", "title": "X", "page_id": None, "message": "boom"}]

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        record_errors(erreurs, run_id=999999999, conn=conn)


def test_delete_pages_by_title_supprime_la_page_et_ses_unites(conn):
    # units.page_id référence pages sans ON DELETE CASCADE : sans la
    # suppression des unités d'abord, celle de la page échouerait.
    upsert_pages([_page_minimale(900005, title="À supprimer")], conn)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO units (unit_id, page_id, unit_type, unit_index, "
            "text, content_hash, token_count) "
            "VALUES (gen_random_uuid(), %s, 'section', 0, 'texte', 'h', 1)",
            (900005,),
        )

    delete_pages_by_title(["À supprimer"], conn)

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM pages WHERE page_id = %s", (900005,))
        assert cur.fetchone() == (0,)
        cur.execute("SELECT count(*) FROM units WHERE page_id = %s", (900005,))
        assert cur.fetchone() == (0,)


def test_delete_pages_by_title_ne_fait_rien_si_le_titre_est_inconnu(conn):
    delete_pages_by_title(["Titre jamais vu"], conn)  # ne doit pas lever


def test_delete_pages_by_title_ignore_une_liste_vide(conn):
    delete_pages_by_title([], conn)  # ne doit pas lever
