"""Tableau de bord métier (app.admin.analytique) : calcul sans base, sur des appels d'outils fabriqués."""
from datetime import date, datetime, timedelta, timezone

from app.admin import analytique

MAINTENANT = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)      # 13 h à Tunis
AUJ = date(2026, 11, 29)

QUESTIONS = [
    {"code": "secteur", "priorite": 2, "type": "choix", "condition": {}, "unite": None, "libelles": {"fr": "Secteur ?"},
     "choix": [{"valeur": "industrie", "libelles": {"fr": "Industrie", "ar": "الصناعة"}},
               {"valeur": "peche", "libelles": {"fr": "Pêche et aquaculture"}}]},
    {"code": "activite", "priorite": 3, "type": "texte", "condition": {}, "unite": None, "libelles": {"fr": "Activité ?"},
     "choix": []},
    {"code": "stade", "priorite": 4, "type": "choix", "condition": {}, "unite": None, "libelles": {"fr": "Stade ?"},
     "choix": [{"valeur": "idee", "libelles": {"fr": "Idée"}}, {"valeur": "pret", "libelles": {"fr": "Prêt"}}]},
    {"code": "gouvernorat", "priorite": 5, "type": "texte", "condition": {}, "unite": None,
     "libelles": {"fr": "Gouvernorat ?"}, "choix": []},
    {"code": "emplois", "priorite": 14, "type": "nombre", "condition": {}, "unite": None,
     "libelles": {"fr": "Emplois ?"}, "choix": []},
    {"code": "proximite", "priorite": 12, "type": "choix_multiple", "condition": {}, "unite": None,
     "libelles": {"fr": "Proximité ?"},
     "choix": [{"valeur": "port", "libelles": {"fr": "Port"}}, {"valeur": "aucun", "libelles": {"fr": "Aucun"}}]},
    {"code": "profil", "priorite": 1, "type": "choix", "condition": {}, "unite": None, "libelles": {"fr": "Profil ?"},
     "choix": [{"valeur": "premiere_entreprise", "libelles": {"fr": "Première entreprise"}},
               {"valeur": "groupe_etranger", "libelles": {"fr": "Groupe ou investisseur étranger"}}]},
    {"code": "investisseur_etranger", "priorite": 13, "type": "choix", "condition": {}, "unite": None,
     "libelles": {"fr": "Étranger ?"},
     "choix": [{"valeur": "oui", "libelles": {"fr": "Oui"}}, {"valeur": "non", "libelles": {"fr": "Non"}}]},
    {"code": "surface_m2", "priorite": 10, "type": "nombre", "condition": {}, "unite": "m²",
     "libelles": {"fr": "Surface ?"}, "choix": []},
]
SERVICES = [{"code": "acquisition", "nom": "Acquisition d'un lot"}, {"code": "encheres", "nom": "Enchères"}]


def appel(conv, outil, il_y_a_jours=0, **args):
    return {"conversation": conv, "outil": outil, "arguments": args,
            "cree_le": MAINTENANT - timedelta(days=il_y_a_jours)}


def construire(appels, demandes=(), filtres=None, du=AUJ - timedelta(days=6), au=AUJ,
               premiere=MAINTENANT - timedelta(days=1), conservation=30.0, lots=None, surfaces=()):
    return analytique.construire(
        appels=appels, demandes=list(demandes), services=SERVICES, questions=QUESTIONS,
        offre={"Sfax": {"disponibles": 12, "aux_encheres": 1}}, lot_gouvernorat=lots or {}, du=du, au=au,
        filtres=filtres or {}, maintenant=MAINTENANT, premiere=premiere, conservation_jours=conservation,
        surfaces_offre=list(surfaces))


def serie(t, cle):
    return next(s for s in t["series"] if s["cle"] == cle)


def filtre(t, code):
    return {o["libelle"]: o["n"] for o in next(f for f in t["filtres"] if f["code"] == code)["options"]}


RECHERCHES = [
    appel("a", "chercher_lots", 1, gouvernorat="sfax", surface_min_m2=500, budget_max_dt=40_000, pres_de="port"),
    appel("a", "chercher_lots", 0, gouvernorat="صفاقس", surface_min_m2="4000"),          # même conversation, affinée
    appel("b", "chercher_lots", 0, gouvernorat="Sousse", budget_max_dt=250_000),
    appel("b", "chercher_lots", 0, gouvernorat="Pêche et aquaculture"),                  # pas un gouvernorat : écarté
]


