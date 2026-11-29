"""Étude remise après l'entretien (/etude) : faits venus des outils avec leur source, HTML échappé, aucune identité.

Les outils sont simulés (réponses fixes) : on vérifie la construction et la page, pas le contenu des sources.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.processing import etude

pytestmark = pytest.mark.usefixtures("base_disponible")
client = TestClient(app)


class _Sortie:
    def __init__(self, d):
        self.d = d

    def model_dump(self, mode="json"):
        return self.d


@pytest.fixture
def outils(monkeypatch):
    appels = []

    def executer(nom, args):
        appels.append((nom, args))
        if nom == "avantages":
            return _Sortie({"donnees": {"orientation": [
                {"organisation": "APII", "role": "octroi_avantages", "citation": "Phrase <b>exacte</b>", "url": "https://apii.test/a", "date_source": "2026-11-27"},
                {"organisation": "APII", "role": "accompagnement", "citation": "Accompagnement gratuit", "url": "https://apii.test/p", "date_source": None}],
                "incitations": [{"intitule": "Réseau National des Pépinières", "extrait": "x", "organisme": "APII", "url": "javascript:alert(1)", "date_source": None}]},
                "avertissements": [{"code": "texte_non_relu"}]})
        if nom == "chercher_lots":
            return _Sortie({"donnees": {"lots": [{"numero": "12", "zone_nom": "Sfax Thyna", "surface_m2": 3100, "prix_indicatif_dt_m2": 70,
                                                  "prix_total_indicatif_dt": 217000, "statut": "disponible", "distance_equipement_km": 8.5,
                                                  "equipement_nom": "Port de Sfax"}], "total_correspondants": 1},
                            "avertissements": [{"code": "prix_indicatif"}]})
        if nom == "demarches_administratives":
            return _Sortie({"donnees": {"fiches": [{"titre": "Étude d'impact", "organismes": ["ANPE"], "url": "http://www.sicad.gov.tn/x", "date_source": "2026-10-23"}]},
                            "avertissements": [{"code": "donnee_non_fraiche"}]})
        raise AssertionError(nom)
    monkeypatch.setattr(etude, "executer", executer)
    return appels


def test_etude_avec_terrain_et_demarches(outils):
    e = etude.construire({"profil": "J'ai déjà une entreprise", "secteur": "industrie", "activite": "huile d'olive",
                          "stade": "pret", "gouvernorat": "Sfax", "investissement_dt": "800000 DT", "besoin_terrain": "oui",
                          "surface_m2": "3000", "budget_terrain_dt": "400000", "proximite": "port", "rejets": "oui"})
    av = dict(outils)["avantages"]
    assert av["secteur"] == "industrie" and av["investissement_dt"] == 800000
    lots = dict(outils)["chercher_lots"]
    assert lots == {"gouvernorat": "Sfax", "surface_min_m2": 3000, "budget_max_dt": 400000, "activite": "huile d'olive",
                    "limite": 5, "pres_de": "port", "distance_max_km": etude.RAYON_KM, "tri": "distance_equipement"}
    assert [s.code for s in e.sections] == ["organismes", "accompagnement", "terrains", "demarches"]
    assert ("Dans quel secteur ?", "Industrie") in e.projet and ("Quelle surface de terrain ?", "3000 m²") in e.projet
    terrains = e.sections[2].elements[0]
    assert terrains.titre == "Lot 12 — Sfax Thyna" and "217000 DT" in terrains.texte and "8.5 km" in terrains.texte


def test_sans_terrain_ni_rejets_pas_de_recherche_de_lots(outils):
    e = etude.construire({"profil": "premiere_entreprise", "secteur": "services", "stade": "idee", "besoin_terrain": "non"})
    assert [n for n, _ in outils] == ["avantages"]
    assert "terrains" not in [s.code for s in e.sections]


def test_page_echappee_et_liens_surs(outils):
    r = client.get("/etude", params={"langue": "fr", "r.secteur": "industrie", "r.besoin_terrain": "oui",
                                     "r.activite": "<script>alert(1)</script>", "r.gouvernorat": "Sfax"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "<script>alert(1)</script>" not in r.text and "&lt;script&gt;" in r.text
    assert "Phrase &lt;b&gt;exacte&lt;/b&gt;" in r.text and "javascript:alert" not in r.text
    assert 'href="https://apii.test/a"' in r.text and "Source" in r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert "13/11/2026" in r.text                                   # date de l'instantané des prix
    assert "Extraits tirés automatiquement" in r.text               # avertissement dit en clair


def test_etapes_seulement_pour_les_sections_presentes(outils):
    r = client.get("/etude", params={"r.secteur": "services", "r.stade": "idee", "r.besoin_terrain": "non"})
    assert "demandez à Dalila de préparer la demande d" not in r.text and "vérifiez la fiche officielle" not in r.text
    assert "Contactez les organismes cités" in r.text


def test_page_en_arabe(outils):
    r = client.get("/etude", params={"langue": "ar", "r.secteur": "industrie"})
    assert 'dir="rtl"' in r.text and "دراسة مشروعك" in r.text
