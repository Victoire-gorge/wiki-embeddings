import json
from pathlib import Path

import pytest

from app.domain.smw_properties import UnexpectedSmwStructure, flatten_smw_properties

FIXTURE = Path(__file__).parent.parent / "fixtures" / "smwbrowse_video_sample.json"


def _donnees_reelles():
    with open(FIXTURE) as f:
        return json.load(f)["query"]["data"]


def test_flatten_ecarte_les_proprietes_internes_smw():
    plat = flatten_smw_properties(_donnees_reelles())
    assert not any(cle.startswith("_") for cle in plat)


def test_flatten_renomme_page_type_et_production():
    plat = flatten_smw_properties(_donnees_reelles())
    assert plat["page_type"] == "Vidéo"
    assert plat["production"] == "Grandes_cultures#0##"


def test_flatten_garde_une_valeur_scalaire_pour_une_propriete_mono_valuee():
    plat = flatten_smw_properties(_donnees_reelles())
    assert plat["A_un_résumé"].startswith("Dans cette conférence")


def test_flatten_garde_une_liste_pour_une_propriete_multivaluee():
    plat = flatten_smw_properties(_donnees_reelles())
    assert plat["A_un_mot-clé"] == [
        "Grandes_cultures#0##",
        "Couverts_végétaux#0##",
        "Biologie/Agronomie#0##",
        "Gestion_des_couverts_végétaux_en_grandes_cultures#0##",
        "Couverts_permanents_en_grandes_cultures#0##",
        "Association_de_cultures_en_grandes_cultures#0##",
        "Régénération_des_sols#0##",
    ]


def test_flatten_leve_une_erreur_si_dataitem_manque():
    with pytest.raises(UnexpectedSmwStructure):
        flatten_smw_properties([{"property": "A_un_test"}])


def test_flatten_leve_une_erreur_si_item_manque_dans_un_dataitem():
    brut = [{"property": "A_un_test", "dataitem": [{"type": 2}]}]
    with pytest.raises(UnexpectedSmwStructure):
        flatten_smw_properties(brut)


def test_flatten_leve_une_erreur_si_property_manque():
    with pytest.raises(UnexpectedSmwStructure):
        flatten_smw_properties([{"dataitem": [{"type": 2, "item": "x"}]}])


def test_flatten_leve_une_erreur_si_page_type_a_plusieurs_valeurs():
    brut = [
        {
            "property": "A_un_type_de_page",
            "dataitem": [
                {"type": 2, "item": "Vidéo"},
                {"type": 2, "item": "Article"},
            ],
        }
    ]
    with pytest.raises(UnexpectedSmwStructure):
        flatten_smw_properties(brut)


def test_flatten_ignore_une_propriete_sans_valeur():
    brut = [{"property": "A_un_test", "dataitem": []}]
    assert flatten_smw_properties(brut) == {}


def _page_type(valeurs: list[str]) -> list[dict]:
    return [
        {
            "property": "A_un_type_de_page",
            "dataitem": [{"type": 2, "item": v} for v in valeurs],
        }
    ]


def test_flatten_retire_le_modificateur_portail_thematique():
    plat = flatten_smw_properties(_page_type(["Fiche technique", "Portail thématique"]))
    assert plat["page_type"] == "Fiche technique"


def test_flatten_retire_le_modificateur_page_en_cours_de_redaction():
    plat = flatten_smw_properties(
        _page_type(["Retour d'expérience", "Page en cours de rédaction"])
    )
    assert plat["page_type"] == "Retour d'expérience"


def test_flatten_retire_les_deux_modificateurs_a_la_fois():
    valeurs = ["Fiche technique", "Portail thématique", "Page en cours de rédaction"]
    plat = flatten_smw_properties(_page_type(valeurs))
    assert plat["page_type"] == "Fiche technique"


def test_flatten_omet_page_type_si_seuls_des_modificateurs_sont_presents():
    plat = flatten_smw_properties(_page_type(["Portail thématique"]))
    assert "page_type" not in plat


def test_flatten_ignore_une_propriete_inverse():
    brut = [
        {
            "property": "Est_dans_le_portail",
            "direction": "inverse",
            "dataitem": [{"type": 9, "item": "Agroforesterie_en_viticulture#0##"}],
        }
    ]
    assert flatten_smw_properties(brut) == {}


def test_flatten_garde_la_valeur_directe_si_propriete_aussi_vue_en_inverse():
    brut = [
        {
            "property": "Est_dans_le_portail",
            "direction": "direct",
            "dataitem": [{"type": 9, "item": "Thématiques#0##"}],
        },
        {
            "property": "Est_dans_le_portail",
            "direction": "inverse",
            "dataitem": [{"type": 9, "item": "Agroforesterie_en_viticulture#0##"}],
        },
    ]
    plat = flatten_smw_properties(brut)
    assert plat["Est_dans_le_portail"] == "Thématiques#0##"
