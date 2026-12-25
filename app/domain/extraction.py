"""Orchestration de l'étape 2 (extraction) : récupère et assemble un lot de
pages depuis l'API MediaWiki.

Isolée de la persistance (upsert dans `pages`, écriture dans `run_errors`) :
cette fonction transforme des titres en pages assemblées et en erreurs
rencontrées, sans toucher la base.
"""

import requests

from app.domain.pages import PageNotFound, UnexpectedPageStructure, assemble_page
from app.domain.wiki_api import fetch_page_properties, fetch_pages_core

MAX_CONSECUTIVE_NETWORK_FAILURES = 5

# Limite anonyme mesurée sur le vrai wiki (docs/todo.md) : au-delà,
# action=query renvoie une erreur plutôt que de tronquer silencieusement.
CORE_BATCH_SIZE = 50


class TooManyNetworkFailures(Exception):
    """Levée après `MAX_CONSECUTIVE_NETWORK_FAILURES` appels réseau d'affilée
    en échec — signale une panne du wiki, pas des pages isolées. Un lot
    groupé raté compte pour un seul échec, quel que soit le nombre de
    titres qu'il portait : c'est l'appel HTTP qui a échoué, pas chaque
    titre indépendamment (un échec réseau sur un lot groupé est
    tout-ou-rien, il n'existe pas de résultat partiel).
    """


def _chunked(items: list[str], size: int) -> list[list[str]]:
    """Découpe `items` en lots d'au plus `size` éléments, dans l'ordre."""
    return [items[i : i + size] for i in range(0, len(items), size)]


def _signaler_echec_reseau(
    titres_concernes: list[str], message: str, erreurs: list[dict]
) -> None:
    """Ajoute une entrée d'erreur `fetch` par titre concerné par un même
    échec réseau (un lot groupé raté en concerne plusieurs à la fois).
    """
    erreurs.extend(
        {"step": "fetch", "title": titre, "page_id": None, "message": message}
        for titre in titres_concernes
    )


def extract_pages(
    titles: list[str],
    lang: str,
    api_url: str,
    fetch_core=fetch_pages_core,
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
    fetch_core : callable, optional
        Appelle `action=query` pour un lot de titres (`CORE_BATCH_SIZE` au
        plus) et renvoie leurs pages brutes. Injecté pour les tests ; par
        défaut `app.domain.wiki_api.fetch_pages_core`.
    fetch_properties : callable, optional
        Appelle `action=smwbrowse` pour une seule page (l'API ne groupe
        pas). Injecté pour les tests ; par défaut
        `app.domain.wiki_api.fetch_page_properties`.

    Returns
    -------
    tuple[list[dict], list[dict]]
        Les pages assemblées, et les erreurs rencontrées (chacune un dict
        `step`/`title`/`page_id`/`message`, prêt pour `run_errors` — non
        écrit ici). `page_id` vaut toujours `None` ici : une page qui
        échoue à l'assemblage n'a pas été upsertée dans `pages` ce run, un
        `page_id` non vérifié violerait la clé étrangère de `run_errors`.
        `step` vaut `"missing"` pour une page confirmée absente
        (`PageNotFound` — l'orchestrateur peut la supprimer de `pages`) ou
        `"assemble_page"` pour une page présente mais mal formée
        (`UnexpectedPageStructure` — ne jamais la supprimer).

    Raises
    ------
    TooManyNetworkFailures
        Si `MAX_CONSECUTIVE_NETWORK_FAILURES` appels réseau d'affilée
        échouent (lots groupés ou appels de propriétés individuels, voir
        la docstring de l'exception). Une page introuvable ou de structure
        inattendue ne compte pas : ces cas concernent une page précise,
        pas le wiki.
    """
    pages = []
    erreurs = []
    echecs_consecutifs = 0

    for lot in _chunked(titles, CORE_BATCH_SIZE):
        try:
            raw_cores = fetch_core(lot, api_url)
        except requests.exceptions.RequestException as erreur:
            echecs_consecutifs += 1
            _signaler_echec_reseau(lot, str(erreur), erreurs)
            if echecs_consecutifs >= MAX_CONSECUTIVE_NETWORK_FAILURES:
                raise TooManyNetworkFailures(
                    f"{MAX_CONSECUTIVE_NETWORK_FAILURES} appels réseau échoués "
                    f"d'affilée, dernier sur le lot se terminant par '{lot[-1]}'"
                ) from erreur
            continue

        echecs_consecutifs = 0

        for raw_core in raw_cores:
            title = raw_core["title"]
            try:
                raw_properties = (
                    []
                    if raw_core.get("missing")
                    else fetch_properties(title, raw_core["ns"], api_url)
                )
            except requests.exceptions.RequestException as erreur:
                echecs_consecutifs += 1
                _signaler_echec_reseau([title], str(erreur), erreurs)
                if echecs_consecutifs >= MAX_CONSECUTIVE_NETWORK_FAILURES:
                    raise TooManyNetworkFailures(
                        f"{MAX_CONSECUTIVE_NETWORK_FAILURES} appels réseau "
                        f"échoués d'affilée, dernier sur '{title}'"
                    ) from erreur
                continue

            try:
                page = assemble_page(raw_core, raw_properties, lang)
            except (PageNotFound, UnexpectedPageStructure) as erreur:
                # page_id toujours à None, pas raw_core.get("pageid") : une
                # page qui échoue ici n'a par définition jamais été
                # upsertée dans ce run, donc ce page_id violerait la clé
                # étrangère de run_errors s'il ne correspond à aucune ligne
                # pages existante.
                #
                # step distingue les deux cas : PageNotFound ("missing")
                # signale une page réellement absente, que l'orchestrateur
                # peut supprimer de `pages` ; UnexpectedPageStructure
                # ("assemble_page") signale une page qui existe toujours
                # mais dont on a raté l'analyse — ne jamais la supprimer.
                step = (
                    "missing" if isinstance(erreur, PageNotFound) else "assemble_page"
                )
                erreurs.append(
                    {
                        "step": step,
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
