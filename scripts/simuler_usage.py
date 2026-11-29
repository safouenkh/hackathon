"""Usage simulé du tableau de bord admin (migration 0024) : des visiteurs fictifs qui parlent à Dalila.

Demande de Safouen (29/11/2026) : des données complètes à présenter dans le tableau de bord. Chaque conversation
simulée enchaîne ce qu'un vrai visiteur fait : recherche de terrain, entretien sur le projet, consultation d'une
démarche, préparation d'une demande, parfois envoi du formulaire. Les arguments ont exactement la forme de ceux que
Dalila passe à ses outils, avec les valeurs de la banque de questions et les codes des services de la base ; les
lots d'un formulaire simulé sont de vrais lots disponibles du gouvernorat (pour le rattacher au bon gouvernorat).

Ce qui est INVENTÉ et doit être dit comme tel : les visiteurs, leurs choix et leurs proportions (POIDS ci-dessous),
le rythme (jours ouvrés, heures de bureau, légère hausse). Rien de cela n'est une donnée AFI ni une mesure.
Les lignes vont dans assistant.simulation_* : jamais dans les conversations ni les formulaires reçus.

Usage :
    .venv\\Scripts\\python.exe -m scripts.simuler_usage [--jours 30] [--par-jour 14] [--graine 2911]
    .venv\\Scripts\\python.exe -m scripts.simuler_usage --effacer
Chaque lancement remplace la simulation précédente (les dates finissent maintenant).
"""
from __future__ import annotations

import argparse
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from sqlalchemy import text  # noqa: E402

from app.admin.analytique import FUSEAU  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.processing.reference import GOUVERNORATS  # noqa: E402
from app.processing.schemas import StatutLot  # noqa: E402
from app.processing.statuts import etapes_pour  # noqa: E402
from app.repositories import afi, assistant  # noqa: E402

# ---- hypothèses de la simulation (fictives, à présenter comme telles) ----
POIDS = {
    "profil": {"premiere_entreprise": 40, "entreprise_existante": 42, "groupe_etranger": 18},
    "secteur": {"industrie": 56, "services": 18, "agriculture": 10, "peche": 5, "autre": 11},
    "stade": {"idee": 16, "etude": 26, "financement": 20, "pret": 22, "extension": 16},
    # demande des Tunisiens : surtout la côte et le Grand Tunis ; les étrangers : ports et zones exportatrices
    "gouvernorat_tunisien": {"Sfax": 16, "Ben Arous": 13, "Nabeul": 11, "Sousse": 11, "Monastir": 9, "Ariana": 6,
                             "Bizerte": 6, "Kairouan": 6, "Gabès": 5, "La Manouba": 4, "Zaghouan": 3, "Mahdia": 3,
                             "Médenine": 3, "Sidi Bouzid": 2, "Béja": 2},
    "gouvernorat_etranger": {"Bizerte": 18, "Ben Arous": 16, "Nabeul": 14, "Sousse": 13, "Monastir": 11, "Sfax": 10,
                             "Zaghouan": 8, "Gabès": 5, "Ariana": 5},
    "surface_tunisien": ((300, 1000, 34), (1000, 3000, 40), (3000, 10000, 21), (10000, 30000, 5)),
    "surface_etranger": ((800, 1000, 6), (1000, 3000, 30), (3000, 10000, 42), (10000, 40000, 22)),
    "proximite_tunisien": {"autoroute": 40, "port": 18, "aeroport": 6, "gare": 6, "aucun": 30},
    "proximite_etranger": {"port": 48, "autoroute": 26, "aeroport": 18, "gare": 3, "aucun": 5},
    # services hors acquisition : surtout des entreprises installées
    "service_installe": {"situation_fonciere": 24, "insertion_hypotheque": 22, "mainlevee": 16, "acte_precision": 14,
                         "autorisation_vente_leasing": 10, "copie_conforme": 8, "encheres": 6},
}
ACTIVITES = {
    "industrie": ["Textile et confection", "Composants automobiles", "Câblage électrique", "Plasturgie",
                  "Emballage carton", "Agroalimentaire", "Menuiserie aluminium", "Produits pharmaceutiques",
                  "Mécanique de précision", "Matériaux de construction"],
    "services": ["Logistique et entreposage", "Maintenance industrielle", "Centre de données", "Transport frigorifique"],
    "agriculture": ["Huile d'olive", "Conditionnement de dattes", "Transformation de tomates"],
    "peche": ["Aquaculture", "Conserverie de sardines"],
    "autre": ["Recyclage du plastique", "Énergie solaire", "Imprimerie"],
}


