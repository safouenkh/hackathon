"""Formulaire rempli depuis le chat (demande du 29/11, « aaweni bech na3mer demande d'acquisition »).

L'agent pose les questions (carte), puis preparer_demande reçoit les réponses (champs) et rend le lien de la page
préremplie. Seuls les champs « projet » du formulaire sont acceptés, contrôlés comme à l'envoi ; jamais de contact.
"""
from urllib.parse import parse_qsl, urlsplit

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.processing.registre import executer

pytestmark = pytest.mark.usefixtures("base_disponible")
PARCOURS = "acquisition-developpement-regional"


@pytest.fixture
def client_api():
    return TestClient(app)


def _preparer(champs):
    return executer("preparer_demande", {"service": "acquisition", "parcours": PARCOURS, "champs": champs})


def _formulaire(r, langue="fr"):
    return next(f for f in r.donnees.formulaires_preremplis if f.langue == langue)


def test_champs_du_chat_dans_le_lien_et_les_valeurs():
    r = _preparer({"nature": "creation", "puissance_kva": "250", "consommation_eau": "12",
                   "residus_solides": "Cartons d'emballage"})
    f = _formulaire(r)
    assert f.valeurs["nature"] == "creation" and f.valeurs["puissance_kva"] == "250"
    params = parse_qsl(urlsplit(f.url_page).query)
    assert ("c.nature", "creation") in params and ("c.residus_solides", "Cartons d'emballage") in params
    restants = {c.code for c in f.champs_projet_a_completer}
    assert "nature" not in restants and "regime" in restants
    assert not [a for a in r.avertissements if a.code.value == "valeur_refusee"]


def test_sans_reponse_du_chat_l_outil_demande_de_poser_les_questions():
    codes = [(a.code.value, a.detail) for a in _preparer({}).avertissements]
    assert ("questions_a_poser", PARCOURS) in codes
    assert "questions_a_poser" not in [a.code.value for a in _preparer({"nature": "creation"}).avertissements]


def test_libelle_d_un_choix_converti_en_valeur_officielle():
    r = _preparer({"regime": "Totalement exportateur", "nature": "توسيع"})
    f = _formulaire(r)
    assert f.valeurs["regime"] == "totalement_exportateur" and f.valeurs["nature"] == "extension"


@pytest.mark.parametrize("code, valeur", [
    ("nombre_emplois", "beaucoup"),          # nombre attendu
    ("nature", "Achat"),                     # choix inconnu
    ("declaration_date", "demain"),          # date attendue
    ("nom_promoteur", "Ali"),                # champ inconnu ou de contact
    ("cin", "01234567"),                     # jamais enregistrée
])
def test_valeur_refusee_ecartee_avec_avertissement(code, valeur):
    r = _preparer({code: valeur, "puissance_kva": "100"})
    f = _formulaire(r)
    assert code not in f.valeurs and f.valeurs["puissance_kva"] == "100"
    assert f"c.{code}" not in f.url_page
    assert ("valeur_refusee", code) in [(a.code.value, a.detail) for a in r.avertissements]


def test_champs_a_completer_donnent_type_et_choix_pour_la_carte():
    f = _formulaire(_preparer({}))
    nature = next(c for c in f.champs_projet_a_completer if c.code == "nature")
    assert nature.type == "choix_unique" and nature.choix == ["Création", "Extension", "Transfert"]
    f_ar = _formulaire(_preparer({}), "ar")
    assert next(c for c in f_ar.champs_projet_a_completer if c.code == "nature").choix == ["احداث", "توسيع", "تحويل"]


def test_page_formulaire_lit_les_champs_du_lien(client_api):
    url = _formulaire(_preparer({"nature": "transfert", "puissance_kva": "80"})).url_page
    chemin = urlsplit(url)
    r = client_api.get(f"/api/formulaires/{chemin.path.rsplit('/', 1)[1]}?{chemin.query}")
    assert r.status_code == 200
    champs = {c["code"]: c for s in r.json()["sections"] for c in s["champs"]}
    assert champs["nature"]["valeur"] == "transfert" and champs["nature"]["origine_valeur"] == "conversation"
    assert champs["puissance_kva"]["valeur"] == "80"


def test_page_formulaire_ignore_un_champ_refuse_du_lien(client_api):
    r = client_api.get(f"/api/formulaires/{PARCOURS}?langue=fr&c.nature=Achat&c.puissance_kva=90")
    assert r.status_code == 200
    champs = {c["code"]: c for s in r.json()["sections"] for c in s["champs"]}
    assert champs["nature"]["valeur"] is None and champs["puissance_kva"]["valeur"] == "90"
