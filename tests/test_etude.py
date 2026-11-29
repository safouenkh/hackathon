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
                "incitations": [{"intitule": "Réseau National des Pépinières", "extrait": "Une structure qui accueille et accompagne les nouveaux créateurs dans les régions.", "organisme": "APII", "url": "javascript:alert(1)", "date_source": None}]},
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
    assert [n for n, _ in outils] == ["avantages", "avantages"]          # avantages, puis pépinières (1re entreprise, idée)
    assert "pépinière" in outils[1][1]["question"]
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
    assert "recopiés automatiquement des sites officiels" in r.text   # avertissement dit en clair


def test_etapes_seulement_pour_les_sections_presentes(outils):
    r = client.get("/etude", params={"r.secteur": "services", "r.stade": "idee", "r.besoin_terrain": "non"})
    assert "demandez à Dalila de préparer la demande d" not in r.text and "vérifiez la fiche officielle" not in r.text
    assert "Contactez les organismes cités" in r.text


def test_page_en_arabe(outils):
    r = client.get("/etude", params={"langue": "ar", "r.secteur": "industrie"})
    assert 'dir="rtl"' in r.text and "دراسة مشروعك" in r.text


# ---------- retours de Safouen du 29/11 (essai réel : jeune diplômé, pêche, idée) ----------

def test_tableaux_et_listes_des_sources_rendus_et_echappes():
    from app.api.etude import extrait_html
    h = extrait_html("| Projet | Coût |\n|---|---|\n| Barque <b> | 135720 DT |\n\n- Pêche côtière;\n- **Aquaculture**")
    assert "<table>" in h and "<th>Projet</th>" in h and "<td>135720 DT</td>" in h and "|" not in h
    assert "<li>Pêche côtière;</li>" in h and "<strong>Aquaculture</strong>" in h
    assert "&lt;b&gt;" in h and "<b>" not in h                          # texte de la source échappé
    long = "| a | b |\n|---|---|\n" + "\n".join(f"| {i} | x |" for i in range(20))
    assert extrait_html(long).count("<tr>") == 1 + 6 and extrait_html(long).endswith("<p>…</p>")   # coupé par lignes


def test_extraits_de_navigation_ecartes_et_coupure_signalee():
    assert etude.nettoyer("06/01/2025\n\nLire la suite...") is None
    assert etude.nettoyer("ur la réalisation du projet par la facilitation des procédures administratives").startswith("…ur")
    t = etude.nettoyer("Conditions d'adhésion : les étudiants diplômés de l'enseignement supérieur.\n\nLire la Suite")
    assert t == "Conditions d'adhésion : les étudiants diplômés de l'enseignement supérieur."


def test_pepinieres_cherchees_et_avertissements_internes_caches(monkeypatch):
    appels = []

    def executer(nom, args):
        appels.append((nom, args))
        pep = "pépinière" in (args.get("question") or "")
        inc = [{"intitule": "Pépinières d'entreprise", "document": "Pépinières d'entreprises", "organisme": "APIA",
                "url": "https://www.apia.test/pepinieres", "date_source": "2026-11-27",
                "extrait": "La pépinière d'entreprise agricole accueille les diplômés porteurs de projets en création."},
               {"intitule": "Brochure du réseau", "document": "Pépinières d'entreprises", "organisme": "APIA",
                "url": "https://www.apia.test/pepinieres", "date_source": "2026-11-27",
                "extrait": "Veuillez consulter la brochure du réseau national des pépinières des entreprises agricoles."}] if pep else [
               {"intitule": "(Selon les exigences de la loi n°2016-71)", "document": "Pêche et aquaculture", "organisme": "APIA",
                "url": "https://www.apia.test/peche", "date_source": "2026-11-27",
                "extrait": "| Projet | Coût |\n|---|---|\n| Construction d'une barque de pêche côtière | 135720 DT |"}]
        return _Sortie({"donnees": {"orientation": [{"organisation": "APIA", "role": "octroi_avantages", "citation": "c",
                                                     "url": "https://www.apia.test/", "date_source": None}],
                                    "incitations": inc},
                        "avertissements": [{"code": c} for c in ("regime_ancien", "nationalite_a_preciser", "montant_a_preciser",
                                                                  "texte_non_relu")]})
    monkeypatch.setattr(etude, "executer", executer)
    e = etude.construire({"profil": "premiere_entreprise", "secteur": "peche", "stade": "idee", "diplome": "oui",
                          "accompagnement": "financement"})
    questions = [a["question"] for _, a in appels]
    assert any("pépinière" in q for q in questions) and any("financement" in q for q in questions)
    acc = next(s for s in e.sections if s.code == "accompagnement")
    carte = acc.elements[0]
    assert carte.titre == "Pépinières d'entreprises" and len(carte.extraits) == 2
    assert carte.diplome == "La pépinière d'entreprise agricole accueille les diplômés porteurs de projets en création"
    org_el = next(s for s in e.sections if s.code == "organismes").elements
    assert org_el[0].titre == "APIA" and org_el[0].texte == "c"          # pourquoi cet organisme
    org = org_el[1]
    assert org.titre == "Pêche et aquaculture" and org.extraits[0][0] is None     # titre coupé « (Selon… » écarté
    assert ("Dans quel gouvernorat souhaitez-vous vous installer ?", None) in e.projet   # non précisé, jamais deviné
    from app.api.etude import rendre
    h = rendre(e, "n")
    assert "Non précisé" in h and "ancien code" not in h and "Investisseur étranger" not in h
    assert "dépend du coût total du projet" in h and "<table>" in h and "En bref" in h