def pioche(r: random.Random, poids: dict[str, int]) -> str:
    return r.choices(list(poids), weights=list(poids.values()))[0]


def surface(r: random.Random, tranches) -> int:
    bas, haut, _ = r.choices(tranches, weights=[t[2] for t in tranches])[0]
    return int(round(r.uniform(bas, haut) / 50) * 50)


def visiteur(r: random.Random, debut: datetime, services: set[str], lots_par_gouv: dict[str, list[int]]) -> tuple:
    """(appels [(quand, outil, arguments)], formulaires [(quand, service, lot_ids)]) d'une conversation."""
    profil = pioche(r, POIDS["profil"])
    etranger = {"groupe_etranger": r.random() < 0.9, "entreprise_existante": r.random() < 0.12}.get(profil, False)
    cote = "etranger" if etranger else "tunisien"
    secteur = pioche(r, POIDS["secteur"])
    stade = pioche(r, POIDS["stade"])
    gouv = pioche(r, POIDS[f"gouvernorat_{cote}"])
    s = surface(r, POIDS[f"surface_{cote}"])
    budget = int(round(s * r.uniform(45, 160) / 1000) * 1000)
    proche = pioche(r, POIDS[f"proximite_{cote}"])
    installe = profil == "entreprise_existante" and r.random() < 0.35      # vient pour un service, pas un terrain
    t = debut
    appels, formulaires = [], []

    def plus_tard(minutes: tuple[int, int]) -> datetime:
        nonlocal t
        t += timedelta(minutes=r.uniform(*minutes))
        return t

    if not installe and r.random() < 0.88:
        args = {"gouvernorat": gouv, "surface_min_m2": s}
        if r.random() < 0.6:
            args["budget_max_dt"] = budget
        if proche != "aucun" and r.random() < 0.5:
            args["pres_de"] = proche
        appels.append((plus_tard((0.2, 2)), "chercher_lots", args))
        if proche not in ("aucun",) and r.random() < 0.25:
            appels.append((plus_tard((1, 4)), "lots_proches", {"type": proche, "gouvernorat": gouv}))
    if r.random() < (0.62 if not installe else 0.3):
        rep = {"profil": profil, "secteur": secteur, "activite": r.choice(ACTIVITES[secteur]), "stade": stade,
               "gouvernorat": gouv}
        if profil in ("groupe_etranger", "entreprise_existante"):
            rep["investisseur_etranger"] = "oui" if etranger else "non"
        if stade != "idee":
            rep["investissement_dt"] = str(int(budget * r.uniform(2.5, 9) / 10000) * 10000)
            rep["emplois"] = str(max(1, int(s / r.uniform(60, 220))))
        if not installe:
            rep |= {"besoin_terrain": "oui", "surface_m2": str(s), "budget_terrain_dt": str(budget),
                    "proximite": proche}
        if secteur == "industrie":
            rep["export"] = r.choices(["totalement", "en_partie", "non"],
                                      weights=[70, 22, 8] if etranger else [22, 38, 40])[0]
            rep["rejets"] = r.choices(["oui", "non", "ne_sait_pas"], weights=[28, 52, 20])[0]
        if stade in ("idee", "etude"):
            rep["accompagnement"] = ",".join(r.sample(["plan_affaires", "financement", "demarches", "terrain"],
                                                      r.randint(1, 2)))
        if profil == "premiere_entreprise" and stade in ("idee", "etude"):
            rep["diplome"] = r.choices(["oui", "non"], weights=[72, 28])[0]
        appels.append((plus_tard((1, 6)), "entretien", {"reponses": rep}))
    service = pioche(r, POIDS["service_installe"]) if installe else "acquisition"
    if service not in services:
        return appels, formulaires
    avance = stade in ("financement", "pret", "extension") or installe
    if r.random() < (0.75 if installe else 0.42 if avance else 0.15):
        appels.append((plus_tard((1, 5)), "demarche", {"service": service}))
        if r.random() < (0.6 if avance else 0.2):
            appels.append((plus_tard((2, 8)), "preparer_demande", {"service": service}))
            if r.random() < 0.55:
                lots = lots_par_gouv.get(gouv) or []
                choisis = r.sample(lots, min(len(lots), r.randint(1, 2))) if service == "acquisition" and lots else []
                formulaires.append((plus_tard((5, 60 * 30)), service, choisis))
    return appels, formulaires


