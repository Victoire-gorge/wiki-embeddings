"""Persistance des candidats de doublon (étape 7 du pipeline) : écrit le
résultat d'`aggregate_candidates` dans `duplicate_candidates` et
`candidate_evidence`.

Upsert sur `(page_a, page_b)` pour `duplicate_candidates`, mais `status`
n'est **jamais** écrit ici (CLAUDE.md : « ne pas vider duplicate_candidates
— les décisions humaines survivent aux réexécutions »). Un candidat déjà
revu (confirmé/rejeté) continue de voir son score se rafraîchir si le
signal réapparaît, sans jamais perdre la décision humaine.

`candidate_evidence` est entièrement remplacée pour chaque candidat
(suppression puis insertion), pas fusionnée : une preuve qui ne ressort
plus de ce run (score retombé, unité modifiée) ne doit pas rester en base
indéfiniment — contrairement à `duplicate_candidates`, cette table ne
porte aucune décision humaine à préserver.
"""

import psycopg

from app.domain.aggregation import PageCandidate


def upsert_candidates(
    candidates: list[PageCandidate],
    model_name: str,
    run_id: int,
    conn: psycopg.Connection,
) -> None:
    """Écrit des candidats de doublon et leurs preuves.

    Parameters
    ----------
    candidates : list[PageCandidate]
        Rendus par `app.domain.aggregation.aggregate_candidates`.
    model_name : str
        Modèle d'embeddings ayant produit les scores.
    run_id : int
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    """
    with conn.cursor() as cur:
        for candidat in candidates:
            cur.execute(
                """
                INSERT INTO duplicate_candidates (
                    page_a, page_b, score, model_name, run_id
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (page_a, page_b) DO UPDATE SET
                    score = EXCLUDED.score,
                    model_name = EXCLUDED.model_name,
                    run_id = EXCLUDED.run_id,
                    updated_at = now()
                RETURNING candidate_id
                """,
                (candidat.page_a, candidat.page_b, candidat.score, model_name, run_id),
            )
            candidate_id = cur.fetchone()[0]

            cur.execute(
                "DELETE FROM candidate_evidence WHERE candidate_id = %s",
                (candidate_id,),
            )
            for preuve in candidat.evidence:
                cur.execute(
                    "INSERT INTO candidate_evidence "
                    "(candidate_id, unit_a, unit_b, score) VALUES (%s, %s, %s, %s)",
                    (candidate_id, preuve.unit_a, preuve.unit_b, preuve.score),
                )
