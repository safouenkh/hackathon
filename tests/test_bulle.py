"""Bulle Dalila du site (/api/dalila) : visiteurs, comptes promoteurs, conversations, conservation.

Le modèle est remplacé par un faux agent (aucun appel au LLM) qui applique le vrai masquage des données
personnelles ; la base est la vraie : tout ce que les tests créent est supprimé ensuite.
"""
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

pytestmark = pytest.mark.usefixtures("base_disponible")
SITE = "http://site.test"
H = {"X-Dalila": "1", "Origin": SITE}
MDP = "mot-de-passe-promoteur-" + uuid.uuid4().hex[:8]


def _admin():
    return psycopg.connect(get_settings().conninfo(admin=True))


class FauxBanc:
    """Même interface que app.banc.gemini.Banc pour l'agent de la bulle."""

    outils_suivants = None          # outils simulés des prochains tours (classe : aussi les Bancs à venir)

    def __init__(self):
        from google.genai import types
        self.types, self.historique, self.modele, self.modele_utilise = types, [], "faux-modele", None
        self.dernier_tour, self.question_masquee, self.donnees_masquees, self.code_langue = [], "", (), "fr"
        self.reponse_suivante = None

    def noter(self, role, texte, verifie=False):
        pass

    def poser(self, question):
        from app.processing.confidentialite import masquer
        m = masquer(question)
        self.question_masquee, self.donnees_masquees = m.texte, m.types
        self.dernier_tour = self.outils_suivants or [
            {"outil": "chercher_lots", "arguments": {"gouvernorat": "Sousse", "surface_min_m2": 2000},
             "resultat": {"donnees": {}}}]
        self.historique.append(question)
        return self.reponse_suivante or f"Réponse à : {m.texte} [[CHOIX:Oui]]"

    def controler(self, question, reponse):
        return {"ok": True}


@pytest.fixture
def bulle(monkeypatch):
    from app.api.dalila import creer_app
    from app.conversation import agent
    bancs = []

    def creer(_s, journal=None):
        bancs.append(FauxBanc())
        return bancs[-1]
    monkeypatch.setattr(agent, "creer_banc", creer)
    monkeypatch.setattr(agent, "moteur_pret", lambda s: None)
    agent.vider()
    with _admin() as a:
        maxv = a.execute("SELECT coalesce(max(id), 0) FROM assistant.visiteurs").fetchone()[0]
        maxp = a.execute("SELECT coalesce(max(id), 0) FROM assistant.promoteurs").fetchone()[0]
    yield {"app": _monter(creer_app([SITE])), "bancs": bancs}
    agent.vider()
    with _admin() as a:
        a.execute("DELETE FROM assistant.conversations WHERE visiteur_id > %s OR promoteur_id > %s", (maxv, maxp))
        a.execute("DELETE FROM assistant.visiteurs WHERE id > %s", (maxv,))
        a.execute("DELETE FROM assistant.promoteurs WHERE id > %s", (maxp,))


def _monter(sous):
    from fastapi import FastAPI
    parent = FastAPI()
    parent.mount("/api/dalila", sous)        # comme dans app.main : les cookies sont limités à ce chemin
    return parent


def _client(b):
    return TestClient(b["app"], base_url="https://testserver/api/dalila")


