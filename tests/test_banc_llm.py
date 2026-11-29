"""Tests hors ligne du banc LLM : aucun appel réseau, un faux client renvoie de vrais objets google.genai."""
import json

import pytest

genai_types = pytest.importorskip("google.genai.types")

from scripts.banc_llm_gemini import Banc, declarations, executer_outil  # noqa: E402


def test_declarations_valides_et_autonomes():
    decl = declarations()
    assert [d.name for d in decl] == ["chercher_lots", "details_lot", "details_zone", "comparer_lots", "lots_proches",
                                      "avantages", "services_afi", "demarche", "guider_service",
                                      "preparer_demande", "noter_besoin", "regles_zone",
                                      "demarches_administratives", "connaissances_afi", "poser_questions", "entretien"]
    for d in decl:
        assert "$ref" not in json.dumps(d.parameters_json_schema)


def test_argument_invalide_renvoye_au_modele_sans_exception():
    r = executer_outil("chercher_lots", {"limite": 1000, "sql": "DROP TABLE afi.lots"})
    assert r["erreur"] == "arguments_invalides"
    assert executer_outil("supprimer_tout", {})["erreur"] == "outil_inconnu"


def test_erreur_de_validation_serialisable_en_json():
    # Cas réel du 26/11 : « près du port » sans rayon -> erreur de validateur (ValueError dans le contexte)
    r = executer_outil("chercher_lots", {"pres_de": "port"})
    assert r["erreur"] == "arguments_invalides"
    assert "distance_max_km" in json.dumps(r, ensure_ascii=False)


class _FauxModeles:
    def __init__(self, reponses, en_panne=()):
        self.reponses = list(reponses)
        self.appels = []
        self.en_panne = set(en_panne)
        self.modeles_appeles = []

    def generate_content(self, model, contents, config):
        self.modeles_appeles.append(model)
        if model in self.en_panne:
            raise RuntimeError("503 UNAVAILABLE")
        self.appels.append(list(contents))
        return self.reponses.pop(0)


class _FauxClient:
    def __init__(self, reponses, en_panne=()):
        self.models = _FauxModeles(reponses, en_panne)


def test_repli_sur_le_modele_suivant():
    client = _FauxClient([_reponse(genai_types.Part.from_text(text="ok"))], en_panne={"principal"})
    banc = Banc(client, "principal", journal=lambda _l: None, modeles_repli=["secours"])
    assert banc.poser("bonjour") == "ok"
    assert client.models.modeles_appeles == ["principal", "secours"] and banc.modele_utilise == "secours"


def test_tous_les_modeles_en_panne_message_court():
    client = _FauxClient([], en_panne={"a", "b"})
    banc = Banc(client, "a", journal=lambda _l: None, modeles_repli=["b"])
    r = banc.poser("bonjour")
    assert r.startswith("[modèle indisponible") and "Traceback" not in r
    assert banc.historique == []              # la question échouée n'encombre pas la suite


def _reponse(*parts):
    return genai_types.GenerateContentResponse(
        candidates=[genai_types.Candidate(content=genai_types.Content(role="model", parts=list(parts)))])


@pytest.mark.usefixtures("base_disponible")
def test_boucle_appelle_l_outil_puis_repond():
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="details_lot", args={"lot_id": 7079})),
        _reponse(genai_types.Part.from_text(text="Le lot 37 fait 3122 m².")),
    ])
    journal = []
    banc = Banc(client, "faux-modele", journal=journal.append)
    assert banc.poser("Fiche du lot identifiant 7079 ?") == "Le lot 37 fait 3122 m²."
    assert len(journal) == 1 and journal[0].startswith("  -> details_lot")
    # Le 2e appel au modèle contient la réponse de l'outil avec les vraies données
    dernier = client.models.appels[1][-1]
    reponse_outil = dernier.parts[0].function_response
    assert reponse_outil.name == "details_lot"
    assert reponse_outil.response["donnees"]["lot"]["surface_m2"] == 3122
    # Contrôle des balises : celle de l'outil est acceptée, une balise inventée est signalée
    assert banc.balises_inventees("[[LOT:7079:Lot 37 - Ras El Morj Monastir]]") == []
    assert banc.balises_inventees("Voir [[LOT:7079]]") == ["[[LOT:7079]]"]


def _texte(txt):
    return _reponse(genai_types.Part.from_text(text=txt))


@pytest.mark.usefixtures("base_disponible")
def test_controle_sur_toute_la_conversation_pas_seulement_le_dernier_tour():
    """Une réponse sans nouvel appel d'outil peut reprendre un résultat du tour précédent."""
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="details_lot", args={"lot_id": 7079})),
        _texte("Le lot 37 fait 3122 m²."),
        _texte("Son prix total indicatif est de 218540 DT."),          # aucun outil appelé dans ce tour
    ])
    banc = Banc(client, "faux", journal=lambda _l: None)
    banc.poser("Fiche du lot identifiant 7079 ?")
    assert banc.poser("et son prix ?") == "Son prix total indicatif est de 218540 DT."
    assert banc.controler("et son prix ?", "Son prix total indicatif est de 218540 DT.")["ok"]
    assert len(client.models.appels) == 3                            # aucune correction demandée


