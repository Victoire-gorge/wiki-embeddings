"""Assemblage d'une ligne `pages` à partir des réponses brutes de l'API
MediaWiki (étape 2 du pipeline) — transformation pure.
"""

from __future__ import annotations

from app.domain.smw_properties import flatten_smw_properties


class PageIntrouvable(Exception):
    """La page n'existe plus côté wiki (`missing` dans la réponse `action=query`).

    Peut arriver si elle a été supprimée ou renommée entre le listing de
    l'étape 1 et l'appel de l'étape 2.
    """


class StructurePageInattendue(Exception):
    """La réponse `action=query` d'une page non manquante n'a pas la forme
    attendue (champ absent) — signale un changement de l'API, pas une page
    atypique (voir `PageIntrouvable` pour une page qui a simplement disparu).
    """


def assemble_page(raw_core: dict, raw_properties: list[dict], lang: str) -> dict:
    """Construit le dict correspondant à une ligne de la table `pages`.

    Parameters
    ----------
    raw_core : dict
        Un élément de `query.pages` renvoyé par `action=query` avec
        `prop=revisions|info|langlinks|categories`.
    raw_properties : list[dict]
        `query.data` renvoyé par `action=smwbrowse`.
    lang : str
        Langue du wiki interrogé — ne se déduit jamais de la réponse API
        (CLAUDE.md, colonne `lang`).

    Returns
    -------
    dict
        Clés : `page_id`, `title`, `url`, `lang`, `namespace`, `is_redirect`,
        `revision_id`, `wikitext`, `properties`, `langlinks`, `categories`.

    Raises
    ------
    PageIntrouvable
        Si `raw_core` porte `"missing": true`.
    StructurePageInattendue
        Si un champ attendu d'une page non manquante est absent.
    """
    if raw_core.get("missing"):
        raise PageIntrouvable(raw_core.get("title", "titre inconnu"))

    try:
        revision = raw_core["revisions"][0]
        return {
            "page_id": raw_core["pageid"],
            "title": raw_core["title"],
            "url": raw_core["fullurl"],
            "lang": lang,
            "namespace": raw_core["ns"],
            "is_redirect": raw_core.get("redirect", False),
            "revision_id": revision["revid"],
            "wikitext": revision["slots"]["main"]["content"],
            "properties": flatten_smw_properties(raw_properties),
            "langlinks": raw_core.get("langlinks", []),
            "categories": raw_core.get("categories", []),
        }
    except (KeyError, IndexError) as erreur:
        raise StructurePageInattendue(f"champ manquant : {erreur}") from erreur