def moment(r: random.Random, jour: datetime) -> datetime:
    """Une heure plausible d'un jour (heure de Tunis) : bureau surtout, un peu le soir."""
    h = r.choices(range(24), weights=[1, 0, 0, 0, 0, 1, 2, 4, 8, 12, 13, 12, 8, 7, 10, 11, 10, 8, 6, 6, 5, 4, 3, 2])[0]
    return jour + timedelta(hours=h, minutes=r.uniform(0, 60))


def generer(jours: int, par_jour: float, graine: int, maintenant: datetime) -> tuple[list, list, int]:
    r = random.Random(graine)
    dispo, _ = etapes_pour([StatutLot.disponible])
    with get_engine().connect() as c:
        services = {s["code"] for s in c.execute(text(
            "SELECT code FROM assistant.services WHERE actif LIMIT 50")).mappings()}
        lignes = c.execute(text("SELECT l.lot_id, z.gouv_id" + afi._FROM_LOT +
                                " WHERE e.etape = ANY(CAST(:etapes AS integer[])) LIMIT 10000"),
                           afi._params(etapes=dispo, prix_exclus=[])).all()
        assert assistant.questions_entretien(c), "banque de questions vide"
    lots_par_gouv: dict[str, list[int]] = {}
    for lot_id, gid in lignes:
        if GOUVERNORATS.get(gid):
            lots_par_gouv.setdefault(GOUVERNORATS[gid], []).append(lot_id)
    appels, formulaires, n = [], [], 0
    premier = datetime.combine((maintenant.astimezone(FUSEAU) - timedelta(days=jours - 1)).date(),
                               datetime.min.time(), FUSEAU)
    for i in range(jours):
        jour = premier + timedelta(days=i)
        semaine = 0.45 if jour.weekday() >= 5 else 1.0                       # samedi, dimanche
        attendu = par_jour * semaine * (0.75 + 0.5 * i / max(1, jours - 1))  # légère hausse sur la période
        for _ in range(max(0, round(r.gauss(attendu, attendu ** 0.5)))):
            debut = moment(r, jour)
            if debut >= maintenant:
                continue
            a, f = visiteur(r, debut, services, lots_par_gouv)
            conv = uuid.UUID(int=r.getrandbits(128), version=4)
            a = [x for x in a if x[0] < maintenant]
            if not a:
                continue
            n += 1
            appels += [(conv, *x) for x in a]
            formulaires += [x for x in f if x[0] < maintenant]
    return appels, formulaires, n


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--jours", type=int, default=30, help="jours simulés jusqu'à maintenant (1 à 30)")
    p.add_argument("--par-jour", type=float, default=14, help="conversations par jour ouvré, en moyenne")
    p.add_argument("--graine", type=int, default=2911, help="même graine, même simulation")
    p.add_argument("--effacer", action="store_true", help="effacer toute la simulation, sans en créer")
    a = p.parse_args()
    if not 1 <= a.jours <= 30 or not 0 < a.par_jour <= 200:
        p.error("--jours entre 1 et 30 (durée de conservation des visiteurs), --par-jour entre 0 et 200")
    maintenant = datetime.now(timezone.utc)
    lot = f"simulation-{maintenant.astimezone(FUSEAU):%Y%m%d-%H%M}"
    with psycopg.connect(get_settings().conninfo(admin=True)) as c:
        effaces = (c.execute("DELETE FROM assistant.simulation_appels").rowcount,
                   c.execute("DELETE FROM assistant.simulation_formulaires").rowcount)
        print(f"Simulation précédente effacée : {effaces[0]} appels, {effaces[1]} formulaires.")
        if not a.effacer:
            appels, formulaires, n = generer(a.jours, a.par_jour, a.graine, maintenant)
            with c.cursor() as cur:
                cur.executemany("INSERT INTO assistant.simulation_appels (lot, conversation, cree_le, outil, arguments) "
                                "VALUES (%s, %s, %s, %s, %s)",
                                [(lot, conv, q, o, Jsonb(args)) for conv, q, o, args in appels])
                cur.executemany("INSERT INTO assistant.simulation_formulaires (lot, envoyee_le, service, lot_ids) "
                                "VALUES (%s, %s, %s, %s)", [(lot, q, s, ids) for q, s, ids in formulaires])
            print(f"{lot} : {n} conversations, {len(appels)} appels d'outils, {len(formulaires)} formulaires "
                  f"sur {a.jours} jours.")
        c.commit()


if __name__ == "__main__":
    main()
