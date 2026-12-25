import pytest
import requests

from app.domain.extraction import (
    CORE_BATCH_SIZE,
    MAX_CONSECUTIVE_NETWORK_FAILURES,
    TooManyNetworkFailures,
    extract_pages,
)


def _core_ok(titles, api_url):
    return [
        {
            "pageid": i + 1,
            "title": title,
            "ns": 0,
            "fullurl": "https://x",
            "revisions": [{"revid": 1, "slots": {"main": {"content": "texte"}}}],
        }
        for i, title in enumerate(titles)
    ]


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


def test_extract_pages_groupe_les_titres_par_lots_de_core_batch_size():
    appels = []

    def core(titles, api_url):
        appels.append(list(titles))
        return _core_ok(titles, api_url)

    titres = [f"page{i}" for i in range(CORE_BATCH_SIZE + 5)]

    pages, erreurs = extract_pages(
        titres, lang="fr", api_url="x", fetch_core=core, fetch_properties=_props_vides
    )

    assert [len(lot) for lot in appels] == [CORE_BATCH_SIZE, 5]
    assert len(pages) == CORE_BATCH_SIZE + 5
    assert erreurs == []


def test_extract_pages_saute_une_page_introuvable_sans_compter_comme_echec_reseau():
    def core(titles, api_url):
        return [
            {"title": t, "missing": True}
            if t == "disparue"
            else _core_ok([t], api_url)[0]
            for t in titles
        ]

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
            "step": "missing",
            "title": "disparue",
            "page_id": None,
            "message": "disparue",
        }
    ]


def test_extract_pages_ne_garde_jamais_le_page_id_d_une_erreur_d_assemblage():
    # Même avec un pageid présent dans la réponse, on ne le propage pas :
    # la page n'a pas été upsertée ce run, le page_id violerait la clé
    # étrangère de run_errors s'il ne correspond à aucune ligne existante.
    def core(titles, api_url):
        return [{"pageid": 42, "title": t, "ns": 0} for t in titles]

    pages, erreurs = extract_pages(
        ["abimee"],
        lang="fr",
        api_url="x",
        fetch_core=core,
        fetch_properties=_props_vides,
    )
    assert pages == []
    assert erreurs[0]["page_id"] is None


def test_extract_pages_distingue_le_step_page_absente_vs_structure_abimee():
    # "missing" signale une page confirmée absente (l'orchestrateur peut la
    # supprimer de `pages`), "assemble_page" une page présente mais mal
    # formée (ne jamais la supprimer) — voir la docstring d'extract_pages.
    def core(titles, api_url):
        return [
            {"title": "disparue", "missing": True},
            {"pageid": 42, "title": "abimee", "ns": 0},  # revisions absent
        ]

    pages, erreurs = extract_pages(
        ["disparue", "abimee"],
        lang="fr",
        api_url="x",
        fetch_core=core,
        fetch_properties=_props_vides,
    )

    assert pages == []
    steps = {e["title"]: e["step"] for e in erreurs}
    assert steps == {"disparue": "missing", "abimee": "assemble_page"}


def test_extract_pages_n_appelle_pas_fetch_properties_si_la_page_est_manquante():
    def core(titles, api_url):
        return [{"title": t, "missing": True} for t in titles]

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
    # Les échecs individuels (fetch_properties, un appel par page) restent
    # décomptés par page, contrairement aux lots groupés (fetch_core).
    def props(title, namespace, api_url):
        if title.startswith("echec"):
            raise requests.exceptions.ConnectionError("boom")
        return []

    titres = []
    for i in range(MAX_CONSECUTIVE_NETWORK_FAILURES * 2):
        titres.append(f"echec{i}")
        titres.append(f"succes{i}")

    pages, erreurs = extract_pages(
        titres,
        lang="fr",
        api_url="x",
        fetch_core=_core_ok,
        fetch_properties=props,
    )
    assert len(pages) == MAX_CONSECUTIVE_NETWORK_FAILURES * 2
    assert len(erreurs) == MAX_CONSECUTIVE_NETWORK_FAILURES * 2


def test_extract_pages_leve_apres_des_echecs_reseau_consecutifs():
    def props(title, namespace, api_url):
        raise requests.exceptions.ConnectionError("boom")

    titres = [f"echec{i}" for i in range(MAX_CONSECUTIVE_NETWORK_FAILURES)]

    with pytest.raises(TooManyNetworkFailures):
        extract_pages(
            titres,
            lang="fr",
            api_url="x",
            fetch_core=_core_ok,
            fetch_properties=props,
        )


def test_extract_pages_un_lot_core_rate_compte_pour_un_seul_echec():
    appels = []

    def core(titles, api_url):
        appels.append(list(titles))
        raise requests.exceptions.ConnectionError("boom")

    # Un lot raté par appel : (MAX_CONSECUTIVE_NETWORK_FAILURES - 1) lots
    # ratés ne doivent jamais déclencher l'arrêt, même si ça représente
    # bien plus de titres perdus que le seuil.
    nb_lots = MAX_CONSECUTIVE_NETWORK_FAILURES - 1
    titres = [f"page{i}" for i in range(CORE_BATCH_SIZE * nb_lots)]

    pages, erreurs = extract_pages(
        titres, lang="fr", api_url="x", fetch_core=core, fetch_properties=_props_vides
    )

    assert len(appels) == nb_lots
    assert pages == []
    assert len(erreurs) == len(titres)


def test_extract_pages_leve_apres_des_lots_core_rates_consecutifs():
    def core(titles, api_url):
        raise requests.exceptions.ConnectionError("boom")

    nb_titres = CORE_BATCH_SIZE * MAX_CONSECUTIVE_NETWORK_FAILURES
    titres = [f"page{i}" for i in range(nb_titres)]

    with pytest.raises(TooManyNetworkFailures):
        extract_pages(
            titres,
            lang="fr",
            api_url="x",
            fetch_core=core,
            fetch_properties=_props_vides,
        )
