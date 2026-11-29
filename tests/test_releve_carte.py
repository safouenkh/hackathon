"""Relevé de la carte publique des lots (migration 0023) : lecture contrôlée, écarts, puis statut et prix retenus
par les outils une fois le relevé appliqué. Aucune lecture réseau : la carte est simulée."""
import json
import uuid
from decimal import Decimal

import psycopg
import pytest

from app.config import get_settings
from app.processing.lots import chercher_lots, details_lot
from app.processing.schemas import ChercherLotsEntree, CodeAvertissement as C, DetailsLotEntree, StatutLot
from app.repositories import afi
from app.sources import carte_afi
from tests.conftest import LOT_RAS_EL_MORJ_37


def _geo(*props):
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": p} for p in props]}


# ---------- lecture contrôlée (sans base) ----------

def test_geometrie_garde_les_champs_publics_seulement():
    r = carte_afi.Releve()
    n = carte_afi.lire_geometrie(_geo(
        {"ZONE_ID": 932119, "LOT_ID": 7079, "LOT_NUM": 37, "LOT_ETAPE": 3, "LOT_SUP_LOTIS": "3122", "LOT_PRIX": 60,
         "LOT_PROMOTEUR": "Société X", "LOT_CONTRAT_DATE": "2020-01-01", "LOT_PROJET": "usine"},
        {"ZONE_ID": 932119, "LOT_ID": None, "LOT_NUM": None},                      # voirie dessinée
        {"ZONE_ID": 930301, "LOT_ID": 4138, "LOT_ETAPE": 4},                       # lot d'une autre zone
        {"ZONE_ID": 932119, "LOT_ID": 7080, "LOT_ETAPE": "x", "LOT_PRIX": "abc"}), 932119, r)
    assert n == 2 and set(r.lots) == {7079, 7080}
    assert r.lots[7079] == {"zone_id": 932119, "numero": "37", "etape": 3, "surface_m2": 3122,
                            "prix_dt_m2": Decimal(60), "source": "geometrie"}
    assert "promoteur" not in json.dumps(r.lots, default=str).lower()
    assert r.lots[7080]["etape"] is None and r.lots[7080]["prix_dt_m2"] is None          # jamais deviné
    assert r.ignores == {"lot_sans_identifiant": 1, "lot_d_une_autre_zone": 1, "etape_absente": 1}
    with pytest.raises(ValueError):
        carte_afi.lire_zones({"pas": "une liste"}, r)


def test_releve_complet_robots_et_zone_en_echec():
    base = "https://carte.test/"
    reponses = {
        base + "apps-lots.php": [{"ZONE_ID": "1", "ZONE_NAME_FR": "Z1", "ZONE_PRIX": "100", "nbr_lots": "2"},
                                 {"ZONE_ID": "2", "ZONE_NAME_FR": "Z2", "ZONE_PRIX": "", "nbr_lots": "1"}],
        base + "data/lots.php": [{"ZONE_ID": 1, "LOT_ID": 11, "LOT_NUM": 1, "LOT_ETAPE": 1},
                                 {"ZONE_ID": 2, "LOT_ID": 21, "LOT_NUM": 1, "LOT_ETAPE": 4, "LOT_SUP_LOTIS": 500}],
        base + "data/lots_kml.php?zone_id=1": _geo({"ZONE_ID": 1, "LOT_ID": 11, "LOT_NUM": 1, "LOT_ETAPE": 1,
                                                    "LOT_PRIX": 90}, {"ZONE_ID": 1, "LOT_ID": 12, "LOT_ETAPE": 3}),
    }

    def lire(url):
        if url not in reponses:
            raise OSError("délai dépassé")
        return reponses[url]

    r = carte_afi.relever(base, "agent", lambda u: True, pause_s=0, lire=lire)
    assert r.zones[1]["prix_dt_m2"] == 100 and r.zones[2]["prix_dt_m2"] is None
    assert r.lots[11]["source"] == "geometrie" and r.lots[11]["prix_dt_m2"] == 90       # la géométrie l'emporte
    assert r.lots[21]["source"] == "liste" and r.lots[12]["etape"] == 3
    assert r.zones_sans_geometrie == [2] and r.ignores["geometrie_en_echec"] == 1
    with pytest.raises(ValueError, match="interdit_robots"):
        carte_afi.relever(base, "agent", lambda u: "lots.php" not in u, pause_s=0, lire=lire)


