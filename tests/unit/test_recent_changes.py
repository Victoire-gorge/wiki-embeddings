import json
from pathlib import Path

from app.domain.recent_changes import titres_pages_modifiees

FIXTURE = Path(__file__).parent.parent / "fixtures" / "recentchanges_sample.json"


def _donnees_reelles():
    with open(FIXTURE) as f:
        return json.load(f)["query"]["recentchanges"]


def test_titres_pages_modifiees_deduplique_les_editions_repetees():
    titres = titres_pages_modifiees(_donnees_reelles())
    assert len(titres) == 10
    assert len(titres) == len(set(titres))


def test_titres_pages_modifiees_garde_les_deux_titres_d_un_renommage():
    # pageid 30284 : vu d'abord sous "40 % d'azote perdu...", puis sous
    # "Pertes d'azote et pilotage..." après renommage — deux pages
    # distinctes à récupérer, pas une seule à résoudre.
    titres = titres_pages_modifiees(_donnees_reelles())
    ancien_titre = (
        "40 % d'azote perdu, c'est balancer plus de 100 € par hectare "
        "à la poubelle, tu as les moyens ?"
    )
    nouveau_titre = (
        "Pertes d'azote et pilotage dynamique de la fertilisation "
        "azotée, Bertrand Omon"
    )
    assert ancien_titre in titres
    assert nouveau_titre in titres


def test_titres_pages_modifiees_respecte_l_ordre_de_premiere_apparition():
    titres = titres_pages_modifiees(_donnees_reelles())
    assert titres[0] == "On découvre le tracteur autonome Pellenc, avec Loïc Vier"


def test_titres_pages_modifiees_vide_pour_aucun_changement():
    assert titres_pages_modifiees([]) == []
