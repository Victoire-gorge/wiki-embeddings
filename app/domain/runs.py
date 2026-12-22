"""Création d'une ligne `runs` (début d'un run du pipeline).

Volontairement minimal : une seule action (créer la ligne et renvoyer son
identité), pas de gestion de fin de run (étape 8 — `status`, `finished_at`,
agrégats — non construite ici).
"""

import psycopg


def demarrer_run(conn: psycopg.Connection) -> int:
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
