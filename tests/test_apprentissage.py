"""Apprentissage contrôlé (migrations 0019, 0020 ; cas d'utilisation 8 « Donner son avis » et 12 « Superviser »).

Vraie base, faux modèle (FauxBanc de test_bulle). On vérifie : avis du propriétaire seulement, commentaire masqué,
signaux du tour, un avis ou un échec isolé n'apprend rien, apprentissage après 3 conversations de 2 personnes avec
reformulation réussie, contrôles du validateur, publication journalisée, annulation par l'agent AFI, point Qdrant
appris qui renvoie au passage officiel.
"""
import psycopg
import pytest

from app.config import get_settings
from tests.test_bulle import FauxBanc, H, _client, _conversation, bulle  # noqa: F401  (fixture de la bulle)

pytestmark = pytest.mark.usefixtures("base_disponible")
# Non reconnu le 29/11 (vérifié par services_afi). Expression PROPRE AU TEST : le nettoyage supprime ses candidats ;
# avec « certificat foncier » (avant le 29/11 au soir), il effaçait aussi ce qu'avaient appris de vraies conversations.
EXPRESSION = "bulletin cadastral"
REFORMULATION = "attestation de situation foncière"     # reconnu : situation_fonciere


def _admin():
    return psycopg.connect(get_settings().conninfo(admin=True), autocommit=True)


@pytest.fixture
def propre():
    """Retire ce que le test a fait apprendre (la base de développement reste comme avant)."""
    def nettoyer():
        from app.semantique.ontologie import vider_cache_appris
        with _admin() as a:
            ids = [r[0] for r in a.execute("SELECT id FROM assistant.apprentissage_candidats WHERE cle = %s",
                                           (EXPRESSION,))]
            a.execute("DELETE FROM assistant.apprentissage_journal WHERE candidat_id = ANY(%s)", (ids,))
            a.execute("DELETE FROM assistant.apprentissage_synonymes WHERE candidat_id = ANY(%s)", (ids,))
            a.execute("DELETE FROM assistant.apprentissage_candidats WHERE id = ANY(%s)", (ids,))
            a.execute("DELETE FROM assistant.journal_admin WHERE objet = 'apprentissage' AND objet_id = ANY(%s)",
                      ([str(i) for i in ids],))
        vider_cache_appris()
    nettoyer()
    yield
    nettoyer()


# ---------- signaux d'un tour ----------

def test_signaux_du_tour_faits_seulement_et_masques():
    from app.apprentissage.signaux import signaux_du_tour
    s = signaux_du_tour([
        {"outil": "services_afi", "arguments": {"besoin": "certificat foncier"}, "avertissements": ["besoin_non_reconnu"]},
        {"outil": "avantages", "arguments": {"activite": "menuiserie aluminium"}, "avertissements": ["secteur_a_preciser"]},
        {"outil": "noter_besoin", "arguments": {"question": "Appelez-moi au 98 123 456 pour le financement"}},
        {"outil": "services_afi", "arguments": {"besoin": "mainlevée"}, "avertissements": ["service_identifie"]},
        {"outil": "entretien", "arguments": {}, "avertissements": ["valeur_refusee"],
         "resultat": {"avertissements": [{"code": "valeur_refusee", "detail": "gouvernorat"}]}}])
    assert [(x["type"], x["expression"], x["detail"].get("famille")) for x in s] == [
        ("non_reconnu", "certificat foncier", "service"), ("non_reconnu", "menuiserie aluminium", "secteur"),
        ("besoin_non_couvert", s[2]["expression"], None), ("valeur_refusee", "gouvernorat", None)]
    assert "98 123 456" not in s[2]["expression"]


# ---------- avis (cas d'utilisation 8) ----------