def test_une_conversation_compte_une_fois_et_la_derniere_valeur_gagne():
    t = construire(RECHERCHES)
    r = serie(t, "recherches")
    assert r["total"] == 2 and sum(r["valeurs"]) == 2 and len(r["valeurs"]) == len(t["points"]) == 7
    assert t["grain"] == "jour" and t["points"][-1] == "2026-11-29" and r["valeurs"][-2] == 1
    assert {g["gouvernorat"]: (g["demandes"], g["disponibles"]) for g in t["gouvernorats"]} == \
        {"Sfax": (1, 12), "Sousse": (1, 0)}
    surfaces = filtre(t, "surface_m2")
    assert surfaces["3 000 à 9 999 m²"] == 1 and sum(surfaces.values()) == 1             # 500 remplacé par 4000
    assert filtre(t, "budget_terrain_dt")["200 000 à 999 999 DT"] == 1
    assert filtre(t, "proximite") == {"Port": 1}
    assert [f["code"] for f in t["filtres"] if f["principal"]] == ["gouvernorat", "secteur", "origine", "service"]


def test_investisseur_tunisien_ou_etranger_seulement_s_il_l_a_dit():
    appels = [appel("a", "entretien", reponses={"investisseur_etranger": "Oui"}),
              appel("b", "entretien", reponses={"profil": "groupe_etranger"}),             # profil étranger
              appel("c", "entretien", reponses={"profil": "groupe_etranger", "investisseur_etranger": "non"}),
              appel("d", "entretien", reponses={"profil": "premiere_entreprise"}),          # rien de dit : aucun
              appel("e", "chercher_lots", gouvernorat="Sfax")]
    t = construire(appels)
    assert filtre(t, "origine") == {"Tunisien": 1, "Étranger": 2}
    assert "investisseur_etranger" not in [f["code"] for f in t["filtres"]]               # remplacé par « origine »
    e = construire(appels, filtres={"origine": "etranger"})
    assert e["conversations"] == 2 and serie(e, "projets")["total"] == 2
    assert construire(appels, filtres={"origine": "tunisien"})["conversations"] == 1
    assert serie(e, "formulaires")["total"] is None                                       # pas relié : jamais deviné


def test_surfaces_demandees_face_aux_lots_disponibles():
    appels = [appel("a", "chercher_lots", gouvernorat="Sfax", surface_min_m2=800),
              appel("b", "entretien", reponses={"surface_m2": "4 000 m²", "gouvernorat": "Sousse"}),
              appel("c", "chercher_lots", gouvernorat="Sousse", surface_min_m2=5000)]
    offre = [("Sfax", 500), ("Sfax", 3000), ("Sousse", 12000), (None, 900)]           # None : zone sans gouvernorat
    t = construire(appels, surfaces=offre)
    assert [(s["demandes"], s["disponibles"]) for s in t["surfaces"]] == [(1, 2), (0, 0), (2, 1), (0, 1)]
    g = construire(appels, filtres={"gouvernorat": "Sousse"}, surfaces=offre)
    assert [(s["demandes"], s["disponibles"]) for s in g["surfaces"]] == [(0, 0), (0, 0), (2, 0), (0, 1)]
    # le graphique reste ouvert sur sa propre dimension
    f = construire(appels, filtres={"surface_m2": "2"}, surfaces=offre)
    assert f["conversations"] == 2 and [s["demandes"] for s in f["surfaces"]] == [1, 0, 2, 0]


def test_filtres_croises_et_graphique_ouvert_sur_sa_propre_dimension():
    t = construire(RECHERCHES, filtres={"gouvernorat": "Sfax"})
    assert serie(t, "recherches")["total"] == 1 and t["conversations"] == 1
    assert [g["gouvernorat"] for g in t["gouvernorats"]] == ["Sfax", "Sousse"]          # on peut en changer
    assert filtre(t, "gouvernorat") == {"Sfax": 1, "Sousse": 1}
    assert filtre(t, "budget_terrain_dt")["moins de 50 000 DT"] == 1                    # selon le filtre Sfax
    assert filtre(t, "budget_terrain_dt")["200 000 à 999 999 DT"] == 0
    # deux filtres : les deux doivent être vrais
    vide = construire(RECHERCHES, filtres={"gouvernorat": "Sfax", "budget_terrain_dt": "2"})
    assert serie(vide, "recherches")["total"] == 0