def test_ecarts_avec_le_dump():
    dump = {11: {"zone_id": 1, "numero": "1", "etape": 1, "surface_m2": 100, "prix_dt_m2": 80},
            12: {"zone_id": 1, "numero": "2", "etape": 1, "surface_m2": 100, "prix_dt_m2": 100},
            13: {"zone_id": 1, "numero": "3", "etape": 4, "surface_m2": 100, "prix_dt_m2": 100},
            14: {"zone_id": 1, "numero": "4", "etape": 3, "surface_m2": 100, "prix_dt_m2": 100}}
    lots = {11: {"zone_id": 1, "numero": "1", "etape": 1, "surface_m2": 100, "prix_dt_m2": None, "source": "liste"},
            12: {"zone_id": 1, "numero": "2", "etape": 3, "surface_m2": 120, "prix_dt_m2": Decimal(100), "source": "geometrie"},
            99: {"zone_id": 1, "numero": "9", "etape": 1, "surface_m2": 10, "prix_dt_m2": None, "source": "liste"}}
    zones = {1: {"prix_dt_m2": Decimal(100)}}
    e = {x["lot_id"]: x["types"] for x in carte_afi.ecarts(dump, lots, zones, {1, 4})}
    # 11 : prix de la zone sur la carte (100) ≠ dump (80) ; 12 : statut et surface ; 13 : proposé mais absent ;
    # 14 : non disponible et absent -> pas un écart ; 99 : inconnu du dump
    assert e == {11: ["prix"], 12: ["statut", "surface"], 13: ["absent_de_la_carte"], 99: ["hors_dump"]}
    b = carte_afi.bilan(carte_afi.ecarts(dump, lots, zones, {1, 4}), dump, lots)
    assert b["statuts"] == {"disponible->non_disponible": 1} and b["par_type"]["absent_de_la_carte"] == 1


# ---------- outils de Dalila avec un relevé appliqué (vraie base, relevé créé puis supprimé) ----------

def _admin():
    return psycopg.connect(get_settings().conninfo(admin=True), autocommit=True)


@pytest.fixture
def releve_applique(base_disponible):
    """Relevé fictif sur des lots réels : lot 37 de Ras El Morj « attribué » sur la carte au prix de 77 Dt/m²,
    un autre lot de sa zone sans prix propre (prix de zone de la carte : 55), et un lot disponible du dump absent."""
    from sqlalchemy import text

    from app.db import get_engine
    with get_engine().connect() as c:
        zone = c.execute(text("SELECT zone_id::int FROM afi.lots WHERE lot_id = :l"), {"l": LOT_RAS_EL_MORJ_37}).scalar_one()
        voisin = c.execute(text("SELECT lot_id FROM afi.lots WHERE zone_id = :z AND lot_etape = 1 AND lot_id <> :l "
                                "AND lot_sup_lotis > 0 ORDER BY lot_id LIMIT 1"),
                           {"z": str(zone), "l": LOT_RAS_EL_MORJ_37}).scalar_one()
        absent = c.execute(text("SELECT l.lot_id FROM afi.lots l JOIN afi.zones z ON z.code_zone::text = l.zone_id "
                                "WHERE l.lot_etape = 1 AND z.zone_show = 1 AND z.code_zone <> :z AND l.lot_sup_lotis > 0 "
                                "ORDER BY l.lot_id LIMIT 1"), {"z": zone}).scalar_one()
    compte = f"test-carte-{uuid.uuid4().hex[:6]}"
    with _admin() as a:
        rid = a.execute("INSERT INTO assistant.releves_carte (source_url, demande_par, statut, fin_le, zones, lots) "
                        "VALUES ('https://carte.test/', %s, 'termine', now(), 1, 2) RETURNING id", (compte,)).fetchone()[0]
        a.execute("INSERT INTO assistant.carte_zones (releve_id, zone_id, nom, prix_dt_m2) VALUES (%s, %s, 'Z', 55)",
                  (rid, zone))
        a.execute("INSERT INTO assistant.carte_lots (releve_id, lot_id, zone_id, numero, etape, surface_m2, prix_dt_m2, "
                  "source) VALUES (%s, %s, %s, '37', 3, 3122, 77, 'geometrie'), (%s, %s, %s, NULL, 1, NULL, NULL, 'liste')",
                  (rid, LOT_RAS_EL_MORJ_37, zone, rid, voisin, zone))
        a.execute("UPDATE assistant.releves_carte SET applique_le = now(), applique_par = %s WHERE id = %s",
                  (compte, rid))
    afi.vider_caches()
    try:
        yield {"releve": rid, "zone": zone, "voisin": voisin, "absent": absent}
    finally:
        with _admin() as a:
            a.execute("DELETE FROM assistant.releves_carte WHERE id = %s", (rid,))
        afi.vider_caches()


