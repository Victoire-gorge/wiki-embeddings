import pytest
import requests

from app.domain.extraction import (
    MAX_CONSECUTIVE_NETWORK_FAILURES,
    TooManyNetworkFailures,
    extract_pages,
)


def _core_ok(title, api_url):
    return {
        "pageid": 1,
        "title": title,
        "ns": 0,
        "fullurl": "https://x",
        "revisions": [{"revid": 1, "slots": {"main": {"content": "texte"}}}],
    }


def _props_vides(title, namespace, api_url):
    return []


def test_extract_pages_assemble_toutes_les_pages_en_cas_de_succes():
    pages, erreurs = extract_pages(
        ["A", "B"],
        lang="fr",
        api_url="x",
        fetch_core=_core_ok,
        fetch_properties=_props_vides,
    )
    assert [p["title"] for p in pages] == ["A", "B"]
    assert erreurs == []


def test_extract_pages_saute_une_page_introuvable_sans_compter_comme_echec_reseau():
    def core(title, api_url):
        if title == "disparue":
            return {"title": title, "missing": True}
        return _core_ok(title, api_url)

    pages, erreurs = extract_pages(
        ["disparue", "B"],
        lang="fr",
        api_url="x",
        fetch_core=core,
        fetch_properties=_props_vides,
    )
    assert [p["title"] for p in pages] == ["B"]
    assert erreurs == [
        {
            "step": "assemble_page",
            "title": "disparue",
            "page_id": None,
            "message": "disparue",
        }
    ]


def test_extract_pages_ne_garde_jamais_le_page_id_d_une_erreur_d_assemblage():
    # Même avec un pageid présent dans la réponse, on ne le propage pas :
    # la page n'a pas été upsertée ce run, le page_id violerait la clé
    # étrangère de run_errors s'il ne correspond à aucune ligne existante.
    def core(title, api_url):
        return {"pageid": 42, "title": title, "ns": 0}

    pages, erreurs = extract_pages(
        ["abimee"],
        lang="fr",
        api_url="x",
        fetch_core=core,
        fetch_properties=_props_vides,
    )
    assert pages == []
    assert erreurs[0]["page_id"] is None


def test_extract_pages_n_appelle_pas_fetch_properties_si_la_page_est_manquante():
    def core(title, api_url):
        return {"title": title, "missing": True}

    def props_jamais_appelee(title, namespace, api_url):
        raise AssertionError(
            "fetch_properties ne doit pas être appelé pour une page manquante"
        )

    pages, erreurs = extract_pages(
        ["disparue"],
        lang="fr",
        api_url="x",
        fetch_core=core,
        fetch_properties=props_jamais_appelee,
    )
    assert pages == []


def test_extract_pages_echecs_reseau_entrecoupes_de_succes_ne_declenchent_pas_larret():
    def core(title, api_url):
        if title.startswith("echec"):
            raise requests.exceptions.ConnectionError("boom")
        return _core_ok(title, api_url)

    titres = []
    for i in range(MAX_CONSECUTIVE_NETWORK_FAILURES * 2):
        titres.append(f"echec{i}")
        titres.append(f"succes{i}")

    pages, erreurs = extract_pages(
        titres,
        lang="fr",
        api_url="x",
        fetch_core=core,
        fetch_properties=_props_vides,
    )
    assert len(pages) == MAX_CONSECUTIVE_NETWORK_FAILURES * 2
    assert len(erreurs) == MAX_CONSECUTIVE_NETWORK_FAILURES * 2


def test_extract_pages_leve_apres_des_echecs_reseau_consecutifs():
    def core(title, api_url):
        raise requests.exceptions.ConnectionError("boom")

    titres = [f"echec{i}" for i in range(MAX_CONSECUTIVE_NETWORK_FAILURES)]

    with pytest.raises(TooManyNetworkFailures):
        extract_pages(
            titres,
            lang="fr",
            api_url="x",
            fetch_core=core,
            fetch_properties=_props_vides,
        )
