"""Entretien guidé (demande du 29/11) : questions choisies par le code selon les réponses, 10 au plus, puis étude.

Logique testée sur une petite banque en mémoire ; l'outil complet sur la vraie banque (migration 0017).
"""
from urllib.parse import parse_qsl, urlsplit

import pytest

from app.processing.entretien import condition_remplie, normaliser, prochaines

Q = [
    {"code": "profil", "priorite": 1, "type": "choix", "condition": {}, "libelles": {"fr": "Profil ?"},
     "choix": [{"valeur": "premiere", "libelles": {"fr": "Première entreprise", "ar": "مؤسستي الأولى"}},
               {"valeur": "existante", "libelles": {"fr": "Entreprise existante"}}], "unite": None},
    {"code": "stade", "priorite": 2, "type": "choix", "condition": {}, "libelles": {"fr": "Stade ?"},
     "choix": [{"valeur": "idee", "libelles": {"fr": "Idée"}}, {"valeur": "pret", "libelles": {"fr": "Prêt"}}],
     "unite": None},
    {"code": "cout", "priorite": 3, "type": "nombre", "unite": "DT", "condition": {"code": "stade", "sauf": ["idee"]},
     "libelles": {"fr": "Coût ?"}, "choix": []},
    {"code": "aide", "priorite": 4, "type": "choix_multiple", "unite": None,
     "condition": {"tous": [{"code": "profil", "parmi": ["premiere"]}, {"code": "stade", "parmi": ["idee"]}]},
     "libelles": {"fr": "Appui ?"}, "choix": [{"valeur": "plan", "libelles": {"fr": "Plan"}},
                                             {"valeur": "fonds", "libelles": {"fr": "Fonds"}}]},
    {"code": "activite", "priorite": 5, "type": "texte", "condition": {}, "libelles": {"fr": "Activité ?"},
     "choix": [], "unite": None},
]


def test_condition_indecidable_tant_que_la_reponse_manque():
    assert condition_remplie({}, {}) is True
    assert condition_remplie({"code": "stade", "sauf": ["idee"]}, {}) is None
    assert condition_remplie({"code": "stade", "sauf": ["idee"]}, {"stade": "pret"}) is True
    assert condition_remplie({"code": "stade", "parmi": ["idee"]}, {"stade": "pret"}) is False
    assert condition_remplie({"un_de": [{"code": "a", "parmi": ["x"]}, {"code": "b", "parmi": ["y"]}]}, {"a": "x"}) is True
    assert condition_remplie({"tous": [{"code": "a", "parmi": ["x"]}, {"code": "b", "parmi": ["y"]}]}, {"a": "z"}) is False
    assert condition_remplie({"code": "proximite", "parmi": ["port"]}, {"proximite": ["port", "gare"]}) is True


def test_premiere_carte_puis_questions_selon_les_reponses():
    assert [q["code"] for q in prochaines(Q, {}, [])] == ["profil", "stade"]     # « coût » attend « stade »
    assert [q["code"] for q in prochaines(Q, {"profil": "premiere", "stade": "idee"}, [])] == ["aide", "activite"]
    r1 = {"profil": "premiere", "stade": "idee", "activite": "pâtisserie"}
    assert [q["code"] for q in prochaines(Q, r1, [])] == ["aide"]                       # pas de coût pour une idée
    r2 = {"profil": "existante", "stade": "pret", "activite": "textile"}
    assert [q["code"] for q in prochaines(Q, r2, [])] == ["cout"]
    assert prochaines(Q, r2 | {"cout": "200000"}, []) == []                               # fini


def test_une_question_en_attente_bloque_les_moins_prioritaires():
    """Cas réel du 29/11 : la surface (dépend du besoin de terrain) n'était jamais posée, le quota partait ailleurs."""
    banque = [
        {"code": "besoin", "priorite": 1, "type": "choix", "condition": {}, "libelles": {"fr": "Terrain ?"}, "unite": None,
         "choix": [{"valeur": "oui", "libelles": {"fr": "Oui"}}, {"valeur": "non", "libelles": {"fr": "Non"}}]},
        {"code": "surface", "priorite": 2, "type": "nombre", "condition": {"code": "besoin", "parmi": ["oui"]},
         "libelles": {"fr": "Surface ?"}, "choix": [], "unite": "m²"},
        {"code": "export", "priorite": 3, "type": "texte", "condition": {}, "libelles": {"fr": "Export ?"}, "choix": [], "unite": None},
    ]
    assert [q["code"] for q in prochaines(banque, {}, [])] == ["besoin"]
    assert [q["code"] for q in prochaines(banque, {"besoin": "oui"}, [])] == ["surface", "export"]
    assert [q["code"] for q in prochaines(banque, {"besoin": "oui"}, [], max_total=2)] == ["surface"]