def test_avis_du_proprietaire_sur_une_reponse_commentaire_masque(bulle):  # noqa: F811
    c = _client(bulle)
    cid = _conversation(c)
    r = c.post(f"/conversations/{cid}/messages", json={"message": "Je cherche 2000 m² à Sousse"}, headers=H).json()
    mid = r["message_id"]
    a = c.put(f"/conversations/{cid}/messages/{mid}/avis", headers=H,
              json={"valeur": -1, "raison": "pas_compris", "commentaire": "Rappelez-moi au 98 123 456"})
    assert a.status_code == 200, a.text
    assert "98 123 456" not in a.json()["commentaire"] and a.json()["donnees_masquees"] == ["telephone"]
    msgs = c.get(f"/conversations/{cid}").json()["messages"]
    assert (msgs[1]["avis"], msgs[1]["avis_raison"]) == (-1, "pas_compris") and msgs[0]["avis"] is None
    with _admin() as x:          # l'avis négatif devient un signal, avec la question posée (masquée)
        sig = x.execute("SELECT type, expression, detail FROM assistant.apprentissage_signaux WHERE message_id = %s",
                        (mid,)).fetchall()
    assert sig == [("avis_negatif", "Je cherche 2000 m² à Sousse", {"raison": "pas_compris", "commentaire": True})]
    assert c.put(f"/conversations/{cid}/messages/{mid}/avis", headers=H,
                 json={"valeur": 1, "raison": "autre"}).json()["raison"] is None        # raison : avis négatif seul
    assert c.put(f"/conversations/{cid}/messages/{mid - 1}/avis", headers=H,
                 json={"valeur": 1}).status_code == 404                                # message de l'investisseur
    autre = _client(bulle)
    _conversation(autre)
    assert autre.put(f"/conversations/{cid}/messages/{mid}/avis", headers=H, json={"valeur": -1}).status_code == 404
    assert c.put(f"/conversations/{cid}/messages/{mid}/avis", json={"valeur": 1}).status_code == 403   # sans X-Dalila
    assert c.delete(f"/conversations/{cid}/messages/{mid}/avis", headers=H).json() == {"ok": True}
    assert c.get(f"/conversations/{cid}").json()["messages"][1]["avis"] is None


# ---------- chaîne complète : détecter, proposer, contrôler, publier, annuler ----------

def _echec_puis_reformulation(bulle, client):  # noqa: F811
    banc_outils = [{"outil": "services_afi", "arguments": {"besoin": EXPRESSION}, "avertissements": ["besoin_non_reconnu"],
                    "resultat": {}}]
    cid = _conversation(client)
    FauxBanc.outils_suivants = banc_outils
    client.post(f"/conversations/{cid}/messages", json={"message": f"Il me faut un {EXPRESSION}"}, headers=H)
    FauxBanc.outils_suivants = [{"outil": "services_afi", "arguments": {"besoin": REFORMULATION},
                                 "avertissements": ["service_identifie"], "resultat": {}}]
    client.post(f"/conversations/{cid}/messages", json={"message": f"Je veux dire une {REFORMULATION}"}, headers=H)
    FauxBanc.outils_suivants = None
    return cid


def test_apprend_apres_3_conversations_de_2_personnes_puis_annulation(bulle, propre):  # noqa: F811
    from app.apprentissage import chaine
    from app.db import get_engine_gestion
    from app.processing.schemas import ServicesAfiEntree
    from app.processing.services import services_afi
    from app.semantique.ontologie import vider_cache_appris

    reconnu = lambda: [x.service.id for x in services_afi(ServicesAfiEntree(besoin=EXPRESSION)).donnees.candidats]  # noqa: E731
    assert reconnu() == []
    p1, p2 = _client(bulle), _client(bulle)
    _echec_puis_reformulation(bulle, p1)
    _echec_puis_reformulation(bulle, p1)              # 2 conversations d'une seule personne : pas assez
    chaine.executer(connaissances=False)
    with _admin() as a:
        assert a.execute("SELECT count(*) FROM assistant.apprentissage_candidats WHERE cle = %s",
                         (EXPRESSION,)).fetchone()[0] == 0
    _echec_puis_reformulation(bulle, p2)              # 3e conversation, 2e personne
    rapport = chaine.executer(connaissances=False)
    assert rapport["publies"] >= 1, rapport
    with _admin() as a:
        cid, statut, preuves, controles = a.execute(
            "SELECT id, statut, preuves, controles FROM assistant.apprentissage_candidats WHERE cle = %s",
            (EXPRESSION,)).fetchone()
        journal = a.execute("SELECT action, par FROM assistant.apprentissage_journal WHERE candidat_id = %s",
                            (cid,)).fetchall()
    assert statut == "publie" and (preuves["conversations"], preuves["personnes"]) == (3, 2)
    assert all(x["ok"] for x in controles.values()) and set(controles) >= {"seuils", "non_regression", "ontologie"}
    assert journal == [("publication", "automatique")]
    vider_cache_appris()
    assert reconnu() == ["situation_fonciere"]        # Dalila comprend désormais l'expression

    from app.apprentissage import publication
    with get_engine_gestion().begin() as c:
        publication.annuler(c, cid, "agent-test", "synonyme trop large")
    assert reconnu() == []                           # annulé : effet immédiat
    with _admin() as a:
        assert a.execute("SELECT statut FROM assistant.apprentissage_candidats WHERE id = %s", (cid,)).fetchone() == ("annule",)
        assert [r[0] for r in a.execute("SELECT action FROM assistant.apprentissage_journal WHERE candidat_id = %s "
                                        "ORDER BY id", (cid,))] == ["publication", "annulation"]
    chaine.executer(connaissances=False)             # jamais reproposé après annulation
    with _admin() as a:
        assert a.execute("SELECT count(*) FROM assistant.apprentissage_candidats WHERE cle = %s",
                         (EXPRESSION,)).fetchone()[0] == 1


