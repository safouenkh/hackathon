"""Fiche promoteur estimée par l'IA (demande du 29/11, migration 0018) : faux modèle, vraie base.

On vérifie : JSON contrôlé, aucune « question sans réponse » inventée, appel seulement au clic, fiche gardée en
base et marquée « plus à jour » quand la conversation grandit, génération journalisée.
"""
import json
import uuid

import psycopg
import pytest

from app.config import get_settings
from app.conversation import fiche

pytestmark = pytest.mark.usefixtures("base_disponible")
from tests.test_admin import client, compte  # noqa: E402,F401  (fixtures de l'espace admin)

MESSAGES = [
    {"role": "utilisateur", "texte": "Bonjour, je veux une usine de pâtes à Sfax, 2000 m²."},
    {"role": "dalila", "texte": "Voici les lots disponibles à Sfax…"},
    {"role": "utilisateur", "texte": "Est-ce que l'AFI finance la construction du bâtiment ?"},
    {"role": "dalila", "texte": "Je n'ai pas cette information ; contactez l'AFI."},
]
FICHE = {"resume": "Projet d'usine de pâtes à Sfax.", "besoin": "Un terrain de 2000 m² à Sfax", "secteur": "industrie",
         "stade": "etude", "sentiment": "hesitant",
         "questions_sans_reponse": ["Est-ce que l'AFI finance la construction du bâtiment ?", "Quel est le prix du gaz ?"],
         "prochaine_action": "Rappeler pour le financement."}


class _Rep:
    def __init__(self, texte):
        self.text = texte


class FauxClient:
    def __init__(self, texte=json.dumps(FICHE), panne=()):
        outer = self
        self.appels = []

        class Modeles:
            def generate_content(self, model, contents, config):
                outer.appels.append((model, contents, config))
                if model in panne:
                    raise type("E", (Exception,), {"code": 429})()
                return _Rep(texte)
        self.models = Modeles()


def test_questions_inventees_retirees_et_json_controle():
    c = FauxClient()
    f, modele = fiche.generer(MESSAGES, c, ["m1"])
    assert modele == "m1" and f["stade"] == "etude"
    assert f["questions_sans_reponse"] == ["Est-ce que l'AFI finance la construction du bâtiment ?"]  # le gaz : inventé
    assert c.appels[0][2].response_mime_type == "application/json"
    assert "Investisseur : Bonjour" in c.appels[0][1]


def test_repli_puis_quota_et_reponse_invalide():
    assert fiche.generer(MESSAGES, FauxClient(panne={"m1"}), ["m1", "m2"])[1] == "m2"
    with pytest.raises(fiche.FicheIndisponible) as e:
        fiche.generer(MESSAGES, FauxClient(panne={"m1"}), ["m1"])
    assert e.value.code == "quota_depasse"
    with pytest.raises(fiche.FicheIndisponible) as e:
        fiche.generer(MESSAGES, FauxClient(texte=json.dumps(FICHE | {"sentiment": "furieux"})), ["m1"])
    assert e.value.code == "reponse_invalide"
    with pytest.raises(fiche.FicheIndisponible) as e:
        fiche.generer([{"role": "dalila", "texte": "Bonjour"}], FauxClient(), ["m1"])
    assert e.value.code == "conversation_vide"


@pytest.fixture
def conversation():
    with psycopg.connect(get_settings().conninfo(admin=True)) as a:
        vid = a.execute("INSERT INTO assistant.visiteurs (jeton_sha256) VALUES (%s) RETURNING id",
                        (uuid.uuid4().hex * 2,)).fetchone()[0]
        cid = a.execute("INSERT INTO assistant.conversations (visiteur_id, titre) VALUES (%s, 'test fiche') RETURNING id",
                        (vid,)).fetchone()[0]
        for m in MESSAGES:
            outils = [{"outil": "noter_besoin", "arguments": {"question": "financement du bâtiment"}}] \
                if "finance" in m["texte"] else []
            a.execute("INSERT INTO assistant.conversation_messages (conversation_id, role, texte, outils) "
                      "VALUES (%s, %s, %s, %s::jsonb)", (cid, m["role"], m["texte"], json.dumps(outils)))
    yield str(cid)
    with psycopg.connect(get_settings().conninfo(admin=True)) as a:
        a.execute("DELETE FROM assistant.visiteurs WHERE id = %s", (vid,))


def test_route_genere_garde_et_marque_plus_a_jour(client, compte, conversation, monkeypatch):  # noqa: F811
    import google.genai
    faux = FauxClient()
    monkeypatch.setattr(google.genai, "Client", lambda api_key: faux)
    avant = client.get(f"/api/admin/conversations/{conversation}").json()
    assert avant["fiche_ia"] is None and faux.appels == []                        # rien sans clic
    assert avant["profil"]["besoins_non_couverts"] == ["financement du bâtiment"]  # fait, sans modèle
    r = client.post(f"/api/admin/conversations/{conversation}/fiche", headers={"X-Dalila-Admin": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["fiche"]["questions_sans_reponse"] == ["Est-ce que l'AFI finance la construction du bâtiment ?"]
    lu = client.get(f"/api/admin/conversations/{conversation}").json()["fiche_ia"]
    assert lu["a_jour"] and lu["messages_lus"] == 4 and lu["genere_par"] == compte and len(faux.appels) == 1
    with psycopg.connect(get_settings().conninfo(admin=True)) as a:
        a.execute("INSERT INTO assistant.conversation_messages (conversation_id, role, texte) VALUES (%s, 'utilisateur', 'Merci')",
                  (conversation,))
        assert a.execute("SELECT count(*) FROM assistant.journal_admin WHERE action = 'generer_fiche' AND objet_id = %s",
                         (conversation,)).fetchone()[0] == 1
    assert client.get(f"/api/admin/conversations/{conversation}").json()["fiche_ia"]["a_jour"] is False
