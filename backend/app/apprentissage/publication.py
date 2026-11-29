"""Modules 4, 5, 6 — Publisher, Learning Log, Rollback.

- Publier : synonyme -> assistant.apprentissage_synonymes (lu par l'ontologie, en plus du fichier Turtle ; Fuseki
  n'est pas déployé) ; connaissance -> point Qdrant « appris » qui renvoie au passage officiel.
- Journal : chaque publication, rejet, annulation, blocage, avec sa raison (table en ajout seul).
- Annuler (agent AFI, après coup) : synonyme désactivé, point Qdrant retiré ; « bloquer » empêche aussi que la même
  proposition revienne. Le cache des synonymes est vidé : l'effet est immédiat dans ce processus.
"""
from __future__ import annotations

import json
import uuid

from sqlalchemy import Connection, text

from app.processing.reference import normaliser

AUTOMATIQUE = "automatique"
_ESPACE_POINTS = uuid.UUID("5f0c1d2e-7a3b-4c8d-9e10-a11b12c13d14")   # identifiants stables des points appris


class AnnulationImpossible(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def journaliser(c: Connection, candidat_id: int, action: str, raison: str, par: str, detail: dict | None = None) -> None:
    c.execute(text(
        "INSERT INTO assistant.apprentissage_journal (candidat_id, action, raison, par, detail) "
        "VALUES (:i, :a, :r, :p, CAST(:d AS jsonb))"),
        {"i": candidat_id, "a": action, "r": raison[:500], "p": par[:100],
         "d": json.dumps(detail or {}, ensure_ascii=False, default=str)})


def _decider(c: Connection, candidat_id: int, statut: str, raison: str | None, par: str, controles: dict | None = None,
             qdrant_point: str | None = None) -> None:
    c.execute(text(
        "UPDATE assistant.apprentissage_candidats SET statut = :s, raison = :r, decide_le = now(), decide_par = :p, "
        "controles = COALESCE(CAST(:c AS jsonb), controles), qdrant_point = COALESCE(:q, qdrant_point) WHERE id = :i"),
        {"s": statut, "r": raison[:500] if raison else None, "p": par[:100], "i": candidat_id, "q": qdrant_point,
         "c": json.dumps(controles, ensure_ascii=False) if controles is not None else None})


def rejeter(c: Connection, cand: dict, raison: str, controles: dict) -> None:
    _decider(c, cand["id"], "rejete", raison, AUTOMATIQUE, controles)
    journaliser(c, cand["id"], "rejet", raison, AUTOMATIQUE, {"controles": controles})


def point_appris(candidat_id: int) -> str:
    return str(uuid.uuid5(_ESPACE_POINTS, f"candidat-{candidat_id}"))


def publier(c: Connection, cand: dict, controles: dict, qdrant=None) -> None:
    """Publie un candidat validé. `qdrant` : (client, encodeur, collection) pour une connaissance."""
    from app.semantique.ontologie import vider_cache_appris

    point = None
    if cand["type"] == "synonyme":
        c.execute(text(
            "INSERT INTO assistant.apprentissage_synonymes (candidat_id, famille, code, libelle) VALUES (:i, :f, :c, :l)"),
            {"i": cand["id"], "f": cand["cible"]["famille"], "c": cand["cible"]["code"],
             "l": normaliser(cand["expression"])})
    else:
        from app.semantique import passages
        client, enc, collection = qdrant
        point = point_appris(cand["id"])
        passages.publier_point_appris(client, enc, collection, point, cand["expression"],
                                      cand["cible"]["passage_id"], cand["id"])
    raison = "tous les contrôles automatiques sont passés"
    _decider(c, cand["id"], "publie", raison, AUTOMATIQUE, controles, point)
    journaliser(c, cand["id"], "publication", raison, AUTOMATIQUE,
                {"controles": controles, "cible": cand["cible"], "qdrant_point": point})
    vider_cache_appris()


def annuler(c: Connection, candidat_id: int, compte: str, raison: str, bloquer: bool = False, qdrant=None) -> dict:
    """Annulation a posteriori par l'agent AFI (ou blocage d'une proposition non publiée)."""
    from app.semantique.ontologie import vider_cache_appris

    cand = c.execute(text("SELECT id, type, statut, qdrant_point FROM assistant.apprentissage_candidats "
                          "WHERE id = :i FOR UPDATE"), {"i": candidat_id}).mappings().first()
    if cand is None:
        raise AnnulationImpossible("candidat_introuvable")
    if cand["statut"] == "publie":
        if cand["type"] == "synonyme":
            c.execute(text("UPDATE assistant.apprentissage_synonymes SET actif = false, annule_le = now() "
                           "WHERE candidat_id = :i AND actif"), {"i": candidat_id})
        elif cand["qdrant_point"]:
            from app.semantique import passages
            client, _enc, collection = qdrant
            passages.retirer_point(client, collection, cand["qdrant_point"])
    elif not bloquer or cand["statut"] in ("bloque",):
        raise AnnulationImpossible("rien_a_annuler")
    statut, action = ("bloque", "blocage") if bloquer else ("annule", "annulation")
    _decider(c, candidat_id, statut, raison, compte)
    journaliser(c, candidat_id, action, raison, compte, {"statut_precedent": cand["statut"]})
    vider_cache_appris()
    return {"id": candidat_id, "statut": statut}