def test_une_seule_correction_demandee_quand_le_contact_est_invente():
    client = _FauxClient([_texte("Contactez-nous : 18, Rue 8011, Charguia, +216 71 785 233"),
                          _texte("Je n'ai pas d'adresse à vous donner pour le moment.")])
    banc = Banc(client, "faux", journal=lambda _l: None)
    assert banc.poser("où est l'AFI ?") == "Je n'ai pas d'adresse à vous donner pour le moment."
    envoye = client.models.appels[1][-1].parts[0].text
    assert envoye.startswith("Contrôle automatique") and "8011" in envoye


def test_la_correction_n_est_demandee_qu_une_fois_meme_si_le_defaut_persiste():
    client = _FauxClient([_texte("Appelez le +216 71 785 233"), _texte("Appelez le +216 71 785 366")])
    banc = Banc(client, "faux", journal=lambda _l: None)
    assert banc.poser("contact ?") == "Appelez le +216 71 785 366"      # 2 appels au modèle, pas plus
    assert len(client.models.appels) == 2


def test_message_technique_du_banc_pas_controle():
    banc = Banc(_FauxClient([]), "faux", journal=lambda _l: None)
    assert banc.controler("q", "[modèle indisponible : a HTTP 429 — réessayer plus tard]")["ok"]


@pytest.mark.parametrize("brut", [
    # Cas réel fr-spatial-1 (simulation DATA2 du 28/11/2026)
    "[Langue du message de l'utilisateur : français]\n\nPourriez-vous préciser la zone ?",
    # Consigne complète recopiée (elle contient des balises [[...]])
    "[Langue du message de l'utilisateur : français : rédige toute la réponse en français. Seuls les noms propres "
    "et les balises [[...]] restent tels quels ; pas de lien ni de code interne dans la réponse.]\n"
    "Pourriez-vous préciser la zone ?",
    "Pourriez-vous préciser la zone ? [Langue du message de l'utilisateur : français]",
])
def test_consigne_de_langue_jamais_recopiee_dans_la_reponse(brut):
    banc = Banc(_FauxClient([_texte(brut)]), "faux", journal=lambda _l: None)
    r = banc.poser("Quels lots se trouvent dans les limites de la zone indiquée ?")
    assert r == "Pourriez-vous préciser la zone ?"


@pytest.mark.usefixtures("base_disponible")
def test_numero_de_lot_jamais_envoye_comme_identifiant():
    """Cas réels conn-27 et trou-11 (28/11) : details_lot(lot_id=37) pour « le lot 37 de Ras El Morj »."""
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="details_lot", args={"lot_id": 37})),
        _texte("Pouvez-vous préciser la zone ?"),
    ])
    banc = Banc(client, "faux", journal=lambda _l: None)
    banc.poser("Le lot 37 de Ras El Morj est-il disponible ?")
    assert banc.dernier_tour[0]["erreur"] == "identifiant_de_lot_inconnu"
    renvoye = client.models.appels[1][-1].parts[0].function_response.response
    assert "numero" in renvoye["detail"] and "THYNA" not in json.dumps(renvoye, ensure_ascii=False)


@pytest.mark.usefixtures("base_disponible")
def test_identifiant_fourni_par_un_outil_accepte():
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="details_lot",
                                                     args={"numero": "37", "zone_id": 932119})),
        _reponse(genai_types.Part.from_function_call(name="comparer_lots", args={"lot_ids": [7079, 7079]})),
        _texte("Comparaison faite."),
    ])
    banc = Banc(client, "faux", journal=lambda _l: None)
    banc.poser("Compare le lot 37 de Ras El Morj avec lui-même")
    assert [x["erreur"] for x in banc.dernier_tour] == [None, None]


@pytest.mark.usefixtures("base_disponible")
def test_identifiant_ecrit_par_l_utilisateur_accepte():
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="details_lot", args={"lot_id": 7079})),
        _texte("Voici le lot."),
    ])
    banc = Banc(client, "faux", journal=lambda _l: None)
    banc.poser("Fiche du lot identifiant 7079 ?")
    assert banc.dernier_tour[0]["erreur"] is None


@pytest.mark.usefixtures("base_disponible")
def test_chiffre_de_l_ancien_regime_corrige():
    """trou-27 (28/11) : primes de l'ancien code présentées comme applicables."""
    from app.processing.avantages import SourcePassagesOrganismes, brancher_source
    from app.processing.schemas import Incitation

    class Source:
        def rechercher(self, question, organisations, limite=5):
            return [Incitation(intitule="Prime", extrait="Prime de 37 % selon la loi n°93-120", organisme="APIA",
                               url="https://example.org/ancien", document=None, page=None, date_source=None,
                               regime_ancien=True),
                    Incitation(intitule="Prime", extrait="Prime de 15 % (loi 2016-71)", organisme="APIA",
                               url="https://example.org/actuel", document=None, page=None, date_source=None)]
    brancher_source(Source())
    try:
        client = _FauxClient([
            _reponse(genai_types.Part.from_function_call(name="avantages", args={"secteur": "agriculture"})),
            _texte("La prime est de 37 %."),
            _texte("La prime actuelle est de 15 %."),
        ])
        banc = Banc(client, "faux", journal=lambda _l: None)
        assert banc.poser("Quelles primes pour l'élevage ?") == "La prime actuelle est de 15 %."
        envoye = client.models.appels[2][-1].parts[0].text
        assert envoye.startswith("Contrôle automatique") and "93-120" in envoye and "37" in envoye
    finally:
        brancher_source(SourcePassagesOrganismes())


