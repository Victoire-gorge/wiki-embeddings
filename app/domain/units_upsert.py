"""Persistance des unités (étape 4 du pipeline) : lire les unités d'une
page déjà en base, et écrire le résultat d'un `DiffResult`
(`app.domain.diff`).

`modified` n'est jamais traité à part à l'écriture : une unité modifiée
est une suppression plus une création (voir la docstring de
`DiffResult`), exactement comme un couple non rapproché de `deleted` et
`new`.
"""

import uuid

import psycopg

from app.domain.diff import DiffResult
from app.domain.units import Unit


def units_for_page(page_id: int, conn: psycopg.Connection) -> list[Unit]:
    """Lit les unités déjà en base pour une page — le côté « mémoire » que
    `diff_units` compare au nouveau découpage.

    Parameters
    ----------
    page_id : int
    conn : psycopg.Connection

    Returns
    -------
    list[Unit]
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT unit_id, page_id, unit_index, heading, text, "
            "content_hash, token_count FROM units WHERE page_id = %s",
            (page_id,),
        )
        return [
            Unit(
                unit_id=row[0],
                page_id=row[1],
                unit_index=row[2],
                heading=row[3],
                text=row[4],
                content_hash=row[5],
                token_count=row[6],
            )
            for row in cur.fetchall()
        ]


def embedded_units_for_page(page_id: int, conn: psycopg.Connection) -> list[Unit]:
    """Lit les unités déjà vectorisées (`embedded_at IS NOT NULL`) d'une
    page — celles qu'on peut chercher dans Qdrant à l'étape 6.

    Contrairement à `units_pending_embedding`, scopée à une page : l'étape
    6/7 ne revérifie que les pages traitées par le run, pas tout le
    corpus (une page statique et inchangée n'a pas besoin d'être
    rerecherchée — une nouvelle page retrouve quand même les doublons
    statiques existants, puisqu'elle interroge tout l'index).

    Parameters
    ----------
    page_id : int
    conn : psycopg.Connection

    Returns
    -------
    list[Unit]
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT unit_id, page_id, unit_index, heading, text, "
            "content_hash, token_count FROM units "
            "WHERE page_id = %s AND embedded_at IS NOT NULL",
            (page_id,),
        )
        return [
            Unit(
                unit_id=row[0],
                page_id=row[1],
                unit_index=row[2],
                heading=row[3],
                text=row[4],
                content_hash=row[5],
                token_count=row[6],
            )
            for row in cur.fetchall()
        ]


def units_pending_embedding(conn: psycopg.Connection) -> list[Unit]:
    """Lit les unités sans vecteur (`embedded_at IS NULL`), toutes pages
    confondues — pas seulement celles d'un run donné.

    C'est le mécanisme de reprise de l'étape 5 (CLAUDE.md : « le NULL sert
    de mécanisme de reprise : après incident, retraiter tout ce qui a
    embedded_at IS NULL ») : une interruption pendant la vectorisation
    laisse des lignes `NULL` qu'un run suivant retraite automatiquement,
    même si les pages concernées ne sont plus dans son lot du jour.

    Parameters
    ----------
    conn : psycopg.Connection

    Returns
    -------
    list[Unit]
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT unit_id, page_id, unit_index, heading, text, "
            "content_hash, token_count FROM units WHERE embedded_at IS NULL"
        )
        return [
            Unit(
                unit_id=row[0],
                page_id=row[1],
                unit_index=row[2],
                heading=row[3],
                text=row[4],
                content_hash=row[5],
                token_count=row[6],
            )
            for row in cur.fetchall()
        ]


def apply_diff(page_id: int, diff: DiffResult, conn: psycopg.Connection) -> None:
    """Écrit en base le résultat d'un diff pour une page : insère les
    nouvelles unités, supprime les disparues, met à jour l'index des
    déplacées.

    Parameters
    ----------
    page_id : int
    diff : DiffResult
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    """
    a_supprimer: list[uuid.UUID] = [unit.unit_id for unit in diff.deleted]
    a_supprimer.extend(ancienne.unit_id for ancienne, _ in diff.modified)

    a_inserer: list[Unit] = list(diff.new)
    a_inserer.extend(nouvelle for _, nouvelle in diff.modified)

    with conn.cursor() as cur:
        if a_supprimer:
            cur.execute("DELETE FROM units WHERE unit_id = ANY(%s)", (a_supprimer,))

        for unite in a_inserer:
            cur.execute(
                """
                INSERT INTO units (
                    unit_id, page_id, unit_type, unit_index, heading,
                    text, content_hash, token_count
                )
                VALUES (%s, %s, 'section', %s, %s, %s, %s, %s)
                """,
                (
                    unite.unit_id,
                    page_id,
                    unite.unit_index,
                    unite.heading,
                    unite.text,
                    unite.content_hash,
                    unite.token_count,
                ),
            )

        for unite in diff.moved:
            cur.execute(
                "UPDATE units SET unit_index = %s WHERE unit_id = %s",
                (unite.unit_index, unite.unit_id),
            )


def mark_embedded(
    unit_ids: list[uuid.UUID], model_name: str, conn: psycopg.Connection
) -> None:
    """Marque des unités comme vectorisées, une fois leurs points écrits
    dans Qdrant.

    Appelée après l'écriture Qdrant, jamais avant (CLAUDE.md, « ordre
    d'écriture à l'étape 5 ») : `embedded_at IS NULL` sert de mécanisme de
    reprise, un `NULL` doit toujours signifier qu'aucun vecteur n'existe
    encore, même après une interruption.

    Parameters
    ----------
    unit_ids : list[uuid.UUID]
    model_name : str
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    """
    if not unit_ids:
        return
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE units SET embedded_at = now(), model_name = %s "
            "WHERE unit_id = ANY(%s)",
            (model_name, unit_ids),
        )
