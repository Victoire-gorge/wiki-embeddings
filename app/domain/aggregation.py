"""Agrégation des correspondances d'unités en candidats de doublon par page
(étape 7 du pipeline) — transformation pure.

Deux normalisations indépendantes : la paire de **pages** (pour regrouper
les correspondances d'un même candidat — `CHECK (page_a < page_b)` en
base) et la paire d'**unités** au sein d'une preuve (pour fusionner les
deux sens de recherche d'une même paire — `CHECK (unit_a < unit_b)` en
base). Une page ne matche jamais avec elle-même : l'étape 6 l'exclut déjà
(`build_neighbor_filter`), cette fonction suppose que ses entrées
respectent déjà cette règle, elle ne la revérifie pas.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class RawMatch:
    """Une correspondance brute entre deux unités, telle que rendue par une
    recherche de voisins (étape 6, `search_neighbors`).

    `page_a`/`unit_a` désignent l'unité qui a cherché, `page_b`/`unit_b`
    celle trouvée — dans cet ordre de découverte, pas par ordre d'UUID.
    Les deux unités d'une page qui en cherche une autre donnent deux
    `RawMatch` (A trouve B, B trouve A) : l'index étant approximatif, les
    deux sens ne rendent pas forcément le même score, parfois pas le même
    résultat du tout (CLAUDE.md, « Paires symétriques »).
    """

    page_a: int
    unit_a: uuid.UUID
    page_b: int
    unit_b: uuid.UUID
    score: float


@dataclass(frozen=True)
class UnitEvidence:
    """Une preuve au niveau unité pour un candidat de doublon — `unit_a` et
    `unit_b` déjà normalisés (`unit_a < unit_b`)."""

    unit_a: uuid.UUID
    unit_b: uuid.UUID
    score: float


@dataclass(frozen=True)
class PageCandidate:
    """Un candidat de doublon entre deux pages — `page_a` et `page_b` déjà
    normalisés (`page_a < page_b`). `score` est le **maximum** des scores
    de `evidence` (CLAUDE.md : la moyenne noierait le cas d'inclusion, qui
    est le doublon le plus fréquent sur un wiki)."""

    page_a: int
    page_b: int
    score: float
    evidence: list[UnitEvidence]


def _normalise(x, y):
    return (x, y) if x < y else (y, x)


def aggregate_candidates(
    matches: list[RawMatch], seuil_candidat: float
) -> list[PageCandidate]:
    """Regroupe des correspondances brutes d'unités en candidats de doublon
    par page.

    Les deux sens d'une même paire d'unités (A trouve B, B trouve A) sont
    fusionnés en une seule preuve, en gardant le score le plus haut des
    deux — l'approximation de l'index ne doit pas faire perdre un signal
    trouvé dans un seul sens.

    Parameters
    ----------
    matches : list[RawMatch]
        Correspondances brutes, une par résultat de recherche de voisins
        (étape 6), non normalisées.
    seuil_candidat : float
        Score de page minimal pour qu'une paire soit retenue (CLAUDE.md,
        « Calibration » — pas de valeur par défaut, elle n'est pas encore
        établie par mesure).

    Returns
    -------
    list[PageCandidate]
        Un candidat par paire de pages dont le score dépasse le seuil,
        avec le détail des unités qui le justifient.
    """
    preuves_par_page: dict[
        tuple[int, int], dict[tuple[uuid.UUID, uuid.UUID], float]
    ] = {}

    for match in matches:
        page_a, page_b = _normalise(match.page_a, match.page_b)
        unit_a, unit_b = _normalise(match.unit_a, match.unit_b)

        preuves = preuves_par_page.setdefault((page_a, page_b), {})
        cle = (unit_a, unit_b)
        preuves[cle] = max(preuves.get(cle, match.score), match.score)

    candidats = []
    for (page_a, page_b), preuves in preuves_par_page.items():
        score_page = max(preuves.values())
        if score_page < seuil_candidat:
            continue
        evidence = [
            UnitEvidence(unit_a=unit_a, unit_b=unit_b, score=score)
            for (unit_a, unit_b), score in preuves.items()
        ]
        candidats.append(
            PageCandidate(
                page_a=page_a, page_b=page_b, score=score_page, evidence=evidence
            )
        )
    return candidats