def test_profil_normalise_les_reponses_et_filtre_par_secteur_et_activite():
    appels = [
        appel("a", "entretien", reponses={"secteur": "Industrie", "activite": "Huile d'olive", "stade": "Idée",
                                          "emplois": "12 emplois"}),
        appel("b", "entretien", reponses={"secteur": "peche", "activite": "huile d'olive",
                                          "gouvernorat": "Pêche et aquaculture", "proximite": "Port"}),
        appel("c", "entretien", reponses={"secteur": "xyz"}),                             # rien de reconnu
        appel("d", "entretien", langue="fr"),
    ]
    t = construire(appels)
    assert serie(t, "projets")["total"] == 2 and t["gouvernorats"] == []
    assert {s["libelle"]: s["n"] for s in t["secteurs"]} == {"Industrie": 1, "Pêche et aquaculture": 1}
    assert filtre(t, "stade") == {"Idée": 1, "Prêt": 0} and filtre(t, "activite") == {"Huile d'olive": 2}
    assert filtre(t, "emplois")["10 à 49"] == 1
    assert "investissement_dt" not in [f["code"] for f in t["filtres"]]                  # aucune réponse : absent
    f = construire(appels, filtres={"secteur": "industrie", "activite": "huile d'olive"})
    assert serie(f, "projets")["total"] == 1


def test_formulaires_filtres_par_service_et_gouvernorat_seulement():
    demandes = [{"service": "acquisition", "lot_ids": [7079], "envoyee_le": MAINTENANT},
                {"service": "encheres", "lot_ids": [], "envoyee_le": MAINTENANT},
                {"service": "acquisition", "lot_ids": [1], "envoyee_le": MAINTENANT - timedelta(days=40)}]
    appels = [appel("a", "demarche", service="acquisition"), appel("a", "demarche", service="acquisition"),
              appel("a", "preparer_demande", service="acquisition", champs={"nom": "Secret Personne"}),
              appel("b", "demarche", service="service_invente")]
    t = construire(appels, demandes)
    assert serie(t, "formulaires")["total"] == 2 and serie(t, "preparations")["total"] == 1
    assert t["services"][0] == {"code": "acquisition", "nom": "Acquisition d'un lot", "consultes": 1,
                                "preparations": 1, "formulaires": 1}
    assert "Secret" not in repr(t)
    g = construire(appels, demandes, filtres={"gouvernorat": "Monastir"}, lots={7079: "Monastir"})
    assert serie(g, "formulaires")["total"] == 1
    s = construire(appels, demandes, filtres={"service": "encheres"})
    assert serie(s, "formulaires")["total"] == 1 and s["services"][0]["formulaires"] == 1  # le graphique reste ouvert
    autre = construire(appels, demandes, filtres={"secteur": "industrie"})
    assert serie(autre, "formulaires") == {"cle": "formulaires", "libelle": "Formulaires reçus", "total": None,
                                           "precedent": None, "valeurs": None}
    assert all(x["formulaires"] is None for x in autre["services"])


def test_courbe_a_l_heure_sur_un_jour_en_heure_de_tunis():
    t = construire([appel("a", "chercher_lots", 0)], du=AUJ, au=AUJ)
    assert t["grain"] == "heure" and t["points"][0] == "2026-11-29T00:00" and t["points"][-1] == "2026-11-29T13:00"
    r = serie(t, "recherches")
    assert r["valeurs"][-1] == 1 and sum(r["valeurs"]) == 1                              # 12 h UTC = 13 h à Tunis
    # 23 h 30 UTC la veille, c'est déjà le 29 à Tunis
    tard = {"conversation": "x", "outil": "chercher_lots", "arguments": {},
            "cree_le": datetime(2026, 11, 28, 23, 30, tzinfo=timezone.utc)}
    assert serie(construire([tard], du=AUJ, au=AUJ), "recherches")["valeurs"][0] == 1


def test_comparaison_seulement_si_la_periode_precedente_est_entiere_et_conservee():
    appels = [appel("vieux", "chercher_lots", 9, gouvernorat="Sfax"), appel("a", "chercher_lots", 0)]
    assert serie(construire(appels), "recherches")["precedent"] is None                  # données trop récentes
    t = construire(appels, premiere=MAINTENANT - timedelta(days=40))
    assert t["comparable"] and serie(t, "recherches")["total"] == 1 and serie(t, "recherches")["precedent"] == 1
    assert t["gouvernorats"] == []                                                      # l'ancienne n'est pas comptée
    # 30 jours : la période précédente est déjà purgée (visiteurs conservés 30 jours)
    long = construire(appels, du=AUJ - timedelta(days=29), premiere=MAINTENANT - timedelta(days=90))
    assert not long["comparable"] and not long["incomplete"]
    assert construire(appels, du=AUJ - timedelta(days=60))["incomplete"]


def test_vide_sans_erreur():
    t = construire([], premiere=None)
    assert [s["total"] for s in t["series"]] == [0, 0, 0, 0]
    assert t["gouvernorats"] == [] and [f["code"] for f in t["filtres"]] == ["gouvernorat", "secteur", "origine",
                                                                             "service"]
    assert [s["demandes"] + s["disponibles"] for s in t["surfaces"]] == [0, 0, 0, 0]
