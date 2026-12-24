"""Orchestration de l'étape 2 (extraction) : récupère et assemble un lot de
pages depuis l'API MediaWiki.

Isolée de la persistance (upsert dans `pages`, écriture dans `run_errors`) :
cette fonction transforme des titres en pages assemblées et en erreurs
rencontrées, sans toucher la base — ça reste à écrire.
"""

import requests

from app.domain.pages import PageNotFound, UnexpectedPageStructure, assemble_page
from app.domain.wiki_api import fetch_page_core, fetch_page_properties

MAX_CONSECUTIVE_NETWORK_FAILURES = 5


class TooManyNetworkFailures(Exception):
    """Levée après `MAX_CONSECUTIVE_NETWORK_FAILURES` échecs réseau d'affilée
    — signale une panne du wiki, pas des pages isolées.
    """


def extract_pages(
    titles: list[str],
    lang: str,
    api_url: str,
    fetch_core=fetch_page_core,
    fetch_properties=fetch_page_properties,
) -> tuple[list[dict], list[dict]]:
    """Récupère et assemble un lot de pages depuis l'API MediaWiki.

    Parameters
    ----------
    titles : list[str]
        Titres des pages à traiter.
    lang : str
        Langue du wiki interrogé, transmise telle quelle à `assemble_page`.
    api_url : str
        URL de `api.php` du wiki interrogé.
    fetch_core, fetch_properties : callable, optional
        Injectés pour les tests (simuler des échecs sans réseau réel) ; par
        défaut les vraies fonctions de `app.domain.wiki_api`.

    Returns
    -------
    tuple[list[dict], list[dict]]
        Les pages assemblées, et les erreurs rencontrées (chacune un dict
        `step`/`title`/`page_id`/`message`, prêt pour `run_errors` — non
        écrit ici. `page_id` vaut toujours `None` ici : une page qui échoue
        à l'assemblage n'a pas été upsertée dans `pages` ce run, un
        `page_id` non vérifié violerait la clé étrangère de `run_errors`.

    Raises
    ------
    TooManyNetworkFailures
        Si `MAX_CONSECUTIVE_NETWORK_FAILURES` pages d'affilée échouent au
        niveau réseau. Une page introuvable ou de structure inattendue ne
        compte pas : ces cas concernent une page précise, pas le wiki.
    """
    pages = []
    erreurs = []
    echecs_consecutifs = 0

    for title in titles:
        try:
            raw_core = fetch_core(title, api_url)
            raw_properties = (
                []
                if raw_core.get("missing")
                else fetch_properties(title, raw_core["ns"], api_url)
            )
        except requests.exceptions.RequestException as erreur:
            echecs_consecutifs += 1
            erreurs.append(
                {
                    "step": "fetch",
                    "title": title,
                    "page_id": None,
                    "message": str(erreur),
                }
            )
            if echecs_consecutifs >= MAX_CONSECUTIVE_NETWORK_FAILURES:
                raise TooManyNetworkFailures(
                    f"{MAX_CONSECUTIVE_NETWORK_FAILURES} échecs réseau consécutifs, "
                    f"dernier sur '{title}'"
                ) from erreur
            continue

        try:
            page = assemble_page(raw_core, raw_properties, lang)
        except (PageNotFound, UnexpectedPageStructure) as erreur:
            # page_id toujours à None, pas raw_core.get("pageid") : une page
            # qui échoue ici n'a par définition jamais été upsertée dans ce
            # run, donc ce page_id violerait la clé étrangère de run_errors
            # s'il ne correspond à aucune ligne pages existante.
            erreurs.append(
                {
                    "step": "assemble_page",
                    "title": title,
                    "page_id": None,
                    "message": str(erreur),
                }
            )
            echecs_consecutifs = 0
            continue

        echecs_consecutifs = 0
        pages.append(page)

    return pages, erreurs
