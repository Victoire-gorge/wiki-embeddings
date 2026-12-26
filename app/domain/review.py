"""Lecture des candidats de doublon pour la page de revue humaine —
assemble tout ce qu'une personne a besoin pour décider sans ouvrir la
base : les deux pages, leur score, et les passages qui se ressemblent
(CLAUDE.md : « un score seul est inexploitable pour la personne qui doit
décider »).

Lecture seule : aucune fonction d'écriture ici, la décision humaine
(confirmer/rejeter/fusionner) se prend pour l'instant directement en base.
"""

import psycopg


def fetch_review_candidates(
    conn: psycopg.Connection, status: str | None = "new"
) -> list[dict]:
    """Lit les candidats de doublon, triés par score décroissant.

    Parameters
    ----------
    conn : psycopg.Connection
    status : str, optional
        Filtre sur `duplicate_candidates.status`. `None` pour tous les
        statuts confondus. `"new"` par défaut : la migration qui crée la
        table documente déjà qu'une interface de revue filtre d'abord
        sur les candidats jamais vus.

    Returns
    -------
    list[dict]
        Un dict par candidat : `candidate_id`, `score`, `status`,
        `model_name`, `first_seen_at`, `page_a`/`page_b` (chacun
        `{page_id, title, url}`), `evidence` (liste de `{score,
        heading_a, text_a, heading_b, text_b}`, triée par score
        décroissant — `text_a`/`text_b` sont le texte déjà nettoyé
        (`units.text`), alignés sur `page_a`/`page_b`, pas sur l'ordre de
        stockage `unit_a`/`unit_b` qui ne leur correspond pas forcément).
    """
    with conn.cursor() as cur:
        if status is None:
            cur.execute(
                """
                SELECT dc.candidate_id, dc.score, dc.status, dc.model_name,
                       dc.first_seen_at,
                       pa.page_id, pa.title, pa.url,
                       pb.page_id, pb.title, pb.url
                FROM duplicate_candidates dc
                JOIN pages pa ON pa.page_id = dc.page_a
                JOIN pages pb ON pb.page_id = dc.page_b
                ORDER BY dc.score DESC
                """
            )
        else:
            cur.execute(
                """
                SELECT dc.candidate_id, dc.score, dc.status, dc.model_name,
                       dc.first_seen_at,
                       pa.page_id, pa.title, pa.url,
                       pb.page_id, pb.title, pb.url
                FROM duplicate_candidates dc
                JOIN pages pa ON pa.page_id = dc.page_a
                JOIN pages pb ON pb.page_id = dc.page_b
                WHERE dc.status = %s
                ORDER BY dc.score DESC
                """,
                (status,),
            )

        candidats = [
            {
                "candidate_id": row[0],
                "score": row[1],
                "status": row[2],
                "model_name": row[3],
                "first_seen_at": row[4],
                "page_a": {"page_id": row[5], "title": row[6], "url": row[7]},
                "page_b": {"page_id": row[8], "title": row[9], "url": row[10]},
                "evidence": [],
            }
            for row in cur.fetchall()
        ]
        if not candidats:
            return []

        cur.execute(
            """
            SELECT ce.candidate_id, ce.score,
                   ua.page_id, ua.heading, ua.text,
                   ub.page_id, ub.heading, ub.text
            FROM candidate_evidence ce
            JOIN units ua ON ua.unit_id = ce.unit_a
            JOIN units ub ON ub.unit_id = ce.unit_b
            WHERE ce.candidate_id = ANY(%s)
            ORDER BY ce.candidate_id, ce.score DESC
            """,
            ([c["candidate_id"] for c in candidats],),
        )
        preuves_par_candidat: dict[int, list[dict]] = {}
        for row in cur.fetchall():
            preuves_par_candidat.setdefault(row[0], []).append(
                {
                    "score": row[1],
                    "page_a_id": row[2],
                    "heading_a": row[3],
                    "text_a": row[4],
                    "page_b_id": row[5],
                    "heading_b": row[6],
                    "text_b": row[7],
                }
            )

    for candidat in candidats:
        page_a_id = candidat["page_a"]["page_id"]
        for preuve in preuves_par_candidat.get(candidat["candidate_id"], []):
            # unit_a/unit_b (stockage) ne correspondent pas forcément à
            # page_a/page_b (affichage) : on réaligne sur page_a/page_b.
            if preuve["page_a_id"] == page_a_id:
                heading_a, text_a = preuve["heading_a"], preuve["text_a"]
                heading_b, text_b = preuve["heading_b"], preuve["text_b"]
            else:
                heading_a, text_a = preuve["heading_b"], preuve["text_b"]
                heading_b, text_b = preuve["heading_a"], preuve["text_a"]
            candidat["evidence"].append(
                {
                    "score": preuve["score"],
                    "heading_a": heading_a,
                    "text_a": text_a,
                    "heading_b": heading_b,
                    "text_b": text_b,
                }
            )

    return candidats
