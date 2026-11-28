"""Adaptateur du moteur local (Ollama) : aucun réseau, un faux serveur HTTP répond au format /api/chat."""
import json

import httpx
import pytest

genai_types = pytest.importorskip("google.genai.types")

from app.banc.gemini import Banc, creer_banc  # noqa: E402
from app.banc.ollama import ClientOllama, ErreurOllama  # noqa: E402
from app.config import Settings  # noqa: E402


class _FauxServeur:
    """Renvoie les réponses prévues et garde les requêtes reçues."""

    def __init__(self, *reponses, statut=200):
        self.reponses = list(reponses)
        self.requetes: list[dict] = []
        self.delais: list[float] = []
        self.statut = statut

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        assert requete.url.path == "/api/chat"
        self.requetes.append(json.loads(requete.content))
        self.delais.append(requete.extensions["timeout"]["read"])
        if self.statut != 200:
            return httpx.Response(self.statut, json={"error": "model 'x' not found"})
        return httpx.Response(200, json=self.reponses.pop(0))


def _message(contenu="", appels=(), reflexion=None):
    message = {"role": "assistant", "content": contenu}
    if appels:
        message["tool_calls"] = [{"function": {"name": n, "arguments": a}} for n, a in appels]
    if reflexion:
        message["thinking"] = reflexion
    return {"model": "m", "message": message, "done": True, "done_reason": "stop",
            "prompt_eval_count": 120, "eval_count": 7}


def _banc(serveur, journal=lambda _l: None, **options):
    client = ClientOllama("http://ollama.test", num_ctx=16384, transport=httpx.MockTransport(serveur), **options)
    return Banc(client, "modele-local", journal=journal)


def test_requete_locale_avec_consignes_outils_et_reglages():
    serveur = _FauxServeur(_message("Bonjour"))
    banc = _banc(serveur)
    assert banc.poser("bonjour") == "Bonjour"
    corps = serveur.requetes[0]
    assert corps["model"] == "modele-local" and corps["stream"] is False and corps["think"] is False
    assert corps["options"] == {"temperature": 0.2, "num_ctx": 16384}
    assert corps["messages"][0]["role"] == "system" and "Tu es Dalila" in corps["messages"][0]["content"]
    assert corps["messages"][1] == {"role": "user", "content": "bonjour"}
    noms = [o["function"]["name"] for o in corps["tools"]]
    assert "chercher_lots" in noms and "details_zone" in noms and len(noms) == 14
    assert all(o["type"] == "function" and o["function"]["parameters"]["type"] == "object" for o in corps["tools"])
    assert banc.jetons == {"entree": 120, "sortie": 7}


def test_appel_d_outil_execute_puis_resultat_renvoye_au_modele():
    serveur = _FauxServeur(_message(appels=[("outil_imaginaire", {"a": 1})], reflexion="je cherche"),
                           _message("Terminé"))
    banc = _banc(serveur)
    assert banc.poser("bonjour") == "Terminé"
    assert [a["outil"] for a in banc.dernier_tour] == ["outil_imaginaire"]
    assistant, outil = serveur.requetes[1]["messages"][2:]
    assert assistant["role"] == "assistant" and assistant["thinking"] == "je cherche"
    assert assistant["tool_calls"] == [{"function": {"name": "outil_imaginaire", "arguments": {"a": 1}}}]
    assert outil["role"] == "tool" and outil["tool_name"] == "outil_imaginaire"
    assert json.loads(outil["content"])["erreur"] == "outil_inconnu"


def test_la_reflexion_n_est_jamais_montree_a_l_utilisateur():
    banc = _banc(_FauxServeur(_message("Réponse", reflexion="brouillon interne")))
    assert banc.poser("bonjour") == "Réponse"


def test_donnee_personnelle_masquee_aussi_en_local():
    serveur = _FauxServeur(_message("ok"))
    _banc(serveur).poser("mon numéro est 98 123 456")
    assert "98 123 456" not in json.dumps(serveur.requetes, ensure_ascii=False)


def test_chaque_appel_recoit_seulement_le_temps_restant():
    serveur = _FauxServeur(_message("ok"))
    _banc(serveur).poser("bonjour")
    assert 0 < serveur.delais[0] <= 30


def test_erreur_du_serveur_local_donne_un_message_court():
    reponse = _banc(_FauxServeur(statut=404)).poser("bonjour")
    assert reponse.startswith("[modèle indisponible") and "404" in reponse and "Traceback" not in reponse


def test_reponse_vide():
    assert _banc(_FauxServeur(_message(""))).poser("bonjour") == "[aucune réponse du modèle]"


def test_alerte_quand_le_contexte_est_plein():
    plein = _message("ok")
    plein["prompt_eval_count"] = 16300
    lignes: list[str] = []
    client = ClientOllama("http://ollama.test", num_ctx=16384, journal=lignes.append,
                          transport=httpx.MockTransport(_FauxServeur(plein)))
    Banc(client, "modele-local", journal=lignes.append).poser("bonjour")
    assert any("contexte" in ligne for ligne in lignes)


def test_erreur_porte_le_code_http():
    client = ClientOllama("http://ollama.test", num_ctx=8192, transport=httpx.MockTransport(_FauxServeur(statut=500)))
    with pytest.raises(ErreurOllama) as capture:
        client.models.generate_content(model="m", contents=[], config=_banc(_FauxServeur()).config)
    assert capture.value.status_code == 500


def test_le_moteur_se_choisit_dans_la_configuration():
    local = creer_banc(Settings(_env_file=None, llm_moteur="ollama", ollama_model="qwen-test"))
    assert isinstance(local.client, ClientOllama) and local.modele == "qwen-test" and local.modeles_repli == []
    distant = creer_banc(Settings(_env_file=None, llm_moteur="gemini", gemini_api_key="cle-factice",
                                  gemini_model="gemini-test", gemini_fallback_models="secours"))
    assert not isinstance(distant.client, ClientOllama) and distant.modele == "gemini-test"
    assert distant.modeles_repli == ["secours"]
