"""Régimes d'incitation (en vigueur ou remplacés) et décisions de l'admin sur les passages (migration 0013).

Rien n'est écrit dans le code : les régimes, leurs motifs de reconnaissance, le remplacement et sa phrase source
viennent de `assistant.regimes_juridiques` ; les décisions de l'admin de `assistant.decisions_passages`.
- La phrase source d'un remplacement est vérifiée à chaque lecture dans la dernière version du document cité
  (`citation_verifiee`) : si elle a disparu, l'outil le signale au lieu d'affirmer le remplacement.
- Une décision est rattachée au texte du passage (empreinte des mots) : elle survit à un nouveau découpage ;
  un passage dont le texte change n'a plus de décision et redevient « à relire ».
"""
from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, text

log = logging.getLogger(__name__)


def empreinte(texte: str) -> str:
    """SHA-256 des mots du passage (espaces normalisés) : même texte = même empreinte, quel que soit le découpage."""
    return hashlib.sha256(" ".join((texte or "").split()).encode("utf-8")).hexdigest()


def _espaces(t: str | None) -> str:
    return " ".join((t or "").split())


@dataclass(frozen=True)
class Regime:
    id: int
    code: str
    intitule: str
    motif: re.Pattern
    en_vigueur: bool
    remplace_par_code: str | None
    remplace_par_intitule: str | None
    citation: str | None
    source_titre: str | None
    source_cle: str | None
    source_date: date | None
    citation_verifiee: bool          # la phrase figure dans la dernière version du document cité

    def reconnait(self, *textes: str | None) -> bool:
        return any(t and self.motif.search(t) for t in textes)


def regimes(conn: Connection) -> list[Regime]:
    lignes = conn.execute(text("""
        SELECT r.id, r.code, r.intitule, r.motif, r.en_vigueur, p.code AS remplace_par_code,
               p.intitule AS remplace_par_intitule, r.citation, r.source_cle, d.title AS source_titre,
               dv.retrieved_at AS source_date, dv.full_text AS source_texte
        FROM assistant.regimes_juridiques r
        LEFT JOIN assistant.regimes_juridiques p ON p.id = r.remplace_par
        LEFT JOIN assistant.documents d ON d.cle = r.source_cle AND d.actif
        LEFT JOIN LATERAL (SELECT v.retrieved_at, v.full_text FROM assistant.document_versions v WHERE v.document_id = d.id
                           ORDER BY v.retrieved_at DESC NULLS LAST, v.id DESC LIMIT 1) dv ON true
        ORDER BY r.id LIMIT 100""")).mappings().all()
    res = []
    for l in lignes:
        try:
            motif = re.compile(l["motif"], re.I)
        except re.error:                     # motif refusé à l'écriture par l'API ; ici, jamais de plantage
            log.warning("régime %s : motif invalide, ignoré", l["code"])
            continue
        verifiee = bool(l["citation"] and l["source_texte"] and _espaces(l["citation"]) in _espaces(l["source_texte"]))
        res.append(Regime(l["id"], l["code"], l["intitule"], motif, l["en_vigueur"], l["remplace_par_code"],
                          l["remplace_par_intitule"], l["citation"], l["source_titre"], l["source_cle"],
                          l["source_date"], verifiee))
    return res


def anciens(conn: Connection) -> list[Regime]:
    return [r for r in regimes(conn) if not r.en_vigueur]


def regime_du_texte(liste: list[Regime], *textes: str | None) -> Regime | None:
    """Premier régime remplacé reconnu dans ces textes (passage, titres, début de la page)."""
    return next((r for r in liste if not r.en_vigueur and r.reconnait(*textes)), None)


def decisions(conn: Connection, cles: list[tuple[int, str]]) -> dict[tuple[int, str], dict]:
    """Décisions actives de l'admin pour ces (document, empreinte)."""
    if not cles:
        return {}
    lignes = conn.execute(text("""
        SELECT dp.document_id, dp.empreinte, dp.decision, r.code AS regime, dp.remplace_par_document,
               d.title AS remplace_par_titre, so.url AS remplace_par_url, dp.decide_par, dp.decide_le
        FROM assistant.decisions_passages dp
        LEFT JOIN assistant.regimes_juridiques r ON r.id = dp.regime_id
        LEFT JOIN assistant.documents d ON d.id = dp.remplace_par_document
        LEFT JOIN assistant.sources so ON so.id = d.source_id
        WHERE dp.actif AND (dp.document_id, dp.empreinte) IN
              (SELECT * FROM unnest(CAST(:docs AS bigint[]), CAST(:emps AS text[])))
        LIMIT 500"""), {"docs": [c[0] for c in cles], "emps": [c[1] for c in cles]}).mappings().all()
    return {(l["document_id"], l["empreinte"]): dict(l) for l in lignes}