def test_delai_total_par_question_borne():
    """trou-39 (70,7 s) et trou-40 (45,3 s) le 28/11 : BNF2 demande au plus 35 s."""
    temps = iter([0.0, 1.0, 31.0, 31.0, 31.0])
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="services_afi", args={})),
        _texte("jamais envoyé"),
    ])
    banc = Banc(client, "faux", journal=lambda _l: None, delai_question_s=30, horloge=lambda: next(temps))
    r = banc.poser("bonjour")
    assert r.startswith("[arrêt") and "30 s" in r
    assert len(client.models.appels) == 1                    # pas de 2e appel une fois le délai dépassé
    assert banc.historique == []                              # la question interrompue n'encombre pas la suite


def test_chaque_appel_recoit_le_temps_restant():
    vus = []

    class Modeles(_FauxModeles):
        def generate_content(self, model, contents, config):
            vus.append(config.http_options.timeout)
            return super().generate_content(model, contents, config)

    client = _FauxClient([_texte("ok")])
    client.models = Modeles([_texte("ok")])
    temps = iter([0.0, 12.0, 12.0, 12.0])
    banc = Banc(client, "faux", journal=lambda _l: None, delai_question_s=30, horloge=lambda: next(temps))
    assert banc.poser("bonjour") == "ok"
    assert vus == [18000]                                      # 30 s - 12 s écoulées, en millisecondes


@pytest.mark.parametrize("ecoule, attendus", [
    (0.0, [(14000, "14"), (14000, "14"), (30000, "30")]),     # essais bornés tant qu'un repli reste
    (22.0, [(8000, "10"), (8000, "10"), (8000, "10")]),       # moins de 10 s restantes : jamais d'échéance < 10 s
])
def test_echeance_annoncee_au_serveur_jamais_sous_10_s(ecoule, attendus, caplog):
    """29/11 : « 400 Manually set deadline 9s is too short » rejetait les 3 modèles en fin de budget."""
    vus = []

    class Modeles(_FauxModeles):
        def generate_content(self, model, contents, config):
            o = config.http_options
            vus.append((o.timeout, o.headers["X-Server-Timeout"]))
            raise RuntimeError("modèle muet")

    client = _FauxClient([_texte("jamais")])
    client.models = Modeles([_texte("jamais")])
    temps = iter([0.0, ecoule, ecoule, ecoule])
    banc = Banc(client, "un", modeles_repli=["deux", "trois"], journal=lambda _l: None, delai_question_s=30,
                horloge=lambda: next(temps))
    assert banc.poser("bonjour").startswith("[modèle indisponible")
    assert vus == attendus
    assert "modèle muet" in caplog.text                       # la cause reste dans le journal du serveur


def test_arabizi_avec_lettres_arabes_corrige_une_fois():
    from app.langue.client import consigne_langue

    client = _FauxClient([_texte("nejem n3awnek f il ma3loumet elli تخص l'AFI"),
                          _texte("nejem n3awnek f il ma3loumet mta3 l'AFI")])
    banc = Banc(client, "faux", journal=lambda _l: None, langue_de=lambda t: consigne_langue(t, service=False))
    assert banc.poser("chnowa el 5adamet mta3 l'AFI ?") == "nejem n3awnek f il ma3loumet mta3 l'AFI"
    envoye = client.models.appels[1][-1].parts[0].text
    assert envoye.startswith("Contrôle automatique") and "تخص" in envoye


def test_reponse_en_arabe_pas_corrigee_quand_le_message_est_en_lettres_arabes():
    from app.langue.client import consigne_langue

    client = _FauxClient([_texte("مرحبا، كيف نجم نعاونك؟")])
    banc = Banc(client, "faux", journal=lambda _l: None, langue_de=lambda t: consigne_langue(t, service=False))
    assert banc.poser("شنوة الخدمات متاع الوكالة؟") == "مرحبا، كيف نجم نعاونك؟"
    assert len(client.models.appels) == 1


def test_donnees_personnelles_jamais_envoyees_au_llm():
    client = _FauxClient([_texte("D'accord, saisissez vos coordonnées sur la page du formulaire.")])
    banc = Banc(client, "faux", journal=lambda _l: None)
    banc.poser("esmi Ahmed Test, CIN 01234567, tel 99 000 000, 7adherli el talab")
    envoye = client.models.appels[0][0].parts[0].text
    assert "Ahmed" not in envoye and "01234567" not in envoye and "99 000 000" not in envoye
    assert "[nom masqué]" in envoye and "7adherli el talab" in envoye
    assert banc.donnees_masquees == ("identite", "telephone", "nom")
    assert "01234567" not in str(banc.historique)
