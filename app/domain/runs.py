"""Gestion du cycle de vie d'une ligne `runs`.

`start_run`/`finish_run` encadrent un run : une action chacune, pas de
logique d'agrégation (étape 8 — pic d'anomalies, par exemple — non
construite ici). `last_watermark` lit le point de départ du prochain run.
"""

from datetime import datetime

import psycopg


def start_run(conn: psycopg.Connection) -> int:
    """Crée une ligne `runs` en statut `running` et renvoie son `run_id`.

    Parameters
    ----------
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL.

    Returns
    -------
    int
        Le `run_id` généré (`GENERATED ALWAYS AS IDENTITY`).
    """
    with conn.cursor() as cur:
        cur.execute("INSERT INTO runs (status) VALUES ('running') RETURNING run_id")
        return cur.fetchone()[0]


def last_watermark(conn: psycopg.Connection) -> datetime | None:
    """Renvoie le watermark du dernier run réussi, ou `None` s'il n'y en a
    aucun (premier run).

    Parameters
    ----------
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL.

    Returns
    -------
    datetime | None
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT watermark FROM runs WHERE status = 'success' "
            "ORDER BY run_id DESC LIMIT 1"
        )
        row = cur.fetchone()
        return row[0] if row else None


def finish_run(
    conn: psycopg.Connection,
    run_id: int,
    status: str,
    *,
    watermark: datetime | None = None,
    pages_scanned: int = 0,
    units_created: int = 0,
    units_embedded: int = 0,
) -> None:
    """Clôt une ligne `runs`.

    Parameters
    ----------
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    run_id : int
        Identité d'une ligne créée par `start_run`.
    status : str
        `'success'` ou `'failed'`.
    watermark : datetime, optional
        Nouveau curseur, seulement si `status == 'success'` — le laisser à
        `None` sur un échec pour ne pas faire avancer le curseur (CLAUDE.md,
        « le curseur n'avance qu'en cas de run complet réussi »).
    pages_scanned : int, optional
        Nombre de titres identifiés par l'étape 1 pour ce run.
    units_created, units_embedded : int, optional
        Agrégats des étapes 4 et 5 pour ce run (`units_embedded` compte
        aussi les unités en attente d'un run précédent, traitées ici par
        le mécanisme de reprise — pas seulement celles créées par ce run).
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE runs
            SET status = %s, finished_at = now(), watermark = %s,
                pages_scanned = %s, units_created = %s, units_embedded = %s
            WHERE run_id = %s
            """,
            (status, watermark, pages_scanned, units_created, units_embedded, run_id),
        )
