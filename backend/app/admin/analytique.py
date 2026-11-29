"""Tableau de bord métier de l'espace admin (29/11/2026) : ce que cherchent les investisseurs et ce qui aboutit.

Calcul sans base (les lectures sont dans app.repositories.admin). Règles :
- on compte des CONVERSATIONS, pas des appels : une recherche affinée trois fois compte une fois ;
- les réponses de l'entretien sont normalisées par la même logique que l'outil (valeur ou libellé, toute langue ;
  une réponse non reconnue est écartée, jamais devinée) ; les libellés viennent de la base ;
- pour la surface, le budget, le coût du projet et les emplois, la dernière valeur dite dans la conversation compte ;
- filtres : ils portent sur ce que la conversation a exprimé pendant la période (ET entre les filtres) ; un graphique
  ignore le filtre de sa propre dimension, pour pouvoir en changer ;
- un formulaire envoyé n'est relié à aucune conversation : il ne peut être filtré que par service et par gouvernorat
  (d'après ses lots) ; avec tout autre filtre il n'est pas compté (None), jamais deviné ;
- seuls des totaux sortent : aucun nom, contact ni contenu de formulaire ;
- une comparaison avec la période précédente n'est donnée que si cette période est entière ET encore conservée.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.processing import entretien
from app.processing.reference import GOUVERNORATS, gouv_id_depuis_nom

FUSEAU = ZoneInfo("Africa/Tunis")            # les jours du calendrier sont ceux de l'AFI
DUREE_MAX_JOURS = 366
OUTILS_LUS = ("chercher_lots", "lots_proches", "entretien", "demarche", "preparer_demande")
FILTRES_DES_FORMULAIRES = {"gouvernorat", "service"}

# Tranches d'AFFICHAGE du tableau de bord (aucun seuil juridique ni règle métier) : bornes hautes exclues.
TRANCHES: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {
    "surface_m2": ((1_000, 3_000, 10_000),
                   ("moins de 1 000 m²", "1 000 à 2 999 m²", "3 000 à 9 999 m²", "10 000 m² et plus")),
    "budget_terrain_dt": ((50_000, 200_000, 1_000_000),
                          ("moins de 50 000 DT", "50 000 à 199 999 DT", "200 000 à 999 999 DT", "1 000 000 DT et plus")),
    "investissement_dt": ((100_000, 500_000, 2_000_000),
                          ("moins de 100 000 DT", "100 000 à 499 999 DT", "500 000 à 1 999 999 DT",
                           "2 000 000 DT et plus")),
    "emplois": ((10, 50, 200), ("1 à 9", "10 à 49", "50 à 199", "200 et plus")),
}
INDICATEURS = (("recherches", "Recherches de terrain"), ("projets", "Projets décrits"),
               ("preparations", "Démarches lancées"), ("formulaires", "Formulaires reçus"))
# Noms courts des filtres (texte d'écran) ; une question absente d'ici garde son libellé de la banque.
NOMS_FILTRES = {"gouvernorat": "Gouvernorat", "secteur": "Secteur", "service": "Service", "surface_m2": "Surface",
                "budget_terrain_dt": "Budget terrain", "proximite": "À proximité", "profil": "Profil",
                "stade": "Stade du projet", "accompagnement": "Appui recherché", "diplome": "Diplômé",
                "besoin_terrain": "Besoin d'un terrain", "investisseur_etranger": "Investisseur étranger",
                "export": "Export", "rejets": "Rejets", "activite": "Activité", "investissement_dt": "Coût du projet",
                "emplois": "Emplois prévus", "origine": "Investisseur"}
PRINCIPAUX = ("gouvernorat", "secteur", "origine", "service")
# Investisseur tunisien ou étranger : seulement ce que la personne a DIT dans l'entretien (« l'investisseur est-il
# étranger ? », ou le profil « groupe ou investisseur étranger »). Rien n'est déduit de la langue ni du pays.
ORIGINES = (("tunisien", "Tunisien"), ("etranger", "Étranger"))


def _origine(reponses: dict) -> str | None:
    if reponses.get("investisseur_etranger") in ("oui", "non"):
        return "etranger" if reponses["investisseur_etranger"] == "oui" else "tunisien"
    return "etranger" if reponses.get("profil") == "groupe_etranger" else None


def tranche(cle: str, n: int) -> int:
    return sum(n >= s for s in TRANCHES[cle][0])


def periode(du: date, au: date) -> tuple[datetime, datetime, datetime]:
    """(début, fin exclue, début de la période précédente de même durée) ; jours entiers à l'heure de Tunis."""
    debut = datetime.combine(du, time(), FUSEAU)
    fin = datetime.combine(au + timedelta(days=1), time(), FUSEAU)
    return debut, fin, datetime.combine(du - timedelta(days=(au - du).days + 1), time(), FUSEAU)


