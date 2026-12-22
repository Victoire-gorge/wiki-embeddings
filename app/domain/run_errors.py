"""Écriture des erreurs d'un run (table `run_errors`).

Chaque entrée vient des dicts `step`/`title`/`page_id`/`message` renvoyés
par `app.domain.extraction.extraire_pages`. `page_id` est souvent `None` —
voir `docs/todo.md`, « `PageIntrouvable` ne détecte pas les suppressions,
il les compte » : ce n'est pas une anomalie, juste l'absence de l'info côté
API pour une page manquante.
"""

import psycopg


def enregistrer_erreurs(
    erreurs: list[dict], run_id: int, conn: psycopg.Connection
) -> None:
    """Insère chaque erreur rencontrée pendant l'extraction d'un run.

    Parameters
    ----------
    erreurs : list[dict]
        Dicts `step`/`title`/`page_id`/`message` renvoyés par `extraire_pages`.
    run_id : int
        Identité d'une ligne `runs` déjà créée (ex. via `demarrer_run`).
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    """
    with conn.cursor() as cur:
        for erreur in erreurs:
            cur.execute(
                """
                INSERT INTO run_errors (run_id, page_id, step, message)
                VALUES (%s, %s, %s, %s)
                """,
                (run_id, erreur["page_id"], erreur["step"], erreur["message"]),
            )
