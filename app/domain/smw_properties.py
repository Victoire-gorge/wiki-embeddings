"""Aplatissement des propriétés SMW (étape 2 du pipeline) — transformation pure.

`action=smwbrowse` répond par propriété avec une structure imbriquée
(`property`/`dataitem`/`direction`). Cette fonction la transforme en un dict
simple `{nom: valeur(s)}`, pour que `properties ->> 'clé'` reste une lecture
directe en base (CLAUDE.md, « `properties` stocke un dict aplati »).
"""

from __future__ import annotations


# Propriétés internes à SMW/MediaWiki (bookkeeping), jamais saisies par un
# éditeur — mesuré sur un exemple réel (page Vidéo) : ___PAGEID, ___NREV,
# _MDAT, __wikisearch_*... Aucune valeur métier, jamais stockées.
def _est_propriete_interne(nom: str) -> bool:
    return nom.startswith("_")


# Renommage explicite des seules propriétés utilisées aujourd'hui (filtres
# Qdrant, colonnes générées) — les autres gardent leur nom SMW brut
# (CLAUDE.md, « Les propriétés qu'on utilise sont renommées... »).
_RENOMMAGE = {
    "A_un_type_de_page": "page_type",
    "A_un_type_de_production": "production",
}


class StructureSmwInattendue(Exception):
    """Levée quand la réponse `smwbrowse` ne respecte pas la forme attendue.

    Distincte d'une valeur inattendue (qui se journalise et n'interrompt pas
    le traitement, CLAUDE.md « Deux niveaux de garde-fou ») : ici, c'est la
    *forme* de la réponse qui est en cause, pas son contenu.
    """


def flatten_smw_properties(raw_properties: list[dict]) -> dict[str, str | list[str]]:
    """Transforme la liste `query.data` d'une réponse `smwbrowse` en dict plat.

    Parameters
    ----------
    raw_properties : list[dict]
        La liste `query.data` telle que renvoyée par `action=smwbrowse`.

    Returns
    -------
    dict[str, str | list[str]]
        Une valeur scalaire si la propriété n'a qu'un seul `dataitem`, une
        liste sinon. Les propriétés internes à SMW sont absentes.

    Raises
    ------
    StructureSmwInattendue
        Si un élément n'a pas la forme attendue (`property` ou `dataitem`
        absent, `dataitem` sans `item`), ou si `page_type` — réputée
        mono-valuée — a plusieurs valeurs.
    """
    plat: dict[str, str | list[str]] = {}
    for propriete in raw_properties:
        nom = propriete.get("property")
        if nom is None:
            raise StructureSmwInattendue("élément sans clé 'property'")
        if _est_propriete_interne(nom):
            continue

        dataitems = propriete.get("dataitem")
        if dataitems is None:
            raise StructureSmwInattendue(f"'{nom}' sans clé 'dataitem'")

        valeurs = []
        for item in dataitems:
            if "item" not in item:
                raise StructureSmwInattendue(f"'{nom}' : dataitem sans 'item'")
            valeurs.append(item["item"])

        if not valeurs:
            continue

        nom = _RENOMMAGE.get(nom, nom)
        if nom == "page_type" and len(valeurs) > 1:
            raise StructureSmwInattendue("'page_type' a plusieurs valeurs")

        plat[nom] = valeurs[0] if len(valeurs) == 1 else valeurs

    return plat