def test_outils_lisent_la_carte_appliquee(releve_applique):
    r = details_lot(DetailsLotEntree(lot_id=LOT_RAS_EL_MORJ_37))
    lot = r.donnees.lot
    assert lot.statut is StatutLot.non_disponible and lot.code_etape == 3            # dump : 1 (disponible)
    assert lot.source_statut == lot.source_prix == "carte_publique"
    assert lot.prix_indicatif_dt_m2 == 77 and lot.prix_total_indicatif_dt == 77 * 3122   # surface du dump gardée
    prov = [p for p in r.provenance if p.table == "assistant.carte_lots"]
    assert prov and prov[0].url == "https://carte.test/" and str(LOT_RAS_EL_MORJ_37) in prov[0].ids
    assert r.donnees.zone.prix_indicatif_dt_m2 == 55                                  # prix de la zone sur la carte

    v = details_lot(DetailsLotEntree(lot_id=releve_applique["voisin"])).donnees.lot
    assert v.statut is StatutLot.disponible and v.prix_indicatif_dt_m2 == 55 and v.source_prix == "carte_publique"

    a = details_lot(DetailsLotEntree(lot_id=releve_applique["absent"])).donnees.lot
    assert a.statut is StatutLot.inconnu and a.source_statut == "dump"
    assert C.absent_carte_publique in a.avertissements and C.statut_inconnu in a.avertissements

    # La recherche de lots disponibles suit la carte : le lot 37 n'en fait plus partie, l'absent non plus
    trouves = chercher_lots(ChercherLotsEntree(zone_ids=[releve_applique["zone"]], statuts=[StatutLot.disponible],
                                               limite=50)).donnees.lots
    ids = {l.lot_id for l in trouves}
    assert LOT_RAS_EL_MORJ_37 not in ids and releve_applique["voisin"] in ids


def test_sans_releve_applique_zone_masquee_jamais_disponible(base_disponible):
    from sqlalchemy import text

    from app.db import get_engine
    with get_engine().connect() as c:
        lid = c.execute(text("SELECT l.lot_id FROM afi.lots l JOIN afi.zones z ON z.code_zone::text = l.zone_id "
                             "WHERE l.lot_etape = 1 AND z.zone_show = 0 ORDER BY l.lot_id LIMIT 1")).scalar_one()
    lot = details_lot(DetailsLotEntree(lot_id=lid)).donnees.lot
    assert lot.statut is StatutLot.inconnu and C.zone_non_publiee in lot.avertissements


def test_script_releve_ecrit_le_bilan_sans_appliquer(base_disponible):
    from scripts import relever_carte
    base = "https://carte.test/"
    reponses = {
        base + "apps-lots.php": [{"ZONE_ID": "932119", "ZONE_NAME_FR": "Ras El Morj", "ZONE_PRIX": "60"}],
        base + "data/lots.php": [],
        base + "data/lots_kml.php?zone_id=932119": _geo({"ZONE_ID": 932119, "LOT_ID": LOT_RAS_EL_MORJ_37,
                                                         "LOT_NUM": 37, "LOT_ETAPE": 3, "LOT_PRIX": 60}),
    }
    par = f"test-script-{uuid.uuid4().hex[:6]}"
    res = relever_carte.executer(base, par, pause_s=0, lire=reponses.__getitem__)
    try:
        assert res["ok"] and res["lots"] == 1 and res["bilan"]["statuts"] == {"disponible->non_disponible": 1}
        assert res["bilan"]["par_type"]["absent_de_la_carte"] > 0                  # tous les autres lots proposés
        with _admin() as a:
            r = a.execute("SELECT statut, applique_le, bilan FROM assistant.releves_carte WHERE id = %s",
                          (res["releve"],)).fetchone()
        assert r[0] == "termine" and r[1] is None and r[2]["lots_carte"] == 1       # jamais appliqué par le script
        # Échec noté avec sa raison
        echec = relever_carte.executer(base, par, pause_s=0, lire=lambda u: (_ for _ in ()).throw(ValueError("x")))
        assert echec == {"releve": echec["releve"], "ok": False, "erreur": "x"}
    finally:
        with _admin() as a:
            a.execute("DELETE FROM assistant.releves_carte WHERE demande_par = %s", (par,))
