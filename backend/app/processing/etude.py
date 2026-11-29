"""Étude de projet remise après l'entretien guidé (demande du 29/11) : page imprimable (« Enregistrer en PDF »).

Construite par le code, jamais rédigée par le modèle : chaque élément vient d'un outil de Dalila, avec sa source
(organisme, lien, date) et ses avertissements. Ce que les sources ne disent pas est dit comme absent.
Sections selon les réponses : projet, organismes et avantages, accompagnement, terrains, démarches hors AFI.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.db import get_engine
from app.processing.entretien import normaliser
from app.processing.registre import executer
from app.repositories import assistant as repo

log = logging.getLogger(__name__)
RAYON_KM = 50              # rayon appliqué pour « proche d'un équipement » ; écrit dans l'étude (règle 9 des consignes)
MAX_ELEMENTS = 6


@dataclass
class Element:
    titre: str
    texte: str | None = None
    url: str | None = None
    date: str | None = None
    organisme: str | None = None
    a_verifier: bool = False


@dataclass
class Section:
    code: str                                   # projet, organismes, accompagnement, terrains, demarches
    elements: list[Element] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)
    note: str | None = None                     # précision factuelle (critères appliqués)
    indisponible: bool = False


@dataclass
class Etude:
    langue: str
    projet: list[tuple[str, str]]              # (question, réponse) dans la langue de l'étude
    sections: list[Section]


def _appel(nom: str, arguments: dict) -> dict | None:
    try:
        return executer(nom, arguments).model_dump(mode="json")
    except (ValidationError, SQLAlchemyError) as exc:
        log.warning("étude : %s indisponible (%s)", nom, type(exc).__name__)
        return None


def _avert(r: dict | None) -> list[str]:
    return list(dict.fromkeys(a["code"] for a in (r or {}).get("avertissements", [])))


def _libelle(q: dict, langue: str) -> str:
    return q["libelles"].get(langue) or q["libelles"]["fr"]


def _reponse_lisible(q: dict, v, langue: str) -> str:
    vals = v if isinstance(v, list) else [v]
    par_valeur = {c["valeur"]: c["libelles"].get(langue) or c["libelles"]["fr"] for c in q["choix"]}
    texte = ", ".join(par_valeur.get(x, x) for x in vals)
    return f"{texte} {q['unite']}" if q.get("unite") and q["type"] == "nombre" else texte


def construire(brutes: dict[str, str], langue: str = "fr") -> Etude:
    with get_engine().connect() as c:
        questions = repo.questions_entretien(c)
    r, _refusees = normaliser(questions, brutes)
    par_code = {q["code"]: q for q in questions}
    projet = [(_libelle(par_code[k], langue), _reponse_lisible(par_code[k], v, langue))
              for k, v in sorted(r.items(), key=lambda kv: par_code[kv[0]]["priorite"])]
    sections: list[Section] = []

    secteur = r.get("secteur") if r.get("secteur") not in (None, "autre") else None
    nombre = lambda k: int(r[k]) if r.get(k) else None  # noqa: E731
    etranger = {"oui": True, "non": False}.get(r.get("investisseur_etranger"))
    besoins = [{"plan_affaires": "étude de marché et plan d'affaires", "financement": "financement",
                "hebergement": "pépinière d'entreprises, hébergement de démarrage",
                "demarches": "démarches administratives", "terrain": "terrain industriel"}.get(x, x)
               for x in r.get("accompagnement", [])]
    if r.get("export") in ("totalement", "en_partie"):
        besoins.append("régime d'entreprise exportatrice")

    # Organismes et avantages (avec l'accompagnement demandé)
    av = _appel("avantages", {k: v for k, v in {
        "activite": r.get("activite"), "secteur": secteur, "gouvernorat": r.get("gouvernorat"),
        "investissement_dt": nombre("investissement_dt"), "investisseur_etranger": etranger,
        "question": ("accompagnement et avantages : " + ", ".join(besoins))[:300] if besoins else None,
        "limite": 8}.items() if v is not None})
    org, acc = Section("organismes"), Section("accompagnement")
    if av is None:
        org.indisponible = True
    else:
        d = av["donnees"]
        for o in d.get("orientation", []):
            (acc if o["role"] == "accompagnement" else org).elements.append(Element(
                titre=o["organisation"], texte=o["citation"], url=o.get("url"), date=o.get("date_source"),
                organisme=o["organisation"]))
        vus = set()
        for i in d.get("incitations", []):
            cle = (i["intitule"], i.get("url"))
            if cle in vus:
                continue
            vus.add(cle)
            (acc if "pépini" in (i["intitule"] + (i.get("extrait") or "")).lower() else org).elements.append(Element(
                titre=i["intitule"], texte=i.get("extrait"), url=i.get("url"), date=i.get("date_source"),
                organisme=i.get("organisme")))
        org.avertissements = _avert(av)
    org.elements, acc.elements = org.elements[:MAX_ELEMENTS], acc.elements[:MAX_ELEMENTS]
    sections.append(org)
    if acc.elements or r.get("accompagnement") or r.get("stade") in ("idee", "etude"):
        if not acc.elements:
            acc.note = "aucune_source"
        sections.append(acc)

    # Terrains
    if r.get("besoin_terrain") == "oui":
        t = Section("terrains")
        criteres = {k: v for k, v in {"gouvernorat": r.get("gouvernorat"), "surface_min_m2": nombre("surface_m2"),
                                      "budget_max_dt": nombre("budget_terrain_dt"), "activite": r.get("activite"),
                                      "limite": 5}.items() if v is not None}
        proches = [p for p in r.get("proximite", []) if p != "aucun"]
        if proches:
            criteres |= {"pres_de": proches[0], "distance_max_km": RAYON_KM, "tri": "distance_equipement"}
        lots = _appel("chercher_lots", criteres)
        if lots is None:
            t.indisponible = True
        else:
            for l in lots["donnees"]["lots"]:
                details = [f"{l['surface_m2']} m²" if l.get("surface_m2") is not None else None,
                           f"{l['prix_indicatif_dt_m2']} Dt/m²" if l.get("prix_indicatif_dt_m2") is not None else None,
                           f"{l['prix_total_indicatif_dt']} DT" if l.get("prix_total_indicatif_dt") is not None else None,
                           f"{l['distance_equipement_km']} km : {l.get('equipement_nom') or proches[0]}"
                           if l.get("distance_equipement_km") is not None else None]
                t.elements.append(Element(titre=f"Lot {l.get('numero') or '?'} — {l.get('zone_nom') or '?'}",
                                          texte=" · ".join(x for x in details if x), organisme=l["statut"]))
            t.avertissements = _avert(lots)
            t.note = {"criteres": criteres, "total": lots["donnees"]["total_correspondants"],
                      "rayon_km": RAYON_KM if proches else None}
        sections.append(t)

    # Démarches hors AFI
    demandes = []
    if r.get("rejets") == "oui":
        demandes.append("étude d'impact sur l'environnement et raccordement à l'assainissement")
    if r.get("export") in ("totalement", "en_partie"):
        demandes.append("exportation")
    if "demarches" in r.get("accompagnement", []):
        demandes.append("création et autorisations de l'activité")
    if demandes:
        dm = Section("demarches")
        for besoin in demandes:
            res = _appel("demarches_administratives", {"besoin": besoin, "activite": r.get("activite"), "limite": 2})
            if res is None:
                dm.indisponible = True
                continue
            for f in res["donnees"]["fiches"]:
                dm.elements.append(Element(titre=f["titre"], texte=", ".join(f.get("organismes", [])) or None,
                                           url=f.get("url"), date=f.get("date_source"), a_verifier=True))
            dm.avertissements += [a for a in _avert(res) if a not in dm.avertissements]
        sections.append(dm)
    return Etude(langue=langue, projet=projet, sections=sections)
