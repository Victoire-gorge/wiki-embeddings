import json
from pathlib import Path

import pytest

from app.domain.pages import PageNotFound, UnexpectedPageStructure, assemble_page

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _page_brute(nom_fichier):
    with open(FIXTURES / nom_fichier) as f:
        return json.load(f)["query"]["pages"][0]


def test_assemble_page_mappe_les_champs_d_une_page_normale():
    raw_core = _page_brute("query_page_agroforesterie.json")
    page = assemble_page(raw_core, raw_properties=[], lang="fr")

    assert page["page_id"] == 8289
    assert page["title"] == "Agroforesterie"
    assert page["url"] == "https://wiki.tripleperformance.fr/wiki/Agroforesterie"
    assert page["lang"] == "fr"
    assert page["namespace"] == 0
    assert page["is_redirect"] is False
    assert page["revision_id"] == 180272
    assert page["wikitext"].startswith("{{Grande thématique")
    assert {"lang": "en", "title": "Agroforestry"} in page["langlinks"]
    assert {"ns": 14, "title": "Catégorie:Agroforesterie"} in page["categories"]


def test_assemble_page_detecte_une_redirection():
    raw_core = _page_brute("query_page_redirect.json")
    page = assemble_page(raw_core, raw_properties=[], lang="fr")

    assert page["is_redirect"] is True
    assert page["wikitext"].startswith("#REDIRECTION")


def test_assemble_page_sans_langlinks_ni_categories_renvoie_des_listes_vides():
    raw_core = _page_brute("query_page_redirect.json")
    page = assemble_page(raw_core, raw_properties=[], lang="fr")

    assert page["langlinks"] == []
    assert page["categories"] == []


def test_assemble_page_leve_page_introuvable_si_la_page_a_disparu():
    raw_core = _page_brute("query_page_missing.json")

    with pytest.raises(PageNotFound):
        assemble_page(raw_core, raw_properties=[], lang="fr")


def test_assemble_page_leve_structure_inattendue_si_un_champ_essentiel_manque():
    # Jamais observé en pratique — cas fabriqué pour vérifier le garde-fou.
    raw_core = {"pageid": 1, "title": "Exemple", "ns": 0, "fullurl": "https://x"}

    with pytest.raises(UnexpectedPageStructure):
        assemble_page(raw_core, raw_properties=[], lang="fr")


def test_assemble_page_convertit_une_structure_smw_inattendue_en_structure_de_page():
    # Observé en vrai sur le wiki (2026-12-25) : une page dont les
    # propriétés SMW ont un page_type à plusieurs valeurs. flatten_smw_
    # properties lève UnexpectedSmwStructure, assemble_page doit la
    # convertir pour que extraction.py n'ait qu'une seule exception à
    # attraper pour « cette page a une structure inattendue ».
    raw_core = _page_brute("query_page_agroforesterie.json")
    raw_properties = [
        {
            "property": "A_un_type_de_page",
            "dataitem": [{"item": "Fiche technique"}, {"item": "Portail"}],
        }
    ]

    with pytest.raises(UnexpectedPageStructure):
        assemble_page(raw_core, raw_properties, lang="fr")
