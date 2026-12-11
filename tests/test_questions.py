"""Carte de questions (demande du 29/11) : l'agent pose plusieurs questions d'un coup, en boutons ou champs libres.

La carte est ajoutée à la réponse par le code (jamais recopiée par le modèle) ; aucune question sur l'identité.
"""
import pytest
from pydantic import ValidationError

from app.processing.questions import CARTE_RE, carte_texte, poser_questions, reponses_de_carte
from app.processing.registre import executer
from app.processing.schemas import PoserQuestionsEntree

genai_types = pytest.importorskip("google.genai.types")


def _q(code, type_="texte", libelle="Quelle est votre activité ?", **kw):
    return {"code": code, "type": type_, "libelle": libelle, **kw}


def test_carte_avec_choix_texte_et_nombre():
    r = executer("poser_questions", {"questions": [
        _q("secteur", "choix", "Dans quel secteur ?", choix=["Industrie", "Agriculture", "Services"]),
        _q("activite", "texte", "Quelle activité exactement ?"),
        _q("surface_m2", "nombre", "Quelle surface ?", unite="m²"),
    ]})
    assert r.outil == "poser_questions" and r.donnees.affichees == 3 and r.avertissements == []
    assert r.balises == []            # le modèle ne recopie rien : la carte est ajoutée par le code
    carte = carte_texte(r.donnees.questions)
    assert carte.splitlines() == [
        "[[QUESTION:secteur|choix|Dans quel secteur ?|Industrie;Agriculture;Services|]]",
        "[[QUESTION:activite|texte|Quelle activité exactement ?||]]",
        "[[QUESTION:surface_m2|nombre|Quelle surface ?||m²]]",
    ]


def test_separateurs_neutralises_dans_les_textes():
    r = executer("poser_questions", {"questions": [
        _q("forme", "choix", "Forme [juridique] | statut ?", choix=["SARL; SA", "Personne [physique]"])]})
    carte = carte_texte(r.donnees.questions)
    assert carte == "[[QUESTION:forme|choix|Forme (juridique) / statut ?|SARL, SA;Personne (physique)|]]"
    assert CARTE_RE.fullmatch(carte)


@pytest.mark.parametrize("libelle", ["Quel est votre nom ?", "Votre numéro de téléphone ?", "Numéro de CIN ?",
                                     "What is your phone number?", "ما هو رقم هاتفك؟", "Votre adresse e-mail ?",
                                     "Numéro de passeport ?"])
def test_question_sur_l_identite_refusee(libelle):
    r = executer("poser_questions", {"questions": [_q("activite"), _q("x_info", "texte", libelle)]})
    assert [q.code for q in r.donnees.questions] == ["activite"]
    assert [(a.code.value, a.detail) for a in r.avertissements] == [("question_refusee", "x_info")]


def test_nombre_d_emplois_n_est_pas_un_nom():
    r = executer("poser_questions", {"questions": [_q("emplois", "nombre", "Combien d'emplois prévus ?")]})
    assert r.donnees.affichees == 1


@pytest.mark.parametrize("questions", [
    [],                                                               # aucune question
    [_q(f"q{i}") for i in range(11)],                                 # plus de 10
    [_q("a"), _q("a")],                                               # code en double (et trop court)
    [_q("secteur"), _q("secteur")],                                   # code en double
    [_q("secteur", "choix", choix=["Seul"])],                         # un choix ne suffit pas
    [_q("activite", "texte", choix=["A", "B"])],                      # texte avec des choix
    [_q("Secteur Activité")],                                         # code non conforme
])
def test_entrees_invalides(questions):
    with pytest.raises(ValidationError):
        PoserQuestionsEntree.model_validate({"questions": questions})


def test_reponses_de_carte_reconnues():
    assert reponses_de_carte("• secteur : Industrie\n• surface m2 : 2000", {"secteur", "surface_m2"})
    assert not reponses_de_carte("• secteur : Industrie\nautre chose", {"secteur"})
    assert not reponses_de_carte("bonjour", {"secteur"})


def test_voix_lit_seulement_les_questions():
    from app.langue.client import texte_a_lire
    t = texte_a_lire("Deux questions.\n\n[[QUESTION:secteur|choix|Dans quel secteur ?|Industrie;Services|]]\n"
                     "[[QUESTION:budget_dt|nombre|Quel budget total ?||DT]]")
    assert t == "Deux questions. Dans quel secteur? Quel budget total?"   # espace avant « ? » déjà retirée


# ---------- dans la boucle de l'agent (faux modèle) ----------

def _reponse(*parts):
    return genai_types.GenerateContentResponse(
        candidates=[genai_types.Candidate(content=genai_types.Content(role="model", parts=list(parts)))])


class _FauxModeles:
    def __init__(self, reponses):
        self.reponses = list(reponses)

    def generate_content(self, model, contents, config):
        return self.reponses.pop(0)


class _FauxClient:
    def __init__(self, reponses):
        self.models = _FauxModeles(reponses)


def test_la_carte_est_ajoutee_par_le_code_une_seule_fois():
    from app.banc.gemini import Banc
    args = {"questions": [_q("secteur", "choix", "Dans quel secteur ?", choix=["Industrie", "Services"]),
                          _q("budget_dt", "nombre", "Quel budget total ?", unite="DT")]}
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="poser_questions", args=args)),
        # le modèle recopie (mal) une balise QUESTION : elle est retirée, la vraie carte est ajoutée
        _reponse(genai_types.Part.from_text(text="Quelques questions :\n[[QUESTION:secteur|choix|Secteur ?|A;B|]]")),
    ])
    banc = Banc(client, "faux", journal=lambda _l: None)
    r = banc.poser("Je veux lancer un projet, aidez-moi")
    assert r == ("Quelques questions :\n\n"
                 "[[QUESTION:secteur|choix|Dans quel secteur ?|Industrie;Services|]]\n"
                 "[[QUESTION:budget_dt|nombre|Quel budget total ?||DT]]")
    assert banc.controler("Je veux lancer un projet, aidez-moi", r)["ok"]   # pas de faux « nombre inventé »


