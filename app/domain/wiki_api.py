"""Appels à l'API MediaWiki du wiki Triple Performance (étape 2 du pipeline).

Fonctions volontairement sans logique — pas testées unitairement au-delà
d'une vérification manuelle contre le vrai service (même convention que
`app/domain/openai_embedding.py` : un mock de `requests` ne testerait que
notre propre hypothèse sur la forme de la réponse, pas la réalité de
l'API). Toute la logique d'interprétation vit dans `app/domain/pages.py`,
qui est pure et testée avec de vraies fixtures.
"""

import json
from datetime import datetime

import requests

_TIMEOUT_SECONDS = 10


def fetch_pages_core(titles: list[str], api_url: str) -> list[dict]:
    """Appelle `action=query` pour un lot de titres et renvoie leurs objets
    bruts.

    Un seul appel HTTP pour tout le lot — `titles` ne doit jamais dépasser
    50 éléments, la limite anonyme mesurée sur le wiki réel (au-delà,
    l'API renvoie une erreur `toomanyvalues` plutôt que de tronquer
    silencieusement ; voir `app.domain.extraction.CORE_BATCH_SIZE`, qui
    garantit cette limite par construction avant l'appel).

    Parameters
    ----------
    titles : list[str]
        Titres exacts des pages, au plus 50.
    api_url : str
        URL de `api.php` du wiki interrogé.

    Returns
    -------
    list[dict]
        Les éléments de `query.pages` (forme brute, non interprétée — voir
        `app.domain.pages.assemble_page`), un par titre, chacun portant son
        propre champ `title` pour l'association. Une page manquante a
        `missing: true`, elle n'est pas absente de la liste.

    Raises
    ------
    requests.exceptions.RequestException
        En cas d'échec réseau ou HTTP (timeout, 5xx...).
    """
    response = requests.get(
        api_url,
        params={
            "action": "query",
            "titles": "|".join(titles),
            "prop": "revisions|info|langlinks|categories",
            "rvprop": "ids|content",
            "rvslots": "main",
            "inprop": "url",
            "format": "json",
            "formatversion": "2",
        },
        timeout=_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()["query"]["pages"]


def fetch_page_properties(title: str, namespace: int, api_url: str) -> list[dict]:
    """Appelle `action=smwbrowse` pour une page et renvoie `query.data` brut.

    Parameters
    ----------
    title : str
        Titre exact de la page.
    namespace : int
        Espace de noms de la page (`ns` renvoyé par `fetch_pages_core`).
    api_url : str
        URL de `api.php` du wiki interrogé.

    Returns
    -------
    list[dict]
        La liste brute `query.data` (forme brute, non interprétée — voir
        `app.domain.smw_properties.flatten_smw_properties`).

    Raises
    ------
    requests.exceptions.RequestException
        En cas d'échec réseau ou HTTP (timeout, 5xx...).
    """
    response = requests.get(
        api_url,
        params={
            "action": "smwbrowse",
            "browse": "subject",
            "params": json.dumps({"subject": title, "ns": namespace}),
            "format": "json",
        },
        timeout=_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()["query"]["data"]


def fetch_recent_changes(since: datetime, api_url: str) -> list[dict]:
    """Appelle `list=recentchanges` et renvoie tous les changements depuis
    `since`, en suivant la pagination (`rccontinue`) jusqu'à épuisement.

    Parameters
    ----------
    since : datetime
        Le watermark : point dans le temps depuis lequel chercher les
        changements (voir CLAUDE.md, « Le curseur n'avance qu'en cas de
        run complet réussi »).
    api_url : str
        URL de `api.php` du wiki interrogé.

    Returns
    -------
    list[dict]
        Les éléments bruts de `query.recentchanges` de tous les lots
        (forme brute, non interprétée — voir
        `app.domain.recent_changes.modified_page_titles`).

    Raises
    ------
    requests.exceptions.RequestException
        En cas d'échec réseau ou HTTP (timeout, 5xx...).
    """
    params = {
        "action": "query",
        "list": "recentchanges",
        "rcstart": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rcdir": "newer",
        "rcnamespace": "0",
        "rcprop": "title|ids|timestamp",
        "rclimit": "500",
        "format": "json",
        "formatversion": "2",
    }
    changements: list[dict] = []
    while True:
        response = requests.get(api_url, params=params, timeout=_TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
        changements.extend(data["query"]["recentchanges"])
        if "continue" not in data:
            return changements
        params.update(data["continue"])


def fetch_delete_events(since: datetime, api_url: str) -> list[dict]:
    """Appelle `list=logevents&letype=delete` et renvoie tous les
    événements depuis `since`, en suivant la pagination (`lecontinue`)
    jusqu'à épuisement.

    Les suppressions sont des événements de journal, elles n'apparaissent
    pas dans `list=recentchanges` (CLAUDE.md : « L'étape 1 doit aussi
    récupérer les suppressions »).

    Parameters
    ----------
    since : datetime
        Le watermark : point dans le temps depuis lequel chercher les
        événements.
    api_url : str
        URL de `api.php` du wiki interrogé.

    Returns
    -------
    list[dict]
        Les éléments bruts de `query.logevents` de tous les lots (forme
        brute, non interprétée — voir
        `app.domain.recent_changes.deleted_page_titles`).

    Raises
    ------
    requests.exceptions.RequestException
        En cas d'échec réseau ou HTTP (timeout, 5xx...).
    """
    params = {
        "action": "query",
        "list": "logevents",
        "letype": "delete",
        "lenamespace": "0",
        "lestart": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ledir": "newer",
        "lelimit": "500",
        "format": "json",
        "formatversion": "2",
    }
    evenements: list[dict] = []
    while True:
        response = requests.get(api_url, params=params, timeout=_TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
        evenements.extend(data["query"]["logevents"])
        if "continue" not in data:
            return evenements
        params.update(data["continue"])
