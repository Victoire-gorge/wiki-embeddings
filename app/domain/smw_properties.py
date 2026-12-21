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

# `page_type` mélange deux informations : le type de contenu réel, et un
# rôle optionnel superposé. Mesuré sur 300 pages réelles (2026-12-10) : les
# 6 pages où `page_type` a plusieurs valeurs combinent toutes un vrai type
# avec l'une de ces deux étiquettes — jamais deux vrais types entre eux.
# Retirées avant de vérifier que `page_type` reste mono-valué ; l'info
# elle-même n'est pas conservée ailleurs (voir CLAUDE.md).
_MODIFICATEURS_PAGE_TYPE = {
    "Portail thématique",
    "Page en cours de rédaction",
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
        liste sinon. Les propriétés internes à SMW et celles en direction
        `inverse` sont absentes.

    Raises
    ------
    StructureSmwInattendue
        Si un élément n'a pas la forme attendue (`property` ou `dataitem`
        absent, `dataitem` sans `item`), ou si `page_type` a plusieurs
        valeurs après avoir retiré les modificateurs connus
        (`_MODIFICATEURS_PAGE_TYPE`).
    """
    plat: dict[str, str | list[str]] = {}
    for propriete in raw_properties:
        nom = propriete.get("property")
        if nom is None:
            raise StructureSmwInattendue("élément sans clé 'property'")
        if _est_propriete_interne(nom):
            continue

        # Une même propriété peut apparaître deux fois : une fois où la page
        # est sujet ("direct", ce qu'elle déclare sur elle-même), une fois où
        # elle est objet ("inverse", ce que d'autres pages déclarent à son
        # sujet). Mesuré sur 300 pages réelles (2026-12-10) : 13 pages (4,3 %)
        # ont les deux pour une même propriété — sans ce filtre, l'ordre
        # d'itération déciderait silencieusement laquelle écrase l'autre
        # (voir CLAUDE.md, « direction »).
        if propriete.get("direction") == "inverse":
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
        if nom == "page_type":
            valeurs = [v for v in valeurs if v not in _MODIFICATEURS_PAGE_TYPE]
            if len(valeurs) > 1:
                raise StructureSmwInattendue("'page_type' a plusieurs valeurs")
            if not valeurs:
                continue

        plat[nom] = valeurs[0] if len(valeurs) == 1 else valeurs

    return plat
