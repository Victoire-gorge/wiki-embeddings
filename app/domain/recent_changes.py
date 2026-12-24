"""Extraction des titres modifiés depuis le watermark (étape 1 du
pipeline) — transformation pure.
"""


def titres_pages_modifiees(raw_recentchanges: list[dict]) -> list[str]:
    """Dédoublonne les titres des changements récents.

    Une même page peut apparaître plusieurs fois (plusieurs éditions) : on
    ne veut la refaire passer qu'une fois par l'étape 2. Un renommage fait
    apparaître deux titres distincts pour deux `page_id` distincts (la
    page déplacée garde son `page_id` sous le nouveau titre, la redirection
    laissée à l'ancien titre en reçoit un nouveau) — pas de logique
    spéciale nécessaire, dédupliquer par titre suffit : l'étape 2 upserte
    déjà par `page_id`.

    Parameters
    ----------
    raw_recentchanges : list[dict]
        Éléments bruts de `query.recentchanges` (`action=query`,
        `list=recentchanges`).

    Returns
    -------
    list[str]
        Les titres distincts, dans l'ordre de première apparition.
    """
    vus: dict[str, None] = {}
    for changement in raw_recentchanges:
        vus.setdefault(changement["title"], None)
    return list(vus)