def codes_filtres(questions: list[dict]) -> set[str]:
    return ({"gouvernorat", "service", "proximite", "activite", "origine"} | set(TRANCHES)
            | {q["code"] for q in questions if q["type"] in ("choix", "choix_multiple")})


def _entier(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    try:
        n = int(float(str(v).replace(" ", "").replace(",", ".")))
    except (ValueError, OverflowError):
        return None
    return n if 0 < n < 10**15 else None


def _gouvernorat(v: Any) -> str | None:
    gid = gouv_id_depuis_nom(v) if isinstance(v, str) else None
    return GOUVERNORATS.get(gid) if gid is not None else None


def _lire_conversations(appels: list[dict], questions: list[dict]) -> list[dict]:
    """Une entrée par conversation : premier moment de chaque indicateur et attributs filtrables.
    `appels` : dans l'ordre du temps."""
    vues: dict[str, dict] = {}
    for a in appels:
        c = vues.setdefault(a["conversation"], {"premiers": {}, "gouvernorats": set(), "proximites": set(),
                                                "reponses": {}, "valeurs": {}, "consultes": set(), "prepares": set()})
        outil, args, quand = a["outil"], a.get("arguments") or {}, a["cree_le"]
        if not isinstance(args, dict):
            continue
        if outil in ("chercher_lots", "lots_proches"):
            c["premiers"].setdefault("recherches", quand)
            if (g := _gouvernorat(args.get("gouvernorat"))):
                c["gouvernorats"].add(g)
            proche = args.get("pres_de") if outil == "chercher_lots" else args.get("type")
            if isinstance(proche, str) and proche:
                c["proximites"].add(proche)
            for cle, source in (("surface_m2", args.get("surface_min_m2") or args.get("surface_max_m2")),
                                ("budget_terrain_dt", args.get("budget_max_dt"))):
                if (n := _entier(source)) is not None:
                    c["valeurs"][cle] = n
        elif outil == "entretien":
            brutes = args.get("reponses")
            if not isinstance(brutes, dict):
                continue
            lues, _ = entretien.normaliser(questions, {k: str(v) for k, v in brutes.items()})
            if not lues:
                continue
            c["premiers"].setdefault("projets", quand)
            c["reponses"].update(lues)
            if "gouvernorat" in lues:
                c["gouvernorats"].add(lues["gouvernorat"])
            c["proximites"].update(v for v in lues.get("proximite", []) if v != "aucun")
            for cle in TRANCHES:
                if (n := _entier(lues.get(cle))) is not None:
                    c["valeurs"][cle] = n
        elif outil in ("demarche", "preparer_demande") and isinstance(args.get("service"), str):
            if outil == "preparer_demande":
                c["premiers"].setdefault("preparations", quand)
                c["prepares"].add(args["service"])
            else:
                c["consultes"].add(args["service"])
    for c in vues.values():
        a = {"gouvernorat": c["gouvernorats"], "proximite": c["proximites"],
             "service": c["consultes"] | c["prepares"]}
        for code, v in c["reponses"].items():
            if code == "activite":
                a["activite"] = {v.casefold()}
            elif code not in TRANCHES and code not in ("gouvernorat", "proximite"):
                a[code] = set(v) if isinstance(v, list) else {v}
        if (o := _origine(c["reponses"])):
            a["origine"] = {o}
        for cle, n in c["valeurs"].items():
            a[cle] = {str(tranche(cle, n))}                                   # rang de la tranche
        c["attributs"] = a
    return list(vues.values())


def _correspond(c: dict, filtres: dict[str, str], sauf: str | None = None) -> bool:
    return all(v in c["attributs"].get(k, ()) for k, v in filtres.items() if k != sauf)


def _retenues(convs: list[dict], filtres: dict[str, str], sauf: str | None = None) -> list[dict]:
    return [c for c in convs if _correspond(c, filtres, sauf)]


def _comptes(convs: list[dict], code: str) -> Counter:
    return Counter(v for c in convs for v in c["attributs"].get(code, ()))


def _formulaires(demandes: list[dict], filtres: dict[str, str], lot_gouvernorat: dict[int, str],
                 sauf: str | None = None) -> list[dict] | None:
    """Formulaires qui passent les filtres, ou None si un filtre ne peut pas s'appliquer à un formulaire."""
    actifs = {k: v for k, v in filtres.items() if k != sauf}
    if set(actifs) - FILTRES_DES_FORMULAIRES:
        return None
    return [d for d in demandes
            if ("service" not in actifs or d["service"] == actifs["service"])
            and ("gouvernorat" not in actifs
                 or actifs["gouvernorat"] in {lot_gouvernorat.get(l) for l in d.get("lot_ids") or []})]


def _points(du: date, au: date, maintenant: datetime) -> tuple[str, list[str]]:
    """Graduation de la courbe : à l'heure sur un ou deux jours (jamais d'heures à venir), sinon au jour."""
    if (au - du).days > 1:
        return "jour", [(du + timedelta(days=i)).isoformat() for i in range((au - du).days + 1)]
    debut, fin, _ = periode(du, au)
    dernier = min(fin - timedelta(hours=1), maintenant.astimezone(FUSEAU))
    heures = []
    t = debut
    while t <= dernier:
        heures.append(t.strftime("%Y-%m-%dT%H:00"))
        t += timedelta(hours=1)
    return "heure", heures


def _cle_point(quand: datetime, grain: str) -> str:
    local = quand.astimezone(FUSEAU)
    return local.strftime("%Y-%m-%dT%H:00") if grain == "heure" else local.date().isoformat()


def _series(convs: list[dict], formulaires: list[dict] | None, grain: str) -> dict[str, Counter | None]:
    s: dict[str, Counter | None] = {cle: Counter() for cle, _ in INDICATEURS}
    for c in convs:
        for cle, quand in c["premiers"].items():
            s[cle][_cle_point(quand, grain)] += 1
    s["formulaires"] = None if formulaires is None else Counter(_cle_point(d["envoyee_le"], grain) for d in formulaires)
    return s


def _filtres_proposes(convs: list[dict], filtres: dict[str, str], services: list[dict],
                      questions: list[dict]) -> list[dict]:
    """Pour chaque filtre : ses valeurs et le nombre de conversations (selon les AUTRES filtres)."""
    par_code = {q["code"]: q for q in questions}
    libelles_choix = {code: {x["valeur"]: x["libelles"].get("fr") or x["valeur"] for x in q["choix"]}
                      for code, q in par_code.items() if q["type"] in ("choix", "choix_multiple")}
    ecriture: dict[str, str] = {}
    for c in convs:
        if (v := c["reponses"].get("activite")):
            ecriture.setdefault(v.casefold(), v)
    autres_questions = [q["code"] for q in sorted(questions, key=lambda q: q["priorite"])
                        if q["code"] in libelles_choix
                        and q["code"] not in ("secteur", "proximite", "investisseur_etranger")]   # -> « origine »
    ordre = [*PRINCIPAUX, "surface_m2", "budget_terrain_dt", "proximite", *autres_questions, "activite",
             "investissement_dt", "emplois"]
    sortie = []
    for code in ordre:
        comptes = _comptes(_retenues(convs, filtres, sauf=code), code)
        if code == "service":
            options = [(s["code"], s["nom"]) for s in services]
        elif code == "origine":
            options = list(ORIGINES)
        elif code in TRANCHES:
            options = [(str(i), l) for i, l in enumerate(TRANCHES[code][1])]
        elif code in ("gouvernorat", "activite", "proximite"):
            noms = libelles_choix.get("proximite", {})
            presentes = sorted(set(comptes) | ({filtres[code]} if code in filtres else set()),
                               key=lambda v: (-comptes[v], v))[:30]
            options = [(v, ecriture.get(v, v) if code == "activite" else
                        noms.get(v) or v.replace("_", " ").capitalize() if code == "proximite" else v)
                       for v in presentes]
        elif code in libelles_choix:
            options = list(libelles_choix[code].items())
        else:
            continue
        if code not in PRINCIPAUX and code not in filtres and not any(comptes[v] for v, _ in options):
            continue
        q = par_code.get(code)
        sortie.append({"code": code, "libelle": NOMS_FILTRES.get(code) or q["libelles"]["fr"],
                       "principal": code in PRINCIPAUX,
                       "options": [{"valeur": v, "libelle": l, "n": comptes[v]} for v, l in options]})
    return sortie


def construire(*, appels: list[dict], demandes: list[dict], services: list[dict], questions: list[dict],
               offre: dict[str, dict], lot_gouvernorat: dict[int, str], du: date, au: date,
               filtres: dict[str, str], maintenant: datetime, premiere: datetime | None,
               conservation_jours: float, surfaces_offre: list[tuple[str | None, int]] = ()) -> dict:
    """`appels` et `demandes` couvrent la période et la précédente ; `offre` : gouvernorat -> lots disponibles et
    aux enchères ; `surfaces_offre` : (gouvernorat ou None, surface m²) de chaque lot disponible. La source de l'offre
    est ajoutée par l'appelant."""
    debut, fin, debut_avant = periode(du, au)
    convs = _lire_conversations([a for a in appels if debut <= a["cree_le"] < fin], questions)
    avant = _lire_conversations([a for a in appels if debut_avant <= a["cree_le"] < debut], questions)
    recues = [d for d in demandes if debut <= d["envoyee_le"] < fin]
    recues_avant = [d for d in demandes if debut_avant <= d["envoyee_le"] < debut]

    limite = maintenant - timedelta(days=conservation_jours)          # au-delà, les visiteurs sont effacés
    comparable = premiere is not None and premiere <= debut_avant and debut_avant >= limite
    grain, points = _points(du, au, maintenant)
    retenues = _retenues(convs, filtres)
    maintenant_s = _series(retenues, _formulaires(recues, filtres, lot_gouvernorat), grain)
    avant_s = _series(_retenues(avant, filtres), _formulaires(recues_avant, filtres, lot_gouvernorat), grain)
    series = []
    for cle, libelle in INDICATEURS:
        c = maintenant_s[cle]
        series.append({"cle": cle, "libelle": libelle,
                       "total": None if c is None else sum(c.values()),
                       "precedent": sum(avant_s[cle].values()) if comparable and c is not None else None,
                       "valeurs": None if c is None else [c[p] for p in points]})

    demande = _comptes(_retenues(convs, filtres, sauf="gouvernorat"), "gouvernorat")
    secteur = next((q for q in questions if q["code"] == "secteur"), None)
    secteurs = _comptes(_retenues(convs, filtres, sauf="secteur"), "secteur")
    pour_services = _retenues(convs, filtres, sauf="service")
    formulaires_services = _formulaires(recues, filtres, lot_gouvernorat, sauf="service")
    envois = None if formulaires_services is None else Counter(d["service"] for d in formulaires_services)
    # Surfaces : ce que les investisseurs demandent face aux lots disponibles de même taille (dans le gouvernorat
    # filtré s'il y en a un ; l'offre ne dépend d'aucun autre filtre).
    demandees = _comptes(_retenues(convs, filtres, sauf="surface_m2"), "surface_m2")
    g = filtres.get("gouvernorat")
    offertes = Counter(str(tranche("surface_m2", s)) for gv, s in surfaces_offre if g is None or gv == g)
    return {
        "du": du, "au": au, "grain": grain, "points": points, "series": series, "filtres_actifs": filtres,
        "conversations": len(retenues), "comparable": comparable, "conservation_jours": conservation_jours,
        "incomplete": debut < limite, "premiere_donnee": premiere,
        "gouvernorats": [{"gouvernorat": g, "demandes": n,
                          "disponibles": offre.get(g, {}).get("disponibles", 0),
                          "aux_encheres": offre.get(g, {}).get("aux_encheres", 0)}
                         for g, n in sorted(demande.items(), key=lambda x: (-x[1], x[0]))],
        "secteurs": [{"cle": x["valeur"], "libelle": x["libelles"].get("fr") or x["valeur"], "n": secteurs[x["valeur"]]}
                     for x in (secteur or {}).get("choix", [])],
        "services": [{"code": s["code"], "nom": s["nom"],
                      "consultes": sum(s["code"] in c["consultes"] for c in pour_services),
                      "preparations": sum(s["code"] in c["prepares"] for c in pour_services),
                      "formulaires": None if envois is None else envois[s["code"]]} for s in services],
        "surfaces": [{"cle": str(i), "libelle": l, "demandes": demandees[str(i)], "disponibles": offertes[str(i)]}
                     for i, l in enumerate(TRANCHES["surface_m2"][1])],
        "filtres": _filtres_proposes(convs, filtres, services, questions),
    }
