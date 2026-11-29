"""Étude de projet remise après l'entretien guidé (demande du 29/11) : page imprimable (« Enregistrer en PDF »).

Construite par le code, jamais rédigée par le modèle : chaque élément vient d'un outil de Dalila, avec sa source
(organisme, lien, date) et ses avertissements. Ce que les sources ne disent pas est dit comme absent.
Sections selon les réponses : projet, organismes et avantages, accompagnement, terrains, démarches hors AFI.

Retours de Safouen du 29/11 (essai réel : jeune diplômé, pêche, idée) :
- l'accompagnement est cherché à part, une recherche par appui (pépinières, financement, plan d'affaires) ; une
  première entreprise au stade idée ou étude reçoit toujours la recherche « pépinière » (les sources en parlent) ;
- les extraits d'une même page source forment une seule carte, titrée par le nom du document ; les restes de
  navigation (« Lire la suite… ») sont retirés à l'affichage, le texte des sources n'est jamais réécrit ;
- les avertissements internes (ex. ancien code écarté) ne sont plus montrés à l'investisseur.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.db import get_engine
from app.processing.entretien import normaliser
from app.processing.registre import executer
from app.repositories import assistant as repo

log = logging.getLogger(__name__)
RAYON_KM = 50              # rayon appliqué pour « proche d'un équipement » ; écrit dans l'étude (règle 9 des consignes)
MAX_CARTES = 5             # cartes (pages sources) par section
MAX_EXTRAITS = 2           # extraits par carte
MIN_CARACTERES = 60        # un extrait plus court, une fois nettoyé, n'apporte rien (ex. « 06/01/2025 »)

# Recherches d'accompagnement : valeur du choix « accompagnement » -> texte cherché dans les sources, et mots qui
# doivent figurer dans l'extrait pour qu'il soit gardé (None : les plus proches suffisent).
RECHERCHES = {
    "hebergement": ("pépinière d'entreprises, hébergement et accompagnement de démarrage",
                    re.compile(r"p[ée]pini[èe]re|incubat|essaimage|h[ée]bergement", re.I)),
    "plan_affaires": ("étude de marché, plan d'affaires, validation de l'idée de projet", None),
    "financement": ("financement du projet, primes, crédit pour promoteur", None),
}
_LIGNE_NAV = re.compile(r"^\s*(lire la suite|toutes les actualit[ée]s|voir plus|en savoir plus|addtoany (begin|end))\W*$",
                        re.I)
_PHRASE_DIPLOME = re.compile(r"[^.;\n]*dipl[ôo]m[^.;\n]*", re.I)


@dataclass
class Element:
    titre: str
    texte: str | None = None                    # texte simple (terrains, démarches)
    url: str | None = None
    date: str | None = None
    organisme: str | None = None
    a_verifier: bool = False
    extraits: list[tuple[str | None, str]] = field(default_factory=list)   # (sous-titre, texte Markdown de la source)
    pour: str | None = None                     # appui recherché (libellé du choix de l'investisseur)
    diplome: str | None = None                  # phrase de la source qui parle des diplômés (citée telle quelle)


@dataclass
class Section:
    code: str                                   # organismes, accompagnement, terrains, demarches
    elements: list[Element] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)
    note: str | dict | None = None              # précision factuelle (critères appliqués)
    indisponible: bool = False


@dataclass
class Etude:
    langue: str
    projet: list[tuple[str, str | None]]        # (question, réponse) ; None : question de base sans réponse
    sections: list[Section]
    contacts: list[Element] = field(default_factory=list)    # organismes à contacter en premier (orientation)
    reponses: dict = field(default_factory=dict)              # réponses reconnues (valeurs des choix)


def _appel(nom: str, arguments: dict) -> dict | None:
    try:
        return executer(nom, arguments).model_dump(mode="json")
    except (ValidationError, SQLAlchemyError) as exc:
        log.warning("étude : %s indisponible (%s)", nom, type(exc).__name__)
        return None


def _avert(r: dict | None) -> list[str]:
    return list(dict.fromkeys(a["code"] for a in (r or {}).get("avertissements", [])))


def _libelle(d: dict, langue: str) -> str:
    return d.get(langue) or d["fr"]


def _reponse_lisible(q: dict, v, langue: str) -> str:
    vals = v if isinstance(v, list) else [v]
    par_valeur = {c["valeur"]: _libelle(c["libelles"], langue) for c in q["choix"]}
    texte = ", ".join(par_valeur.get(x, x) for x in vals)
    return f"{texte} {q['unite']}" if q.get("unite") and q["type"] == "nombre" else texte


def nettoyer(texte: str | None) -> str | None:
    """Extrait affichable : lignes de navigation retirées, coupure de début signalée ; None s'il ne reste rien d'utile.
    Le texte de la source n'est pas réécrit."""
    lignes = [l.rstrip() for l in (texte or "").splitlines() if not _LIGNE_NAV.match(l)]
    t = re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip()
    if len(re.sub(r"[*_|\-\s]", "", t)) < MIN_CARACTERES - 10 or len(t) < MIN_CARACTERES:
        return None
    if t[0].islower():                          # l'extrait commence au milieu d'une phrase
        t = "…" + t
    return t


def _sous_titre(intitule: str, document: str | None) -> str | None:
    """Intitulé d'un extrait, gardé s'il se lit comme un titre (pas une phrase coupée ni le nom du document)."""
    i = " ".join((intitule or "").split()).rstrip(" :")
    if not i or i.startswith("(") or len(i) > 110 or i == (document or "").strip():
        return None
    return i


