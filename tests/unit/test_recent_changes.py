import json
from pathlib import Path

from app.domain.recent_changes import deleted_page_titles, modified_page_titles

FIXTURE = Path(__file__).parent.parent / "fixtures" / "recentchanges_sample.json"
FIXTURE_LOGEVENTS = (
    Path(__file__).parent.parent / "fixtures" / "logevents_delete_sample.json"
)


def _donnees_reelles():
    with open(FIXTURE) as f:
        return json.load(f)["query"]["recentchanges"]


def _logevents_reels():
    with open(FIXTURE_LOGEVENTS) as f:
        return json.load(f)["query"]["logevents"]


def test_modified_page_titles_deduplique_les_editions_repetees():
    titres = modified_page_titles(_donnees_reelles())
    assert len(titres) == 10
    assert len(titres) == len(set(titres))


def test_modified_page_titles_garde_les_deux_titres_d_un_renommage():
    # pageid 30284 : vu d'abord sous "40 % d'azote perdu...", puis sous
    # "Pertes d'azote et pilotage..." après renommage — deux pages
    # distinctes à récupérer, pas une seule à résoudre.
    titres = modified_page_titles(_donnees_reelles())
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


def test_modified_page_titles_respecte_l_ordre_de_premiere_apparition():
    titres = modified_page_titles(_donnees_reelles())
    assert titres[0] == "On découvre le tracteur autonome Pellenc, avec Loïc Vier"


def test_modified_page_titles_vide_pour_aucun_changement():
    assert modified_page_titles([]) == []


def test_deleted_page_titles_ne_garde_que_les_pages_vraiment_absentes():
    # "Roue semeuse" : pageid 0, toujours absente aujourd'hui (vérifié
    # contre le vrai wiki, 2026-12-25). "Sol non calcaire" et "Sol très
    # calcaire (...)" : pageid réel non nul, elles existent de nouveau
    # (restaurées) malgré leur événement de suppression dans le journal —
    # pageid y est recalculé au moment de l'appel, pas figé dans
    # l'historique.
    titres = deleted_page_titles(_logevents_reels())
    assert titres == ["Roue semeuse"]


def test_deleted_page_titles_deduplique_les_entrees_repetees():
    evenements = [
        {"title": "A", "pageid": 0},
        {"title": "A", "pageid": 0},
        {"title": "B", "pageid": 0},
    ]
    assert deleted_page_titles(evenements) == ["A", "B"]


def test_deleted_page_titles_vide_pour_aucun_evenement():
    assert deleted_page_titles([]) == []
