"""Appels à l'API MediaWiki du wiki Triple Performance (étape 2 du pipeline).

Fonctions volontairement sans logique — pas testées unitairement au-delà
d'une vérification manuelle contre le vrai service (même convention que
`app/domain/openai_embedding.py` : un mock de `requests` ne testerait que
notre propre hypothèse sur la forme de la réponse, pas la réalité de
l'API). Toute la logique d'interprétation vit dans `app/domain/pages.py`,
qui est pure et testée avec de vraies fixtures.
"""

import json

import requests

_TIMEOUT_SECONDS = 10


def fetch_page_core(title: str, api_url: str) -> dict:
    """Appelle `action=query` pour une page et renvoie son objet brut.

    Parameters
    ----------
    title : str
        Titre exact de la page.
    api_url : str
        URL de `api.php` du wiki interrogé.

    Returns
    -------
    dict
        L'élément correspondant de `query.pages` (forme brute, non
        interprétée — voir `app.domain.pages.assemble_page`).

    Raises
    ------
    requests.exceptions.RequestException
        En cas d'échec réseau ou HTTP (timeout, 5xx...).
    """
    response = requests.get(
        api_url,
        params={
            "action": "query",
            "titles": title,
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
    return response.json()["query"]["pages"][0]


def fetch_page_properties(title: str, namespace: int, api_url: str) -> list[dict]:
    """Appelle `action=smwbrowse` pour une page et renvoie `query.data` brut.

    Parameters
    ----------
    title : str
        Titre exact de la page.
    namespace : int
        Espace de noms de la page (`ns` renvoyé par `fetch_page_core`).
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
