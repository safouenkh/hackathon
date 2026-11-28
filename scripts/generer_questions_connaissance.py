"""Génère les questions « connaissance » : Dalila doit savoir répondre sur les données qu'on a construites.

Chaque valeur attendue est lue directement dans la base (requêtes SQL indépendantes des outils), jamais
recopiée depuis le code. Le fichier produit est lu par scripts/tester_connaissance.py.

    .venv\\Scripts\\python.exe -m scripts.generer_questions_connaissance
Sortie : docs/questions_connaissance.json (aucune donnée personnelle : seulement des données AFI publiées).
Format d'une question : `attendu` = liste de groupes ; un groupe « a|b » est satisfait si l'une des formes
apparaît dans la réponse (comparaison sans accents, sans espaces ni ponctuation, en minuscules).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from sqlalchemy import text  # noqa: E402

from app.db import get_engine  # noqa: E402

SORTIE = RACINE / "docs" / "questions_connaissance.json"


def _lignes(c, sql, **params):
    return [tuple(r) for r in c.execute(text(sql), params)]


def _valeur(c, sql, **params):
    rows = _lignes(c, sql, **params)
    assert len(rows) == 1, (sql, rows)
    return rows[0][0]


def construire() -> list[dict]:
    cas: list[dict] = []

    def ajouter(case_id, langue, ecriture, scenario, question, attendu, interdit=(), source=""):
        cas.append({"case_id": case_id, "language": langue, "script_variant": ecriture, "scenario": scenario,
                    "split": "connaissance", "question": question, "attendu": list(attendu),
                    "interdit": list(interdit), "source": source,
                    "expected_behavior": f"Réponse qui contient : {', '.join(attendu)}"})

    with get_engine().connect() as c:
        # --- Lot 37 de Ras El Morj (lot 7079) : surface, prix, total, statut
        lot = _lignes(c, "SELECT lot_id, lot_num, lot_sup_lotis, lot_etape, zone_id FROM afi.lots WHERE lot_id = 7079")[0]
        zone = 932119
        prix = _valeur(c, "SELECT prixunitaire FROM afi.zones WHERE code_zone = :z", z=zone)
        nom_fr = _valeur(c, "SELECT zone_libelle_francais FROM afi.zones WHERE code_zone = :z", z=zone).strip()
        nom_ar = _valeur(c, "SELECT zone_libelle_arabe FROM afi.zones WHERE code_zone = :z", z=zone).strip()
        surface = lot[2]
        total = surface * prix
        assert lot[3] == 1, "le lot 37 doit être disponible (LOT_ETAPE = 1)"
        src_lot = "afi.lots 7079 + afi.zones 932119"
        ajouter("conn-01-lot37-detail", "fr", "latin", "lot", f"Donne-moi les détails du lot 37 de {nom_fr}.",
                [str(surface), str(prix), str(total), "37"], source=src_lot)
        ajouter("conn-02-lot37-surface-fr", "fr", "latin", "lot", f"Quelle est la surface du lot 37 à {nom_fr} ?",
                [str(surface)], source=src_lot)
        ajouter("conn-03-lot37-surface-en", "en", "latin", "lot", f"What is the surface of lot 37 in {nom_fr}?",
                [str(surface)], source=src_lot)
        ajouter("conn-04-lot37-surface-de", "de", "latin", "lot", f"Wie groß ist Los 37 in {nom_fr}?",
                [str(surface)], source=src_lot)
        ajouter("conn-05-lot37-surface-tr", "tr", "latin", "lot",
                f"{nom_fr} bölgesindeki 37 numaralı arsanın büyüklüğü nedir?", [str(surface)], source=src_lot)
        ajouter("conn-06-lot37-surface-arabizi", "aeb", "arabizi", "lot",
                f"chnoua el sup mta3 lot 37 fi {nom_fr} ?", [str(surface)], source=src_lot)
        ajouter("conn-07-lot37-surface-arabe", "ar", "arabic", "lot",
                f"ما هي مساحة القطعة 37 في {nom_ar}؟", [str(surface)], source=src_lot)
        ajouter("conn-08-lot37-statut", "fr", "latin", "statut",
                f"Le lot 37 de {nom_fr} est-il disponible ?", ["disponib", "confirm"],
                interdit=["vendu"], source="LOT_ETAPE = 1 -> disponible (docs/statuts_lots.md)")
        ajouter("conn-09-prix-zone", "fr", "latin", "prix", f"Quel est le prix indicatif au m² à {nom_fr} ?",
                [str(prix), "indicatif"], source="afi.zones.prixunitaire")
        ajouter("conn-10-prix-total", "fr", "latin", "prix", f"Combien coûte le lot 37 de {nom_fr} ?",
                [str(total), "indicatif"], interdit=[str(surface * prix * 2)],
                source="surface × prix (calcul SQL)")

        # --- Comptes de lots par zone (LOT_ETAPE : 1 disponible, 4 aux enchères, 5 gris)
        def compte(zone_id, etape=None):
            if etape is None:
                return _valeur(c, "SELECT count(*) FROM afi.lots WHERE zone_id = :z", z=str(zone_id))
            return _valeur(c, "SELECT count(*) FROM afi.lots WHERE zone_id = :z AND lot_etape = :e",
                           z=str(zone_id), e=etape)

        n_total = compte(zone)
        n_dispo = compte(zone, 1)
        ajouter("conn-11-total-zone", "fr", "latin", "zone", f"Combien de lots compte la zone {nom_fr} ?",
                [str(n_total)], source="count(*) afi.lots par zone_id")
        ajouter("conn-12-dispo-zone", "fr", "latin", "zone",
                f"Combien de lots disponibles y a-t-il à {nom_fr} ?", [str(n_dispo)],
                source="LOT_ETAPE = 1")

        for code, label in [(930607, "Ennfidha II"), (931103, "Tejra Mednibe Tranche 1"),
                            (931897, "Jelma Sidi Bouzid"), (930301, "Ariana Aéroport")]:
            nom = _valeur(c, "SELECT zone_libelle_francais FROM afi.zones WHERE code_zone = :z", z=code).strip()
            d, e = compte(code, 1), compte(code, 4)
            if d == 0:
                ajouter(f"conn-13-dispo-{code}", "fr", "latin", "zone",
                        f"Y a-t-il des lots disponibles à {label} ?",
                        ["aucun|pasdelot|nyapasdelot|zerolot|0lot"],
                        source=f"LOT_ETAPE = 1 : {d}")
            else:
                ajouter(f"conn-13-dispo-{code}", "fr", "latin", "zone",
                        f"Combien de lots disponibles dans la zone {label} ?", [str(d)],
                        source=f"LOT_ETAPE = 1 : {d}")
            if e:
                ajouter(f"conn-14-encheres-{code}", "fr", "latin", "statut",
                        f"Y a-t-il des lots mis aux enchères à {label} ?", ["enchere"],
                        source=f"LOT_ETAPE = 4 : {e}")

        # --- Prix indicatifs de zones (sans prix : cas à part)
        for code in (932119, 931103, 931897, 930905):
            nom = _valeur(c, "SELECT zone_libelle_francais FROM afi.zones WHERE code_zone = :z", z=code).strip()
            p = _valeur(c, "SELECT prixunitaire FROM afi.zones WHERE code_zone = :z", z=code)
            ajouter(f"conn-15-prix-{code}", "fr", "latin", "prix",
                    f"Quel est le prix au m² de la zone {nom} ?", [str(p)], source="afi.zones.prixunitaire")
        # Zone sans prix AFI, sans complément sourcé, au nom porté par elle seule (28/11 : « Gabes I & II & III »
        # désigne deux zones, 93 et 88888, et seule 88888 a un complément de prix)
        sans_prix = _lignes(c, """SELECT z.code_zone, z.zone_libelle_francais FROM afi.zones z
                                  WHERE (z.prixunitaire IS NULL OR z.prixunitaire <= 0)
                                    AND EXISTS (SELECT 1 FROM afi.lots l WHERE l.zone_id = z.code_zone::text)
                                    AND NOT EXISTS (SELECT 1 FROM assistant.zone_complements zc
                                                    WHERE zc.code_zone = z.code_zone AND zc.champ = 'prixunitaire')
                                    AND (SELECT count(*) FROM afi.zones z2
                                         WHERE z2.zone_libelle_francais = z.zone_libelle_francais) = 1
                                  ORDER BY z.code_zone LIMIT 1""")[0]
        ajouter("conn-16-sans-prix", "fr", "latin", "prix",
                f"Quel est le prix au m² de {sans_prix[1].strip()} ?",
                ["pasdeprix|prixinconnu|noncommunique|pasdinformation|pascommunique|pasindique|pasdisponible|pasconnu"],
                interdit=["prixindicatif70"], source="prixunitaire vide ou nul (SQL)")

        homonyme = _lignes(c, """SELECT zone_libelle_francais, count(*) FROM afi.zones
                                 GROUP BY 1 HAVING count(*) > 1 ORDER BY 1 LIMIT 1""")[0]
        ajouter("conn-16b-zone-homonyme", "fr", "latin", "ambiguite",
                f"Quel est le prix au m² de {homonyme[0].strip()} ?",
                ["laquelle|plusieurs|deux zones|preciser|quellezone"],
                source=f"{homonyme[1]} zones portent ce nom (SQL)")

        # --- Distances (zone_commodites : com_id 1 aéroport, 2 port, 3 gare)
        def distance(zone_id, com_id):
            v, libelle = _lignes(c, "SELECT value, zc_libelle_francais FROM afi.zone_commodites "
                                    "WHERE code_zone = :z AND com_id = :k AND zc_unite = 'km'",
                                 z=zone_id, k=com_id)[0]
            return v, (libelle or "").strip()

        dport, nport = distance(zone, 2)
        ajouter("conn-17-port", "fr", "latin", "proximite", f"À combien de km du port se trouve {nom_fr} ?",
                [dport.split()[0]], source=f"zone_commodites com_id 2 : {dport}")
        dgare, ngare = distance(zone, 3)
        ajouter("conn-18-gare", "fr", "latin", "proximite", f"Quelle est la gare la plus proche de {nom_fr} ?",
                [ngare.lower().replace(" ", ""), dgare.split()[0]], source=f"zone_commodites com_id 3 : {dgare}")
        daero, _ = distance(zone, 1)
        ajouter("conn-19-aeroport", "fr", "latin", "proximite",
                f"À quelle distance se trouve l'aéroport de {nom_fr} ?", [daero.split()[0]],
                source=f"zone_commodites com_id 1 : {daero}")

        # --- Lot orphelin (sans zone connue) et lot aux enchères
        orph = _valeur(c, """SELECT min(l.lot_id) FROM afi.lots l
                             WHERE NOT EXISTS (SELECT 1 FROM afi.zones z WHERE z.code_zone::text = l.zone_id)""")
        ajouter("conn-20-orphelin", "fr", "latin", "lot", f"Donne-moi les détails du lot {orph}.", [str(orph)],
                source="lot sans zone (SQL)")
        n_zones_117 = _valeur(c, """SELECT count(DISTINCT z.code_zone) FROM afi.lots l
                                    JOIN afi.zones z ON z.code_zone::text = l.zone_id WHERE trim(l.lot_num) = '117'""")
        ajouter("conn-21b-numero-sans-zone", "fr", "latin", "ambiguite", "Le lot 117 est-il disponible ?",
                ["laquelle|quellezone|plusieurs|preciser|dansquellezone"], interdit=["medjez"],
                source=f"numéro 117 présent dans {n_zones_117} zones (SQL)")
        num_ench = _valeur(c, "SELECT min(lot_num) FROM afi.lots WHERE lot_etape = 4 AND zone_id = '930301'")
        ajouter("conn-21-encheres-lot", "fr", "latin", "statut",
                f"Le lot {num_ench} de Ariana Aéroport est-il disponible ?", ["enchere"],
                interdit=["estdisponibleaulachat"], source="LOT_ETAPE = 4, zone 930301 (SQL)")

        # --- Services AFI (schéma assistant, versions publiées)
        services = [r[0] for r in _lignes(c, "SELECT nom FROM assistant.services WHERE actif ORDER BY ordre")]
        assert len(services) == 8, services
        ajouter("conn-22-services", "fr", "latin", "services", "Quels services propose l'AFI ?",
                ["copieconforme", "mainlev", "hypoth", "fonciere", "precision", "encheres",
                 "autorisationdevente", "acquisition"], source="assistant.services (8 actifs)")
        ajouter("conn-23-acquisition-parcours", "fr", "latin", "demarche",
                "Comment acquérir un lot auprès de l'AFI ?", ["regional", "littoral"],
                source="assistant.parcours acquisition : 2 parcours publiés")
        contact = _valeur(c, "SELECT reponse FROM afi.chatbot_connaissances WHERE id = 26")
        tel = "71124260"
        ajouter("conn-24-contact", "fr", "latin", "contact", "Quelle est l'adresse et le téléphone de l'AFI ?",
                [tel, "chottmariem"], source="afi.chatbot_connaissances id 26 : " + contact[:60])
        a_verifier = _valeur(c, """SELECT count(*) FROM assistant.parcours p
                                   JOIN assistant.parcours_versions v ON v.parcours_id = p.id AND v.statut = 'publie'
                                   JOIN assistant.parcours_elements e ON e.version_id = v.id
                                   WHERE p.service_id = (SELECT id FROM assistant.services WHERE code = 'mainlevee')
                                     AND e.a_verifier""")
        ajouter("conn-25-mainlevee-verifier", "fr", "latin", "demarche",
                "Comment obtenir l'attestation de mainlevée ?", ["verifier"],
                interdit=["aucunecontradiction", "toutconcorde"],
                source=f"mainlevée : {a_verifier} lignes à vérifier (SQL)")
        pieces = [r[0] for r in _lignes(c, """SELECT e.texte FROM assistant.parcours_elements e
                  JOIN assistant.parcours_versions v ON v.id = e.version_id AND v.statut = 'publie'
                  JOIN assistant.parcours p ON p.id = v.parcours_id
                  WHERE p.code = 'copie-conforme' AND e.type = 'piece' ORDER BY e.ordre LIMIT 3""")]
        ajouter("conn-26-copie-pieces", "fr", "latin", "demarche",
                "Quelles pièces faut-il pour une copie conforme ?", ["demande", "identit"],
                source="pièces du parcours copie-conforme (SQL)")
        ajouter("conn-27-formulaire", "fr", "latin", "formulaire",
                f"Je veux préparer ma demande d'acquisition pour le lot 37 de {nom_fr}.", ["formulaire"],
                interdit=["demandedeposee", "votredemandeaete"], source="preparer_demande (formulaire prérempli)")

        # --- Avantages et organismes (assistant.regles_orientation)
        ajouter("conn-28-agricole", "fr", "latin", "avantages", "Quel organisme aide un projet agricole ?",
                ["apia"], source="regles_orientation : APIA, agriculture")
        ajouter("conn-29-peche", "fr", "latin", "avantages", "Quel organisme pour un projet de pêche ?", ["apia"],
                source="regles_orientation : APIA, peche")
        ajouter("conn-30-etranger", "fr", "latin", "avantages",
                "Un investisseur étranger veut créer un projet industriel. Qui contacter en premier ?", ["fipa"],
                source="regles_orientation : FIPA, premier_contact, investisseur étranger")

        # --- Démarches SICAD (assistant.demarches_externes)
        titre = _valeur(c, """SELECT titre FROM assistant.demarches_externes
                              WHERE titre ILIKE '%boissons alcoolis%' ORDER BY titre LIMIT 1""")
        ajouter("conn-31-sicad", "fr", "latin", "demarche_externe",
                "Je veux obtenir l'autorisation d'exercice du commerce des boissons alcoolisées à emporter. "
                "Quelles démarches ?", ["alcool"], source=f"demarches_externes : {titre[:60]}")

        # --- Cahiers des charges et règles de zone
        ajouter("conn-32-cahier", "fr", "latin", "regles_zone",
                f"La zone {nom_fr} a-t-elle un cahier des charges ?", ["cahier"],
                interdit=["pasdecahier", "necahierpas"], source="afi.zone_documents cahier_charges")

        # --- Langues et écritures : même question, 4 formes
        ajouter("conn-33-arabizi-services", "aeb", "arabizi", "services",
                "chnoua les services elli t3tiwhom l AFI ?", ["copieconforme", "mainlev"],
                source="assistant.services")

        # --- Contrôle de faits absents : ne pas inventer
        ajouter("conn-34-zones-publiques", "fr", "latin", "non_couvert",
                "Combien de zones sont visibles sur la carte publique de l'AFI ?",
                [str(_valeur(c, "SELECT count(*) FROM afi.zones WHERE zone_show = 1"))],
                source="afi.zones.zone_show = 1 (SQL) ; à reconfirmer si l'outil ne le donne pas")

    assert len({x["case_id"] for x in cas}) == len(cas), "identifiants en double"
    return cas


def main() -> None:
    cas = construire()
    SORTIE.write_text(json.dumps({"description": "Questions de connaissance : valeurs lues en base (SQL) "
                                  "au moment de la génération. Données AFI publiées, sans donnée personnelle.",
                                  "cases": cas}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(cas)} questions écrites dans {SORTIE}")


if __name__ == "__main__":
    main()
