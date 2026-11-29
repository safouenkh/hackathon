"""Module 2 — Candidate Generator : propositions de synonymes et de connaissances, avec leurs preuves.

- Synonyme : une expression non comprise, rattachée au MÊME concept par au moins `conversations_min` conversations
  distinctes de `personnes_min` personnes (reformulation réussie dans chacune). Jamais un nouveau concept.
- Connaissance : un groupe de questions sans réponse (mêmes seuils) rattaché au passage officiel le plus proche
  (cosinus ≥ connaissance_similarite_min) parmi les documents que lisent `avantages` et `connaissances_afi`.
  Le texte d'un investisseur n'est jamais repris comme connaissance : seul le lien question -> passage est proposé.
Les preuves gardent des comptes et des identifiants de conversations, jamais de texte.
Un candidat déjà connu (quel que soit son statut : publié, rejeté, annulé, bloqué) n'est pas reproposé.
"""
from __future__ import annotations

import json

from sqlalchemy import Connection, text

from app.apprentissage.detecteur import Detection, Occurrence, compter
from app.processing.reference import normaliser


def _preuves(occ: list[Occurrence], **extra) -> dict:
    conv, pers = compter(occ)
    return {"conversations": conv, "personnes": pers, "signaux": len(occ),
            "conversation_ids": sorted({o.conversation_id for o in occ})[:10]} | extra


def _inserer(c: Connection, type_: str, cle: str, expression: str, cible: dict, preuves: dict) -> int | None:
    return c.execute(text(
        "INSERT INTO assistant.apprentissage_candidats (type, cle, expression, cible, preuves) "
        "VALUES (:t, :k, :e, CAST(:c AS jsonb), CAST(:p AS jsonb)) ON CONFLICT (type, cle, cible) DO NOTHING RETURNING id"),
        {"t": type_, "k": cle[:200], "e": expression[:300], "c": json.dumps(cible, ensure_ascii=False),
         "p": json.dumps(preuves, ensure_ascii=False)}).scalar()


def generer(c: Connection, d: Detection, p: dict[str, float], chercher_passage=None) -> list[int]:
    """Nouveaux candidats (statut « propose »). `chercher_passage(question) -> (passage_id, document_id, score)`."""
    cmin, pmin = int(p["conversations_min"]), int(p["personnes_min"])
    nouveaux: list[int] = []
    for g in d.vocabulaire:
        for concept, occ in g.par_concept().items():
            conv, pers = compter(occ)
            if conv >= cmin and pers >= pmin:
                i = _inserer(c, "synonyme", g.cle, g.expression, {"famille": g.famille, "code": concept},
                             _preuves(occ, sans_reformulation=len(g.occurrences) - len(occ)))
                if i:
                    nouveaux.append(i)
    if chercher_passage is not None:
        for g in d.besoins:
            conv, pers = compter(g.occurrences)
            if conv < cmin or pers < pmin:
                continue
            trouve = chercher_passage(g.expression)
            if trouve is None:
                continue                              # reste un besoin non couvert, pour l'agent AFI
            passage_id, document_id, score = trouve
            i = _inserer(c, "connaissance", normaliser(g.expression), g.expression,
                         {"passage_id": passage_id, "document_id": document_id},
                         _preuves(g.occurrences, similarite=round(score, 3)))
            if i:
                nouveaux.append(i)
    return nouveaux