def _cartes(incitations: list[dict], vus: set, filtre: re.Pattern | None = None, pour: str | None = None,
            diplome: str | None = None) -> list[Element]:
    """Une carte par page source (organisme + lien), extraits nettoyés et dédoublonnés."""
    cartes: dict[tuple, Element] = {}
    for i in incitations:
        cle = (i.get("intitule"), i.get("url"), (i.get("extrait") or "")[:80])
        if cle in vus:
            continue
        texte = nettoyer(i.get("extrait"))
        if texte is None or (filtre and not filtre.search(f"{i.get('intitule')} {texte} {i.get('document')}")):
            continue
        vus.add(cle)
        page = (i.get("organisme"), i.get("url") or i.get("document"))
        e = cartes.get(page)
        if e is None:
            e = cartes[page] = Element(titre=i.get("document") or i["intitule"], url=i.get("url"),
                                       date=i.get("date_source"), organisme=i.get("organisme"), pour=pour)
        if len(e.extraits) < MAX_EXTRAITS:
            e.extraits.append((_sous_titre(i["intitule"], i.get("document")), texte))
        m = _PHRASE_DIPLOME.search(texte) if diplome and not e.diplome else None
        if m:
            e.diplome = re.sub(r"^[\s\-*•]+|\*\*", "", m.group(0)).strip()[:300]
    return list(cartes.values())


def construire(brutes: dict[str, str], langue: str = "fr") -> Etude:
    with get_engine().connect() as c:
        questions = repo.questions_entretien(c)
    r, _refusees = normaliser(questions, brutes)
    par_code = {q["code"]: q for q in questions}
    # Réponses données, puis questions de base (posées à tous) restées sans réponse : « non précisé ».
    projet: list[tuple[str, str | None]] = []
    for q in sorted(questions, key=lambda q: q["priorite"]):
        if q["code"] in r:
            projet.append((_libelle(q["libelles"], langue), _reponse_lisible(q, r[q["code"]], langue)))
        elif not q["condition"]:
            projet.append((_libelle(q["libelles"], langue), None))
    sections: list[Section] = []

    secteur = r.get("secteur") if r.get("secteur") not in (None, "autre") else None
    nombre = lambda k: int(r[k]) if r.get(k) else None  # noqa: E731
    etranger = {"oui": True, "non": False}.get(r.get("investisseur_etranger"))
    if etranger is None and r.get("profil") == "groupe_etranger":
        etranger = True
    base = {k: v for k, v in {"activite": r.get("activite"), "secteur": secteur, "gouvernorat": r.get("gouvernorat"),
                              "investissement_dt": nombre("investissement_dt"),
                              "investisseur_etranger": etranger}.items() if v is not None}
    vus: set = set()
    contacts: dict[str, Element] = {}

    # Organismes et avantages
    question_av = "incitations et avantages" + (f" : {r['activite']}" if r.get("activite") else "")
    if r.get("export") in ("totalement", "en_partie"):
        question_av += ", régime d'entreprise exportatrice"
    av = _appel("avantages", base | {"question": question_av[:300], "limite": 8})
    org, acc = Section("organismes"), Section("accompagnement")
    if av is None:
        org.indisponible = True
    else:
        for o in av["donnees"].get("orientation", []):
            e = Element(titre=o["organisation"], texte=o["citation"], url=o.get("url"), date=o.get("date_source"),
                        organisme=o["organisation"])
            contacts.setdefault(o["organisation"], e)
            (acc if o["role"] == "accompagnement" else org).elements.append(e)   # pourquoi cet organisme (citation)
        org.elements = (org.elements + _cartes(av["donnees"].get("incitations", []), vus,
                                               diplome=r.get("diplome")))[:MAX_CARTES]
        org.avertissements = _avert(av)

    # Accompagnement : une recherche par appui demandé ; pépinières pour une première entreprise au stade idée/étude
    appuis = [a for a in r.get("accompagnement", []) if a in RECHERCHES]
    if r.get("profil") == "premiere_entreprise" and r.get("stade") in ("idee", "etude") and "hebergement" not in appuis:
        appuis.insert(0, "hebergement")
    libelles_appui = {c["valeur"]: _libelle(c["libelles"], langue)
                      for c in par_code.get("accompagnement", {}).get("choix", [])}
    for a in appuis:
        texte, filtre = RECHERCHES[a]
        res = _appel("avantages", {k: v for k, v in base.items() if k in ("secteur", "investisseur_etranger")}
                     | {"question": texte, "limite": 6})
        if res is None:
            acc.indisponible = True
            continue
        for o in res["donnees"].get("orientation", []):
            contacts.setdefault(o["organisation"], Element(titre=o["organisation"], url=o.get("url"),
                                                           organisme=o["organisation"]))
        acc.elements += _cartes(res["donnees"].get("incitations", []), vus, filtre, pour=libelles_appui.get(a),
                                diplome=r.get("diplome"))[:2]
        acc.avertissements += [x for x in _avert(res) if x not in acc.avertissements]
    acc.elements = acc.elements[:MAX_CARTES]
    sections.append(org)
    if acc.elements or appuis or r.get("accompagnement"):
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
    return Etude(langue=langue, projet=projet, sections=sections, contacts=list(contacts.values())[:3], reponses=r)
