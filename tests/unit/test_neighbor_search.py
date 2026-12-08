from qdrant_client.http.models import FieldCondition, MatchValue

from app.domain.neighbor_search import build_neighbor_filter


def test_build_neighbor_filter_exclut_toujours_la_page():
    filtre = build_neighbor_filter(exclude_page_id=7)
    assert filtre.must_not == [FieldCondition(key="page_id", match=MatchValue(value=7))]
    assert filtre.must is None


def test_build_neighbor_filter_ajoute_lang_si_fourni():
    filtre = build_neighbor_filter(exclude_page_id=7, lang="fr")
    assert filtre.must == [FieldCondition(key="lang", match=MatchValue(value="fr"))]


def test_build_neighbor_filter_sans_lang_ne_filtre_pas_la_langue():
    filtre = build_neighbor_filter(exclude_page_id=7, lang=None)
    assert filtre.must is None