def test_banque_reelle_ordre_du_document_valide():
    """docs/entretien_questions.md : un jeune diplômé avec une idée reçoit 1-5, l'appui et le diplôme, le besoin de
    terrain, puis la surface et le budget."""
    import json
    from scripts.importer_entretien import FICHIER, controler
    banque = json.loads(FICHIER.read_text(encoding="utf-8"))
    assert controler(banque) == []
    qs = [q | {"unite": q.get("unite"), "choix": q.get("choix", [])} for q in banque["questions"]]
    r = {"profil": "premiere_entreprise", "secteur": "industrie", "activite": "x", "stade": "idee", "gouvernorat": "Sfax"}
    assert [q["code"] for q in prochaines(qs, r, [])] == ["accompagnement", "diplome", "besoin_terrain"]
    r |= {"accompagnement": ["plan_affaires"], "diplome": "oui", "besoin_terrain": "oui"}
    assert [q["code"] for q in prochaines(qs, r, [])] == ["surface_m2", "budget_terrain_dt"]


def test_question_passee_jamais_reposee_et_limite_totale():
    assert [q["code"] for q in prochaines(Q, {}, ["profil", "stade"])] == ["activite"]
    assert prochaines(Q, {"profil": "premiere"}, ["stade"], max_total=2) == []


def test_reponses_par_libelle_de_toute_langue_et_nombres():
    reponses, refusees = normaliser(Q, {"profil": "مؤسستي الأولى", "stade": "Prêt", "cout": "1 200 000 DT",
                                        "aide": "Plan, Fonds", "activite": "Huile d'olive"})
    assert reponses == {"profil": "premiere", "stade": "pret", "cout": "1200000", "aide": ["plan", "fonds"],
                        "activite": "Huile d'olive"}
    assert refusees == []
    reponses, refusees = normaliser(Q, {"stade": "Demain", "cout": "beaucoup", "inconnue": "x"})
    assert reponses == {} and sorted(refusees) == ["cout", "inconnue", "stade"]


# ---------- outil complet sur la vraie banque ----------

pytestmark_base = pytest.mark.usefixtures("base_disponible")


@pytestmark_base
def test_outil_entretien_premiere_carte_et_etude():
    from app.processing.registre import executer
    r = executer("entretien", {"reponses": {}, "langue": "fr"})
    codes = [q.code for q in r.donnees.questions]
    assert codes[:3] == ["profil", "secteur", "activite"] and not r.donnees.termine
    assert all(q.code not in ("investissement_dt", "surface_m2") for q in r.donnees.questions)   # conditions en attente
    profil = r.donnees.questions[0]
    assert profil.type == "choix" and profil.choix[0] == "Je crée ma première entreprise"
    ar = executer("entretien", {"reponses": {}, "langue": "ar"}).donnees.questions[0]
    assert ar.libelle == "ما هو وضعك؟"

    toutes = {"profil": "J'ai déjà une entreprise", "secteur": "Industrie", "activite": "Transformation d'huile d'olive",
              "stade": "Prêt à démarrer", "gouvernorat": "Sfax", "investissement_dt": "800000 DT",
              "besoin_terrain": "Oui", "surface_m2": "3000", "budget_terrain_dt": "250000", "proximite": "Port"}
    fin = executer("entretien", {"reponses": toutes, "langue": "fr"})
    assert fin.donnees.termine and fin.donnees.posees == 10 and fin.donnees.questions == []
    params = dict(parse_qsl(urlsplit(fin.donnees.url_etude).query))
    assert params["r.secteur"] == "industrie" and params["r.investissement_dt"] == "800000" and params["langue"] == "fr"


@pytestmark_base
def test_carte_de_l_entretien_posee_par_le_code():
    genai_types = pytest.importorskip("google.genai.types")
    from app.banc.gemini import Banc

    def rep(*parts):
        return genai_types.GenerateContentResponse(
            candidates=[genai_types.Candidate(content=genai_types.Content(role="model", parts=list(parts)))])

    class Modeles:
        def __init__(self):
            self.r = [rep(genai_types.Part.from_function_call(name="entretien", args={"reponses": {}, "langue": "fr"})),
                      rep(genai_types.Part.from_text(text="Commençons par quelques questions."))]

        def generate_content(self, model, contents, config):
            return self.r.pop(0)

    client = type("C", (), {"models": Modeles()})()
    r = Banc(client, "faux", journal=lambda _l: None).poser("Je veux lancer un projet, guidez-moi")
    assert r.startswith("Commençons par quelques questions.\n\n[[QUESTION:profil|choix|Où en êtes-vous ?|")
