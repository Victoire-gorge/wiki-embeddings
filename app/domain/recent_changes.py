"""Extraction des titres modifiés depuis le watermark (étape 1 du
pipeline) — transformation pure.
"""


def modified_page_titles(raw_recentchanges: list[dict]) -> list[str]:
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


def deleted_page_titles(raw_logevents: list[dict]) -> list[str]:
    """Dédoublonne les titres des pages réellement supprimées, parmi les
    événements du journal de suppression.

    `pageid` y est recalculé par MediaWiki au moment de l'appel, contre
    l'état réel actuel du wiki — pas figé dans l'historique. Il vaut `0`
    si le titre n'existe plus du tout aujourd'hui (vraie suppression), ou
    l'identifiant réel si la page existe de nouveau (restaurée depuis,
    voir docs/todo.md) ou si l'événement concerne autre chose qu'une
    suppression de page entière (ex. purge d'une ancienne révision de
    fichier — mesuré : n'arrive jamais en `ns=0`, mais le filtre reste
    correct si ça changeait). Ces titres ne sont que des **candidats** :
    `pageid == 0` ici ne garantit pas qu'ils le seront encore au moment où
    l'étape 2 les traitera (restauration possible entre-temps) — c'est
    `extract_pages` qui vérifie en direct avant toute suppression réelle.

    Parameters
    ----------
    raw_logevents : list[dict]
        Éléments bruts de `query.logevents` (`action=query`,
        `list=logevents`, `letype=delete`).

    Returns
    -------
    list[str]
        Les titres distincts actuellement sans page, dans l'ordre de
        première apparition.
    """
    vus: dict[str, None] = {}
    for evenement in raw_logevents:
        if evenement["pageid"] == 0:
            vus.setdefault(evenement["title"], None)
    return list(vus)
