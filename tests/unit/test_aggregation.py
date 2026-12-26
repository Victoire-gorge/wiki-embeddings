import uuid

from app.domain.aggregation import RawMatch, aggregate_candidates


def _uuid(n):
    # UUID déterministes et ordonnés par n, pour écrire des assertions
    # lisibles sur l'ordre attendu après normalisation.
    return uuid.UUID(int=n)


def test_aggregate_candidates_normalise_l_ordre_des_pages():
    matches = [
        RawMatch(page_a=12, unit_a=_uuid(1), page_b=5, unit_b=_uuid(2), score=0.9)
    ]

    candidats = aggregate_candidates(matches, seuil_candidat=0.5)

    assert len(candidats) == 1
    assert (candidats[0].page_a, candidats[0].page_b) == (5, 12)


def test_aggregate_candidates_prend_le_maximum_entre_plusieurs_unites():
    matches = [
        RawMatch(page_a=1, unit_a=_uuid(1), page_b=2, unit_b=_uuid(2), score=0.6),
        RawMatch(page_a=1, unit_a=_uuid(3), page_b=2, unit_b=_uuid(4), score=0.9),
    ]

    candidats = aggregate_candidates(matches, seuil_candidat=0.5)

    assert len(candidats) == 1
    assert candidats[0].score == 0.9
    assert len(candidats[0].evidence) == 2


def test_aggregate_candidates_fusionne_les_deux_sens_d_une_meme_paire_d_unites():
    # A cherche et trouve B (score 0.7) ; B cherche et trouve A (score 0.8)
    # — l'index approximatif ne rend pas forcément le même score.
    matches = [
        RawMatch(page_a=1, unit_a=_uuid(1), page_b=2, unit_b=_uuid(2), score=0.7),
        RawMatch(page_a=2, unit_a=_uuid(2), page_b=1, unit_b=_uuid(1), score=0.8),
    ]

    candidats = aggregate_candidates(matches, seuil_candidat=0.5)

    assert len(candidats) == 1
    assert len(candidats[0].evidence) == 1
    assert candidats[0].evidence[0].score == 0.8


def test_aggregate_candidates_normalise_l_ordre_des_unites_dans_une_preuve():
    matches = [
        RawMatch(page_a=1, unit_a=_uuid(9), page_b=2, unit_b=_uuid(3), score=0.7)
    ]

    candidats = aggregate_candidates(matches, seuil_candidat=0.5)

    preuve = candidats[0].evidence[0]
    assert (preuve.unit_a, preuve.unit_b) == (_uuid(3), _uuid(9))


def test_aggregate_candidates_exclut_les_paires_sous_le_seuil():
    matches = [
        RawMatch(page_a=1, unit_a=_uuid(1), page_b=2, unit_b=_uuid(2), score=0.4)
    ]

    candidats = aggregate_candidates(matches, seuil_candidat=0.5)

    assert candidats == []


def test_aggregate_candidates_distingue_deux_paires_de_pages_differentes():
    matches = [
        RawMatch(page_a=1, unit_a=_uuid(1), page_b=2, unit_b=_uuid(2), score=0.9),
        RawMatch(page_a=3, unit_a=_uuid(3), page_b=4, unit_b=_uuid(4), score=0.9),
    ]

    candidats = aggregate_candidates(matches, seuil_candidat=0.5)

    paires = {(c.page_a, c.page_b) for c in candidats}
    assert paires == {(1, 2), (3, 4)}


def test_aggregate_candidates_vide_pour_aucune_correspondance():
    assert aggregate_candidates([], seuil_candidat=0.5) == []
