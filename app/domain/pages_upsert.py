"""Upsert des pages assemblées (`app.domain.pages.assemble_page`) dans la
table `pages`.

`page_type` est une colonne générée depuis `properties` (CLAUDE.md) : jamais
écrite directement. `last_seen_at` a un `DEFAULT now()` qui ne s'applique
qu'à l'`INSERT` — remis à `now()` explicitement dans le `DO UPDATE SET`,
sinon une page déjà vue garderait pour toujours la date de son premier
passage.
"""

import psycopg
from psycopg.types.json import Jsonb


def upsert_pages(pages: list[dict], conn: psycopg.Connection) -> None:
    """Insère ou met à jour chaque page (upsert sur `page_id`).

    Parameters
    ----------
    pages : list[dict]
        Dicts produits par `app.domain.pages.assemble_page`.
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    """
    with conn.cursor() as cur:
        for page in pages:
            cur.execute(
                """
                INSERT INTO pages (
                    page_id, title, url, lang, namespace, is_redirect,
                    revision_id, wikitext, properties, langlinks, categories
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (page_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    url = EXCLUDED.url,
                    lang = EXCLUDED.lang,
                    namespace = EXCLUDED.namespace,
                    is_redirect = EXCLUDED.is_redirect,
                    revision_id = EXCLUDED.revision_id,
                    wikitext = EXCLUDED.wikitext,
                    properties = EXCLUDED.properties,
                    langlinks = EXCLUDED.langlinks,
                    categories = EXCLUDED.categories,
                    last_seen_at = now()
                """,
                (
                    page["page_id"],
                    page["title"],
                    page["url"],
                    page["lang"],
                    page["namespace"],
                    page["is_redirect"],
                    page["revision_id"],
                    page["wikitext"],
                    Jsonb(page["properties"]),
                    Jsonb(page["langlinks"]),
                    Jsonb(page["categories"]),
                ),
            )


def delete_pages_by_title(titles: list[str], conn: psycopg.Connection) -> None:
    """Supprime les pages confirmées absentes du wiki (voir
    `app.domain.extraction.extract_pages`, erreurs `step == "missing"`).

    Par titre, pas par `page_id` : une page manquante n'en fournit jamais
    (CLAUDE.md), alors que la ligne `pages` existante garde encore son
    dernier titre connu.

    Supprime aussi les unités de ces pages (`units.page_id` référence
    `pages` sans `ON DELETE CASCADE` — sans ça, `DELETE FROM pages`
    échouerait dès qu'une page supprimée a déjà des unités). Ne purge pas
    les points Qdrant correspondants : aucune étape de `run_incremental`
    ne touche encore Qdrant aujourd'hui, à revisiter une fois étape 4/5/6
    branchées (voir docs/todo.md).

    Parameters
    ----------
    titles : list[str]
        Titres à supprimer. Ne fait rien si vide ou si un titre ne
        correspond à aucune ligne (page jamais upsertée).
    conn : psycopg.Connection
        Connexion ouverte vers PostgreSQL. Ne commit pas : à la charge de
        l'appelant.
    """
    if not titles:
        return
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM units WHERE page_id IN "
            "(SELECT page_id FROM pages WHERE title = ANY(%s))",
            (titles,),
        )
        cur.execute("DELETE FROM pages WHERE title = ANY(%s)", (titles,))


def fetch_page_context(
    page_ids: list[int], conn: psycopg.Connection
) -> dict[int, dict]:
    """Lit `lang`/`page_type`/`production` pour un ensemble de pages.

    Sert à l'étape 5 (`app.domain.vectorization`) : une unité ne connaît
    que son `page_id`, pas les propriétés de sa page — nécessaires pour
    construire son payload Qdrant (`build_payload`).

    `properties -> 'production'` (et non `->>`) : rend directement
    une valeur Python (`str`, `list[str]` ou `None` si absente), jsonb
    étant décodé nativement par psycopg — pas besoin d'aplatir une
    chaîne JSON à la main.

    Parameters
    ----------
    page_ids : list[int]
    conn : psycopg.Connection

    Returns
    -------
    dict[int, dict]
        `page_id -> {"lang", "page_type", "production"}`.
    """
    if not page_ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT page_id, lang, page_type, properties -> 'production' "
            "FROM pages WHERE page_id = ANY(%s)",
            (page_ids,),
        )
        return {
            row[0]: {"lang": row[1], "page_type": row[2], "production": row[3]}
            for row in cur.fetchall()
        }