def test_reponse_a_la_carte_garde_la_langue_de_la_conversation():
    from app.banc.gemini import Banc
    args = {"questions": [_q("secteur", "choix", "Chnowa el secteur ?", choix=["Industrie", "Services"])]}
    client = _FauxClient([
        _reponse(genai_types.Part.from_function_call(name="poser_questions", args=args)),
        _reponse(genai_types.Part.from_text(text="9olli chwaya 3al projet")),
        _reponse(genai_types.Part.from_text(text="behi")),
    ])
    langues = []

    def langue_de(texte):
        langues.append(texte)
        return ("aeb", "[Langue du message de l'utilisateur : arabizi]")
    banc = Banc(client, "faux", journal=lambda _l: None, langue_de=langue_de)
    banc.poser("n7eb nbda projet")
    banc.poser("• secteur : Industrie")
    assert langues == ["n7eb nbda projet"]          # la réponse à la carte ne change pas la langue


ALLEMAND = ("Welcome. As an assistant for the Agence Foncière Industrielle (AFI), I am here to help you with your "
            "investment project in Tunisia.\n\nTo provide you with the most relevant information regarding industrial "
            "zones, available lots, or investment incentives, could you please tell me a bit more about your project? "
            "Specifically, what is your planned activity, the estimated budget, the desired surface area, and the "
            "governorate where you are considering investing?")


def test_plusieurs_informations_demandees_en_texte():
    """Cas réel du 29/11 (« I am a german investor ») : 4 informations demandées sans carte."""
    from app.processing.questions import demande_plusieurs_infos
    assert demande_plusieurs_infos(ALLEMAND)
    assert demande_plusieurs_infos("Quelle est votre activité, la surface, le budget et la région ?")
    assert demande_plusieurs_infos("شنوة النشاط؟ وقداش المساحة؟")
    assert not demande_plusieurs_infos("Bonjour ! Comment puis-je vous aider ?")
    assert not demande_plusieurs_infos("Voici 3 lots à Sfax. Voulez-vous les comparer ?")
    assert not demande_plusieurs_infos("Dans quelle ville : Sfax ou Sousse ?")
    assert not demande_plusieurs_infos("Commençons.\n\n[[QUESTION:a|texte|Activité ?||]]\n[[QUESTION:b|texte|Surface ?||]]")


def _banc_aux_textes(*reponses: str):
    from app.banc.gemini import Banc
    client = _FauxClient([_reponse(genai_types.Part.from_text(text=r)) for r in reponses])
    return Banc(client, "faux", journal=lambda _l: None)


def test_une_salutation_ne_force_pas_de_carte():
    """Cas réel du 29/11 (« hi ») : la réponse de bienvenue était remplacée par la promesse de questions absentes."""
    accueil = "Hello! How can I help you? Are you looking for a plot, or for an AFI service?"
    assert _banc_aux_textes(accueil).poser("hi") == accueil


def test_carte_promise_mais_absente_la_premiere_reponse_est_rendue():
    promesse = "Je vous invite à répondre aux questions ci-dessous."
    r = _banc_aux_textes(ALLEMAND, promesse).poser("I am a german investor")
    assert r == ALLEMAND


@pytest.mark.parametrize("texte,code", [("hi", "en"), ("Hello Dalila!", "en"), ("bonjour", "fr"), ("Salut 👋", "fr"),
                                        ("aslema", "aeb"), ("السلام عليكم", "ar")])
def test_une_salutation_garde_sa_langue(texte, code):
    from app.langue.client import consigne_langue, salutation
    assert salutation(texte) == code
    assert consigne_langue(texte, service=False)[0] == code


@pytest.mark.parametrize("texte", ["hi, I need a plot in Sfax", "bonjour je veux investir", "salem n7eb terrain", "his"])
def test_une_demande_n_est_pas_une_simple_salutation(texte):
    from app.langue.client import salutation
    assert salutation(texte) is None


def test_banc_demande_une_carte_au_lieu_de_questions_en_texte():
    genai_types = pytest.importorskip("google.genai.types")
    from app.banc.gemini import Banc

    def rep(*parts):
        return genai_types.GenerateContentResponse(
            candidates=[genai_types.Candidate(content=genai_types.Content(role="model", parts=list(parts)))])

    class Modeles:
        def __init__(self, reponses):
            self.vus, self.r = [], reponses

        def generate_content(self, model, contents, config):
            self.vus.append(contents[-1])
            return self.r.pop(0)

    m = Modeles([rep(genai_types.Part.from_text(text=ALLEMAND)),
                 rep(genai_types.Part.from_function_call(name="poser_questions", args={"questions": [
                     {"code": "activite", "libelle": "Planned activity?", "type": "texte"},
                     {"code": "surface", "libelle": "Surface?", "type": "nombre", "unite": "m²"}]})),
                 rep(genai_types.Part.from_text(text="Welcome, a few questions first."))])
    r = Banc(type("C", (), {"models": m})(), "faux", journal=lambda _l: None).poser("I am a german investor")
    assert r.startswith("Welcome, a few questions first.\n\n[[QUESTION:activite|texte|Planned activity?|")
    assert "Pose-les par une carte" in m.vus[1].parts[0].text
