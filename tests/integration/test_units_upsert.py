"""Tests d'intégration pour la persistance des unités (app/domain/units_upsert.py).

Même fixture `conn` (rollback en fin de test) que tests/integration/test_persistence.py.
"""

import uuid

import psycopg
import pytest

from app.config.settings import settings
from app.domain.diff import DiffResult
from app.domain.pages_upsert import upsert_pages
from app.domain.units import Unit
from app.domain.units_upsert import (
    apply_diff,
    embedded_units_for_page,
    mark_embedded,
    units_for_page,
    units_pending_embedding,
)


@pytest.fixture
def conn():
    connexion = psycopg.connect(settings.database_url)
    yield connexion
    connexion.rollback()
    connexion.close()


@pytest.fixture
def page_id(conn):
    # units.page_id référence pages : il faut une page réelle.
    upsert_pages(
        [
            {
                "page_id": 920001,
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
        ],
        conn,
    )
    return 920001


def _inserer(page_id, conn):
    unite = Unit(
        unit_index=0,
        heading="Titre",
        text="texte",
        content_hash="h1",
        token_count=5,
        page_id=page_id,
        unit_id=uuid.uuid4(),
    )
    diff = DiffResult(unchanged=[], new=[unite], deleted=[], moved=[], modified=[])
    apply_diff(page_id, diff, conn)
    return unite


def test_units_for_page_vide_si_aucune_unite(conn, page_id):
    assert units_for_page(page_id, conn) == []


def test_units_for_page_lit_les_unites_existantes(conn, page_id):
    unite = _inserer(page_id, conn)

    lues = units_for_page(page_id, conn)

    assert lues == [unite]


def test_apply_diff_insere_les_nouvelles_unites(conn, page_id):
    unite = Unit(
        unit_index=0,
        heading=None,
        text="texte",
        content_hash="h1",
        token_count=5,
        page_id=page_id,
        unit_id=uuid.uuid4(),
    )
    diff = DiffResult(unchanged=[], new=[unite], deleted=[], moved=[], modified=[])

    apply_diff(page_id, diff, conn)

    assert units_for_page(page_id, conn) == [unite]


def test_apply_diff_supprime_les_unites_disparues(conn, page_id):
    unite = _inserer(page_id, conn)
    diff = DiffResult(unchanged=[], new=[], deleted=[unite], moved=[], modified=[])

    apply_diff(page_id, diff, conn)

    assert units_for_page(page_id, conn) == []


def test_apply_diff_met_a_jour_l_index_des_unites_deplacees(conn, page_id):
    unite = _inserer(page_id, conn)
    deplacee = Unit(
        unit_index=3,
        heading=unite.heading,
        text=unite.text,
        content_hash=unite.content_hash,
        token_count=unite.token_count,
        page_id=page_id,
        unit_id=unite.unit_id,
    )
    diff = DiffResult(unchanged=[], new=[], deleted=[], moved=[deplacee], modified=[])

    apply_diff(page_id, diff, conn)

    lues = units_for_page(page_id, conn)
    assert len(lues) == 1
    assert lues[0].unit_index == 3
    assert lues[0].unit_id == unite.unit_id


def test_apply_diff_traite_modified_comme_suppression_plus_creation(conn, page_id):
    ancienne = _inserer(page_id, conn)
    nouvelle = Unit(
        unit_index=0,
        heading="Titre",
        text="texte modifié",
        content_hash="h2",
        token_count=6,
        page_id=page_id,
        unit_id=uuid.uuid4(),
    )
    diff = DiffResult(
        unchanged=[], new=[], deleted=[], moved=[], modified=[(ancienne, nouvelle)]
    )

    apply_diff(page_id, diff, conn)

    assert units_for_page(page_id, conn) == [nouvelle]


def test_mark_embedded_renseigne_embedded_at_et_model_name(conn, page_id):
    unite = _inserer(page_id, conn)

    mark_embedded([unite.unit_id], "text-embedding-3-small", conn)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT embedded_at, model_name FROM units WHERE unit_id = %s",
            (unite.unit_id,),
        )
        embedded_at, model_name = cur.fetchone()
    assert embedded_at is not None
    assert model_name == "text-embedding-3-small"


def test_mark_embedded_ignore_une_liste_vide(conn, page_id):
    _inserer(page_id, conn)

    mark_embedded([], "text-embedding-3-small", conn)  # ne doit pas lever


def test_units_pending_embedding_exclut_les_unites_deja_vectorisees(conn, page_id):
    # Pas de filtre par page_id dans units_pending_embedding (global, par
    # construction) : on vérifie par appartenance, pas par égalité de
    # liste, pour ne pas dépendre du reste de la base.
    pas_encore_vectorisee = _inserer(page_id, conn)
    deja_vectorisee = Unit(
        unit_index=1,
        heading=None,
        text="autre texte",
        content_hash="h2",
        token_count=3,
        page_id=page_id,
        unit_id=uuid.uuid4(),
    )
    diff = DiffResult(
        unchanged=[], new=[deja_vectorisee], deleted=[], moved=[], modified=[]
    )
    apply_diff(page_id, diff, conn)
    mark_embedded([deja_vectorisee.unit_id], "text-embedding-3-small", conn)

    ids_en_attente = {unite.unit_id for unite in units_pending_embedding(conn)}

    assert pas_encore_vectorisee.unit_id in ids_en_attente
    assert deja_vectorisee.unit_id not in ids_en_attente


def test_embedded_units_for_page_ne_rend_que_les_unites_vectorisees(conn, page_id):
    pas_encore_vectorisee = _inserer(page_id, conn)
    deja_vectorisee = Unit(
        unit_index=1,
        heading=None,
        text="autre texte",
        content_hash="h2",
        token_count=3,
        page_id=page_id,
        unit_id=uuid.uuid4(),
    )
    diff = DiffResult(
        unchanged=[], new=[deja_vectorisee], deleted=[], moved=[], modified=[]
    )
    apply_diff(page_id, diff, conn)
    mark_embedded([deja_vectorisee.unit_id], "text-embedding-3-small", conn)

    lues = embedded_units_for_page(page_id, conn)

    assert [unite.unit_id for unite in lues] == [deja_vectorisee.unit_id]
    assert pas_encore_vectorisee.unit_id not in [unite.unit_id for unite in lues]