# ---------- validateur : rejets motivés ----------

P = {"conversations_min": 3, "personnes_min": 2, "fenetre_jours": 30, "alerte_taux_negatif": 0.3, "alerte_min_notes": 10}
PREUVES = {"conversations": 3, "personnes": 2}


@pytest.mark.parametrize("expression, code, controle", [
    ("prix du terrain", "acquisition", "prix_disponibilite_regle"),       # jamais un prix appris d'un visiteur
    ("le la de", "acquisition", "expression"),                            # mots vides
    ("lot 7079", "acquisition", "expression"),                            # chiffres
    ("mainlevée", "mainlevee", "ontologie"),                              # déjà connu
    ("certificat foncier", "service_inexistant", "ontologie"),            # jamais un nouveau concept
])
def test_validateur_rejette_avec_sa_raison(expression, code, controle):
    from app.apprentissage.validateur import valider_synonyme
    r = valider_synonyme({"expression": expression, "cible": {"famille": "service", "code": code}, "preuves": PREUVES}, P)
    assert not r.ok and r.raison.startswith(controle), r.controles


def test_validateur_seuils_et_non_regression():
    from app.apprentissage.validateur import valider_synonyme
    peu = valider_synonyme({"expression": EXPRESSION, "cible": {"famille": "service", "code": "situation_fonciere"},
                            "preuves": {"conversations": 2, "personnes": 1}}, P)
    assert peu.raison.startswith("seuils")
    # « banque » rattaché à l'acquisition changerait « La banque me demande un papier pour mon prêt » : refusé
    r = valider_synonyme({"expression": "banque", "cible": {"famille": "service", "code": "acquisition"},
                          "preuves": PREUVES}, P)
    assert not r.ok and r.raison.startswith(("non_regression", "ontologie")), r.controles
    ok = valider_synonyme({"expression": EXPRESSION, "cible": {"famille": "service", "code": "situation_fonciere"},
                           "preuves": PREUVES}, P)
    assert ok.ok, ok.controles


# ---------- connaissance : point Qdrant appris -> passage officiel ----------

class FauxEncodeur:
    nom, dimension = "faux", 3

    def passages(self, textes):
        from app.semantique.passages import VecteurHybride
        return [VecteurHybride([1.0, 0.0, 0.0] if "financ" in t else [0.0, 1.0, 0.0], {1: 1.0}) for t in textes]

    def requete(self, texte):
        return self.passages([texte])[0]


def test_point_appris_renvoie_au_passage_officiel_et_s_annule():
    from qdrant_client import QdrantClient, models

    from app.semantique import passages
    client, enc, col = QdrantClient(":memory:"), FauxEncodeur(), "t"
    passages.creer_collection(client, col, enc)
    pid = "11111111-1111-1111-1111-111111111111"
    client.upsert(col, points=[models.PointStruct(id=pid, payload={"passage_id": pid, "document_id": 7, "partie": "contenu",
                                                                   "organisation": "APIA"},
                                                  vector={"dense": [0.0, 0.0, 1.0],
                                                          "lexical": models.SparseVector(indices=[2], values=[1.0])})])
    point = "22222222-2222-2222-2222-222222222222"
    passages.publier_point_appris(client, enc, col, point, "financement du bâtiment", pid, 99)
    trouves = passages.rechercher(client, enc, "financement", collection=col, document_ids=[7], parties=["contenu"])
    assert [t.passage_id for t in trouves] == [pid]                     # le point appris renvoie au passage, sans doublon
    assert client.retrieve(col, [point], with_payload=True)[0].payload["appris"] is True
    assert passages.plus_proches_dense(client, enc, "financement", collection=col, document_ids=[7])[0].passage_id == pid
    passages.retirer_point(client, col, point)
    assert client.retrieve(col, [point]) == []