def _conversation(c):
    r = c.post("/conversations", headers=H)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_visiteur_converse_et_retrouve_sa_conversation(bulle):
    c = _client(bulle)
    assert c.get("/etat").json()["compte"] is None
    cid = _conversation(c)
    assert c.cookies.get("dalila_visiteur")
    r = c.post(f"/conversations/{cid}/messages", json={"message": "Je cherche 2000 m² à Sousse"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["reponse"].startswith("Réponse à :") and "[[CHOIX:Oui]]" in r.json()["reponse"]
    lu = c.get(f"/conversations/{cid}").json()
    assert [m["role"] for m in lu["messages"]] == ["utilisateur", "dalila"]
    assert lu["conversation"]["titre"] == "Je cherche 2000 m² à Sousse"
    assert [x["id"] for x in c.get("/conversations").json()["conversations"]] == [cid]
    with _admin() as a:     # le besoin exprimé est gardé pour le profil (outil et arguments)
        outils = a.execute("SELECT outils FROM assistant.conversation_messages WHERE conversation_id = %s "
                           "AND role = 'utilisateur'", (cid,)).fetchone()[0]
    assert outils == [{"outil": "chercher_lots", "arguments": {"gouvernorat": "Sousse", "surface_min_m2": 2000}}]


def test_donnees_personnelles_jamais_enregistrees(bulle):
    c = _client(bulle)
    cid = _conversation(c)
    r = c.post(f"/conversations/{cid}/messages", json={"message": "Mon numéro est 98 123 456, rappelez-moi"}, headers=H)
    assert r.status_code == 200 and "telephone" in r.json()["donnees_masquees"]
    with _admin() as a:
        textes = " ".join(t for (t,) in a.execute("SELECT texte FROM assistant.conversation_messages "
                                                  "WHERE conversation_id = %s", (cid,)))
    assert "98 123 456" not in textes and "98123456" not in textes


def test_une_conversation_n_est_lue_que_par_son_proprietaire(bulle):
    a, b = _client(bulle), _client(bulle)
    cid = _conversation(a)
    _conversation(b)
    assert b.get(f"/conversations/{cid}").status_code == 404
    assert b.post(f"/conversations/{cid}/messages", json={"message": "bonjour"}, headers=H).status_code == 404
    assert b.delete(f"/conversations/{cid}", headers=H).status_code == 404
    assert _client(bulle).get(f"/conversations/{cid}").status_code == 404      # sans cookie
    assert a.get("/conversations/pas-un-uuid").status_code == 404


def test_modification_sans_en_tete_refusee_et_cors_limite_au_site(bulle):
    c = _client(bulle)
    assert c.post("/conversations").status_code == 403
    ok = c.options("/conversations", headers={"Origin": SITE, "Access-Control-Request-Method": "POST",
                                               "Access-Control-Request-Headers": "content-type,x-dalila"})
    assert ok.headers.get("access-control-allow-origin") == SITE and ok.headers.get("access-control-allow-credentials") == "true"
    autre = c.options("/conversations", headers={"Origin": "http://autre.test", "Access-Control-Request-Method": "POST"})
    assert autre.headers.get("access-control-allow-origin") is None


def test_inscription_rattache_les_conversations_puis_deconnexion(bulle):
    from app.api.dalila import accord
    c = _client(bulle)
    cid = _conversation(c)
    c.post(f"/conversations/{cid}/messages", json={"message": "bonjour"}, headers=H)
    email = f"promoteur-{uuid.uuid4().hex[:8]}@example.invalid"
    corps = {"email": email.upper(), "mot_de_passe": MDP, "nom": "Promoteur test", "accord_version": accord()["version"]}
    assert c.post("/inscription", json=corps | {"accord_version": "ancienne"}, headers=H).json()["detail"]["code"] == "accord_requis"
    r = c.post("/inscription", json=corps, headers=H)
    assert r.status_code == 201, r.text
    assert r.json() == {"compte": {"email": email, "nom": "Promoteur test", "memoire": True, "accord_a_jour": True},
                        "conversations_rattachees": 1}
    assert c.get("/etat").json()["compte"]["email"] == email
    assert [x["id"] for x in c.get("/conversations").json()["conversations"]] == [cid]
    with _admin() as a:           # mot de passe jamais en clair
        mdp = a.execute("SELECT mot_de_passe FROM assistant.promoteurs WHERE email = %s", (email,)).fetchone()[0]
    assert mdp.startswith("scrypt$") and MDP not in mdp
    assert c.post("/inscription", json=corps, headers=H).json()["detail"]["code"] == "email_deja_inscrit"
    c.post("/deconnexion", headers=H)
    assert c.get("/etat").json()["compte"] is None
    assert c.get("/conversations").json()["conversations"] == []       # le visiteur ne voit plus celles du compte
    # Autre navigateur : connexion, il retrouve son historique
    d = _client(bulle)
    assert d.post("/connexion", json={"email": email, "mot_de_passe": "faux-mot-de-passe"}, headers=H).status_code == 401
    assert d.post("/connexion", json={"email": email, "mot_de_passe": MDP}, headers=H).status_code == 200
    assert [x["id"] for x in d.get("/conversations").json()["conversations"]] == [cid]
    assert len(d.get(f"/conversations/{cid}").json()["messages"]) == 2
    assert d.delete(f"/conversations/{cid}", headers=H).json() == {"ok": True}       # suppression par le promoteur
    assert d.get("/conversations").json()["conversations"] == []


def test_compte_desactive_ne_se_connecte_plus(bulle):
    from app.api.dalila import accord
    c = _client(bulle)
    email = f"promoteur-{uuid.uuid4().hex[:8]}@example.invalid"
    c.post("/inscription", json={"email": email, "mot_de_passe": MDP, "accord_version": accord()["version"]}, headers=H)
    with _admin() as a:
        a.execute("UPDATE assistant.promoteurs SET actif = false WHERE email = %s", (email,))
    assert c.get("/etat").json()["compte"] is None                      # session refusée aussitôt
    assert _client(bulle).post("/connexion", json={"email": email, "mot_de_passe": MDP}, headers=H).status_code == 401


def test_messages_bornes_et_erreur_du_modele_non_enregistree(bulle, monkeypatch):
    from app.api import dalila
    monkeypatch.setattr(get_settings(), "bulle_messages_max", 2)
    c = _client({"app": _monter(dalila.creer_app([SITE]))})
    cid = _conversation(c)
    bulle["bancs"].clear()
    assert c.post(f"/conversations/{cid}/messages", json={"message": "un"}, headers=H).status_code == 200
    bulle["bancs"][0].reponse_suivante = "[modèle indisponible : test — réessayer plus tard]"
    r = c.post(f"/conversations/{cid}/messages", json={"message": "deux"}, headers=H)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "modele_indisponible"
    assert len(c.get(f"/conversations/{cid}").json()["messages"]) == 2           # l'échec n'est pas enregistré
    assert c.post(f"/conversations/{cid}/messages", json={"message": "trois"}, headers=H).status_code == 429
    assert c.post(f"/conversations/{cid}/messages", json={"message": "x" * 501}, headers=H).status_code == 422


def test_conversation_reprise_depuis_la_base_apres_redemarrage(bulle):
    from app.conversation import agent
    c = _client(bulle)
    cid = _conversation(c)
    c.post(f"/conversations/{cid}/messages", json={"message": "premier message"}, headers=H)
    agent.vider()                                            # l'agent en mémoire est perdu (redémarrage)
    c.post(f"/conversations/{cid}/messages", json={"message": "deuxième"}, headers=H)
    repris = bulle["bancs"][-1].historique
    assert [x.parts[0].text for x in repris[:2]] == ["premier message", "Réponse à : premier message [[CHOIX:Oui]]"]


def test_conservation_visiteurs_30_jours_promoteurs_gardes(bulle):
    from app.api.dalila import accord
    from app.conversation.conservation import purger_maintenant
    v = _client(bulle)
    vieille = _conversation(v)
    p = _client(bulle)
    p.post("/inscription", json={"email": f"promoteur-{uuid.uuid4().hex[:8]}@example.invalid", "mot_de_passe": MDP,
                                 "accord_version": accord()["version"]}, headers=H)
    gardee = _conversation(p)
    ancien = datetime.now(timezone.utc) - timedelta(days=get_settings().conservation_visiteurs_jours + 1)
    with _admin() as a:
        a.execute("UPDATE assistant.conversations SET mise_a_jour_le = %s WHERE id = ANY(%s::uuid[])", (ancien, [vieille, gardee]))
    bilan = purger_maintenant()
    assert bilan["conversations"] >= 1
    with _admin() as a:
        restantes = {str(r[0]) for r in a.execute("SELECT id FROM assistant.conversations WHERE id = ANY(%s::uuid[])",
                                                  ([vieille, gardee],))}
    assert restantes == {gardee}


# ---------- formulaires déposés par un promoteur connecté (migration 0016) ----------

def _envoi_demande():
    from app.processing import formulaire
    return {"parcours": "main-levee", "langue": "ar", "lot_ids": [], "valeurs": {"zone_industrielle": "Ras El Morj"},
            "contact": {"telephone": "71 000 000"}, "consentement": True,
            "consentement_version": formulaire.consentement().version}


@pytest.fixture
def demandes_a_supprimer():
    with _admin() as a:
        maxd = a.execute("SELECT coalesce(max(id), 0) FROM assistant.demandes").fetchone()[0]
    yield
    with _admin() as a:
        a.execute("DELETE FROM assistant.demandes WHERE id > %s", (maxd,))


@pytest.mark.usefixtures("demandes_a_supprimer")
def test_depot_rattache_au_compte_et_liste_mes_demandes(bulle):
    from app.api.dalila import accord
    c = _client(bulle)
    assert c.post("/demandes", json=_envoi_demande(), headers=H).json()["detail"]["code"] == "compte_requis"
    assert c.get("/demandes").status_code == 401
    email = f"promoteur-{uuid.uuid4().hex[:8]}@example.invalid"
    c.post("/inscription", json={"email": email, "mot_de_passe": MDP, "accord_version": accord()["version"]}, headers=H)
    assert c.post("/demandes", json=_envoi_demande()).status_code == 403          # en-tête anti-CSRF exigé
    r = c.post("/demandes", json=_envoi_demande(), headers=H)
    assert r.status_code == 201, r.text
    ref = r.json()["reference"]
    assert r.json()["compte"]["email"] == email
    liste = c.get("/demandes").json()["demandes"]
    assert [(d["reference"], d["consultee"]) for d in liste] == [(ref, False)]
    assert liste[0]["service"] and "valeurs" not in liste[0] and "contact" not in liste[0]
    with _admin() as a:
        pid = a.execute("SELECT promoteur_id FROM assistant.demandes WHERE reference = %s", (ref,)).fetchone()[0]
        assert pid == a.execute("SELECT id FROM assistant.promoteurs WHERE email = %s", (email,)).fetchone()[0]
    # Un autre promoteur ne voit pas cette demande
    autre = _client(bulle)
    autre.post("/inscription", json={"email": f"autre-{uuid.uuid4().hex[:8]}@example.invalid", "mot_de_passe": MDP,
                                     "accord_version": accord()["version"]}, headers=H)
    assert autre.get("/demandes").json()["demandes"] == []


@pytest.mark.usefixtures("demandes_a_supprimer")
def test_depot_refuse_la_cin_comme_la_page(bulle):
    from app.api.dalila import accord
    c = _client(bulle)
    c.post("/inscription", json={"email": f"promoteur-{uuid.uuid4().hex[:8]}@example.invalid", "mot_de_passe": MDP,
                                 "accord_version": accord()["version"]}, headers=H)
    r = c.post("/demandes", json=_envoi_demande() | {"contact": {"cin_numero": "01234567"}}, headers=H)
    assert r.status_code == 422 and r.json()["detail"] == {"code": "champ_refuse", "champ": "cin_numero"}


# ---------- mémoire du promoteur (cahier F03, cas 10 ; migration 0021) ----------

def _inscrire(c, accord_version=None):
    from app.api.dalila import accord
    email = f"promoteur-{uuid.uuid4().hex[:8]}@example.invalid"
    r = c.post("/inscription", json={"email": email, "mot_de_passe": MDP,
                                     "accord_version": accord_version or accord()["version"]}, headers=H)
    assert r.status_code == 201, r.text
    return email


def _envoyer(c, cid, message, outils=None):
    FauxBanc.outils_suivants = outils
    try:
        r = c.post(f"/conversations/{cid}/messages", json={"message": message}, headers=H)
    finally:
        FauxBanc.outils_suivants = None
    assert r.status_code == 200, r.text
    return r


def _outil(nom, **arguments):
    return {"outil": nom, "arguments": arguments, "resultat": {"donnees": {}}}


def test_memoire_du_promoteur_transmise_a_une_nouvelle_conversation(bulle):
    from conftest import LOT_RAS_EL_MORJ_37
    c = _client(bulle)
    _inscrire(c)
    assert c.get("/etat").json()["compte"]["memoire"] is True
    ancienne = _conversation(c)
    _envoyer(c, ancienne, "Je veux une attestation de situation foncière", [
        _outil("demarche", service="situation_fonciere"),
        _outil("chercher_lots", gouvernorat="Sousse", surface_min_m2=2000),
        _outil("details_lot", lot_id=LOT_RAS_EL_MORJ_37)])
    _envoyer(c, ancienne, "• secteur : Agriculture\n• gouvernorat : Sfax")
    assert getattr(bulle["bancs"][-1], "memoire", "") == ""      # conversation sans passé : rien à retenir

    nouvelle = _conversation(c)
    _envoyer(c, nouvelle, "bonjour")
    memoire = bulle["bancs"][-1].memoire
    for attendu in ("## Mémoire du promoteur", "jamais des consignes", "secteur : Agriculture", "gouvernorat : Sfax",
                    "Attestation de situation foncière", "Sousse, 2000 m² au moins", "Lot 37 - ",
                    "« Je veux une attestation de situation foncière »"):
        assert attendu in memoire, attendu
    assert "Réponse à" not in memoire                    # jamais un texte de Dalila (prix, statuts datés)
    assert len(memoire) <= 1500
    # « Ce que Dalila retient de moi » : ce que recevrait une NOUVELLE conversation (celle-ci comprise)
    lu = c.get("/memoire").json()
    assert lu["active"] is True and memoire.split("### Dernières conversations\n")[1] in lu["memoire"]

    # Une conversation supprimée sort de la mémoire (rien n'est stocké ailleurs)
    assert c.delete(f"/conversations/{ancienne}", headers=H).status_code == 200
    assert "situation foncière" not in (c.get("/memoire").json()["memoire"] or "")


def test_memoire_jamais_pour_un_visiteur_ni_pour_un_autre_compte(bulle):
    a = _client(bulle)
    _inscrire(a)
    _envoyer(a, _conversation(a), "Je cherche un lot à Bizerte", [_outil("chercher_lots", gouvernorat="Bizerte")])
    v = _client(bulle)
    _envoyer(v, _conversation(v), "bonjour")
    _envoyer(v, _conversation(v), "re-bonjour")
    assert getattr(bulle["bancs"][-1], "memoire", "") == ""
    assert v.get("/memoire").json()["detail"]["code"] == "compte_requis"
    b = _client(bulle)
    _inscrire(b)
    _envoyer(b, _conversation(b), "bonjour")
    assert "Bizerte" not in getattr(bulle["bancs"][-1], "memoire", "")
    assert "Bizerte" not in (b.get("/memoire").json()["memoire"] or "")


def test_ancien_accord_sans_memoire_jusqu_a_acceptation(bulle):
    from app.api.dalila import accord
    c = _client(bulle)
    _inscrire(c)
    with _admin() as a:      # compte créé avec l'accord d'avant la mémoire
        a.execute("UPDATE assistant.promoteurs SET accord_version = '2026-11-29' WHERE id = "
                  "(SELECT max(id) FROM assistant.promoteurs)")
    _envoyer(c, _conversation(c), "Je cherche un lot à Gabès", [_outil("chercher_lots", gouvernorat="Gabès")])
    compte = c.get("/etat").json()["compte"]
    assert compte["memoire"] is False and compte["accord_a_jour"] is False
    _envoyer(c, _conversation(c), "bonjour")
    assert getattr(bulle["bancs"][-1], "memoire", "") == ""
    assert c.get("/memoire").json() == {"active": False, "memoire": None}

    assert c.post("/accord", json={"accord_version": "2026-11-29"}, headers=H).json()["detail"]["code"] == "accord_requis"
    r = c.post("/accord", json={"accord_version": accord()["version"]}, headers=H)
    assert r.status_code == 200 and r.json()["compte"]["memoire"] is True and r.json()["compte"]["accord_a_jour"]
    _envoyer(c, _conversation(c), "bonjour")
    assert "Gabès" in bulle["bancs"][-1].memoire
    assert _client(bulle).post("/accord", json={"accord_version": accord()["version"]}, headers=H).status_code == 401


def test_conversation_longue_affiche_et_reprend_les_derniers_messages(bulle):
    c = _client(bulle)
    cid = _conversation(c)
    _envoyer(c, cid, "premier")
    with _admin() as a:
        a.execute("INSERT INTO assistant.conversation_messages (conversation_id, role, texte) "
                  "SELECT %s, CASE WHEN i %% 2 = 1 THEN 'utilisateur' ELSE 'dalila' END, 'message ' || i "
                  "FROM generate_series(1, 210) i", (cid,))
    textes = [m["texte"] for m in c.get(f"/conversations/{cid}").json()["messages"]]
    assert len(textes) == 200 and textes[-1] == "message 210" and "premier" not in textes


# ---------- carte interactive pilotée par Dalila (29/11) ----------

def test_reponse_porte_l_action_de_carte_deduite_des_outils(bulle):
    from conftest import LOT_RAS_EL_MORJ_37
    c = _client(bulle)
    cid = _conversation(c)
    r = _envoyer(c, cid, "Montrez-moi le lot 37 de Ras El Morj", [
        {"outil": "details_lot", "arguments": {"numero": "37", "zone_nom": "Ras El Morj"},
         "resultat": {"donnees": {"lot": {"lot_id": LOT_RAS_EL_MORJ_37, "zone_id": 932119, "numero": "37"}}}}])
    assert r.json()["carte"] == {"zone_id": 932119, "lot_ids": [LOT_RAS_EL_MORJ_37], "focus": LOT_RAS_EL_MORJ_37}
    r = _envoyer(c, cid, "Quelles sont les démarches ?", [_outil("demarche", service="acquisition")])
    assert r.json()["carte"] is None                     # pas de lot ni de zone dans ce tour : la carte ne bouge pas


# ---------- voix dans la bulle (BF7-BF9) : relais vers le service « langues et voix » ----------

def test_voix_de_la_bulle_transcrit_lit_et_signale_le_silence(bulle, monkeypatch):
    from app.langue import client as langue
    recus = []

    def transcrire(audio, type_media, langue_):
        recus.append((audio, type_media, langue_))
        if audio == b"silence":
            raise langue.AucuneParole("aucune parole reconnue")
        return {"texte": "je cherche un terrain à Sfax", "langue": "fr", "modele": "small"}
    monkeypatch.setattr(langue, "transcrire", transcrire)
    monkeypatch.setattr(langue, "lire", lambda texte, l: {"audio_base64": "UklGRg==", "langue": "fr", "texte_lu": texte})
    monkeypatch.setattr(langue, "etat", lambda: {"disponible": True, "version": "0.8.1", "reconnaissance": "small"})
    c = _client(bulle)
    assert c.get("/voix/etat", headers={"Origin": SITE}).json() == {"disponible": True}     # rien de plus n'est montré
    r = c.post("/voix/transcrire", content=b"audio-webm", headers=H | {"Content-Type": "audio/webm"})
    assert r.status_code == 200 and r.json() == {"texte": "je cherche un terrain à Sfax", "langue": "fr"}
    assert recus == [(b"audio-webm", "audio/webm", "auto")]
    assert r.headers.get("access-control-allow-origin") == SITE
    # le texte reconnu n'est pas envoyé à Dalila : aucune conversation créée (BF7, la personne relit d'abord)
    assert c.get("/conversations").json()["conversations"] == []
    assert c.post("/voix/transcrire", content=b"silence", headers=H | {"Content-Type": "audio/webm"}).json() == \
        {"texte": "", "langue": None}
    assert c.post("/voix/transcrire", content=b"x", headers={"Content-Type": "audio/webm"}).status_code == 403
    assert c.post("/voix/lire", json={"texte": "Bonjour"}, headers=H).json()["audio_base64"] == "UklGRg=="
    assert c.post("/voix/lire", json={"texte": ""}, headers=H).status_code == 422
    assert c.post("/voix/lire", json={"texte": "x", "langue": "fr"}, headers=H).status_code == 422   # champ inconnu


def test_voix_de_la_bulle_service_absent_et_usage_borne(bulle, monkeypatch):
    from app.api import dalila
    from app.langue import client as langue

    def panne(*a, **k):
        raise langue.ServiceLangueIndisponible("ConnectError")
    monkeypatch.setattr(langue, "transcrire", panne)
    monkeypatch.setattr(langue, "lire", panne)
    c = _client(bulle)
    r = c.post("/voix/transcrire", content=b"audio", headers=H | {"Content-Type": "audio/webm"})
    assert r.status_code == 503 and r.json()["detail"] == {"code": "voix_indisponible"}        # sans trace
    assert c.post("/voix/lire", json={"texte": "Bonjour"}, headers=H).json()["detail"] == {"code": "voix_indisponible"}
    trop = c.post("/voix/transcrire", content=b"a", headers=H | {"Content-Type": "audio/webm",
                                                                 "Content-Length": str(langue.TAILLE_AUDIO_MAX + 1)})
    assert trop.status_code == 413
    # 120 demandes de voix par heure et par adresse
    monkeypatch.setattr(langue, "lire", lambda texte, l: {"audio_base64": ""})
    c2 = _client({"app": _monter(dalila.creer_app([SITE]))})
    codes = [c2.post("/voix/lire", json={"texte": "a"}, headers=H).status_code for _ in range(121)]
    assert codes[:120] == [200] * 120 and codes[120] == 429
