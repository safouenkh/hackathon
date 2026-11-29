"""Carte interactive pilotée par Dalila : action déduite des outils du tour (jamais du texte du modèle)."""
from app.conversation.carte import action_carte

PUBLIQUES = {932119, 930301}


def _lot(lot_id, zone_id, numero="1"):
    return {"lot_id": lot_id, "zone_id": zone_id, "numero": numero}


def test_lot_precis_montre_sa_zone_et_le_lot():
    appels = [{"outil": "details_lot", "resultat": {"donnees": {"lot": _lot(7079, 932119, "37")}}}]
    assert action_carte(appels, PUBLIQUES) == {"zone_id": 932119, "lot_ids": [7079], "focus": 7079}


def test_dernier_outil_du_tour_l_emporte_et_lots_de_la_meme_zone():
    appels = [
        {"outil": "details_zone", "resultat": {"donnees": {"zone": {"zone_id": 930301}}}},
        {"outil": "chercher_lots", "resultat": {"donnees": {"lots": [
            _lot(1, 932119), _lot(2, 930301), _lot(3, 932119)]}}}]
    assert action_carte(appels, PUBLIQUES) == {"zone_id": 932119, "lot_ids": [1, 3], "focus": 1}


def test_zone_seule_comparaison_et_cas_sans_carte():
    zone = [{"outil": "details_zone", "resultat": {"donnees": {"zone": {"zone_id": 930301}}}}]
    assert action_carte(zone, PUBLIQUES) == {"zone_id": 930301, "lot_ids": [], "focus": None}
    comparer = [{"outil": "comparer_lots", "resultat": {"donnees": {"lignes": [{"lot": _lot(5, 930301)}, {"lot": _lot(6, 930301)}]}}}]
    assert action_carte(comparer, PUBLIQUES)["lot_ids"] == [5, 6]
    # zone masquée sur la carte publique, lot orphelin, outil en erreur, aucun outil de lot : pas d'action
    assert action_carte([{"outil": "details_lot", "resultat": {"donnees": {"lot": _lot(9, 999999)}}}], PUBLIQUES) is None
    assert action_carte([{"outil": "details_lot", "resultat": {"donnees": {"lot": _lot(9, None)}}}], PUBLIQUES) is None
    assert action_carte([{"outil": "details_lot", "erreur": "x", "resultat": {"donnees": {"lot": _lot(7079, 932119)}}}], PUBLIQUES) is None
    assert action_carte([{"outil": "demarche", "resultat": {"donnees": {}}}], PUBLIQUES) is None
    assert action_carte([], PUBLIQUES) is None