# ---------- admin : supervision ----------

from tests.test_admin import client as admin, compte  # noqa: E402,F401


def test_admin_voit_les_avis_et_le_journal_et_regle_les_seuils(bulle, admin):  # noqa: F811
    c = _client(bulle)
    cid = _conversation(c)
    mid = c.post(f"/conversations/{cid}/messages", json={"message": "Bonjour"}, headers=H).json()["message_id"]
    c.put(f"/conversations/{cid}/messages/{mid}/avis", headers=H, json={"valeur": -1, "commentaire": "Pas clair"})
    lignes = admin.get("/api/admin/conversations", params={"avis": "negatifs", "par_page": 100}).json()["conversations"]
    ligne = next(x for x in lignes if x["id"] == cid)
    assert (ligne["avis_negatifs"], ligne["avis_positifs"], ligne["commentaires"]) == (1, 0, 1)
    detail = admin.get(f"/api/admin/conversations/{cid}").json()["messages"]
    assert (detail[1]["avis"], detail[1]["avis_commentaire"]) == (-1, "Pas clair")
    vue = admin.get("/api/admin/apprentissage").json()
    assert {p["cle"] for p in vue["parametres"]} >= {"conversations_min", "personnes_min"}
    assert any(a["conversation_id"] == cid and a["commentaire"] == "Pas clair" for a in vue["avis_negatifs"])
    h = {"X-Dalila-Admin": "1"}
    avant = next(p["valeur"] for p in vue["parametres"] if p["cle"] == "conversations_min")
    try:
        assert admin.put("/api/admin/apprentissage/parametres/conversations_min", json={"valeur": 4}, headers=h).json() == \
            {"cle": "conversations_min", "valeur": 4.0}
        assert admin.put("/api/admin/apprentissage/parametres/alerte_taux_negatif", json={"valeur": 5},
                         headers=h).status_code == 422                 # borne de la base : taux ≤ 1
        assert admin.put("/api/admin/apprentissage/parametres/inconnu", json={"valeur": 1}, headers=h).status_code == 404
    finally:
        admin.put("/api/admin/apprentissage/parametres/conversations_min", json={"valeur": float(avant)}, headers=h)
    assert admin.post("/api/admin/apprentissage/999999999/annuler", json={"raison": "test"}, headers=h).status_code == 404


def test_validateur_connaissance_source_officielle_seuil_et_mots_communs():
    """Seuil mesuré le 29/11 (apprentissage/regles.json) : 0,617 « piscine » refusé ; mot commun exigé."""
    from app.apprentissage.validateur import valider_connaissance
    from app.db import get_engine_gestion
    with _admin() as a:
        pid = a.execute(
            "SELECT c.id::text FROM assistant.document_chunks c JOIN assistant.document_versions v ON v.id = c.version_id "
            "JOIN assistant.documents d ON d.id = v.document_id JOIN assistant.sources s ON s.id = d.source_id "
            "WHERE s.organisation = 'APII' AND c.text ILIKE '%pépinière%' AND NOT c.a_verifier LIMIT 1").fetchone()
    if pid is None:
        pytest.skip("aucun passage APII sur les pépinières dans cette base")
    cand = lambda q, sim: {"expression": q, "cible": {"passage_id": pid[0]},  # noqa: E731
                           "preuves": PREUVES | {"similarite": sim}}
    with get_engine_gestion().connect() as c:
        ok = valider_connaissance(c, cand("Comment rejoindre une pépinière d'entreprises ?", 0.693), P)
        faible = valider_connaissance(c, cand("Comment rejoindre une pépinière d'entreprises ?", 0.617), P)
        sans_mot = valider_connaissance(c, cand("Quelle est la météo demain ?", 0.70), P)
        prix = valider_connaissance(c, cand("Quel est le prix d'une pépinière ?", 0.70), P)
    assert ok.ok, ok.controles
    assert faible.raison.startswith("similarite")
    assert sans_mot.raison.startswith("mots_communs")
    assert prix.raison.startswith("prix_disponibilite_regle")
