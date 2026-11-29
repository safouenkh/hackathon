"""Espace administrateur : sécurité, catégories, classement, formulaires, moteur, journal.

Sur la base `dalila` : un compte de test est créé puis supprimé ; tout ce que les tests modifient est remis
dans son état d'origine (catégories de test supprimées, classement et paramètres restaurés).
"""
import json
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.admin import securite
from app.config import get_settings
from app.main import app

pytestmark = pytest.mark.usefixtures("base_disponible")
H = {"X-Dalila-Admin": "1"}
MDP = "mot-de-passe-de-test-" + uuid.uuid4().hex


# ---------- sécurité (sans base) ----------

def test_mot_de_passe_jamais_en_clair_et_verifie():
    e = securite.hacher_mot_de_passe("secret-tres-long")
    assert "secret" not in e and e.startswith("scrypt$")
    assert securite.verifier_mot_de_passe("secret-tres-long", e)
    assert not securite.verifier_mot_de_passe("autre", e)
    assert not securite.verifier_mot_de_passe("x", None) and not securite.verifier_mot_de_passe("x", "abime")
    assert securite.hacher_mot_de_passe("a") != securite.hacher_mot_de_passe("a")      # sel aléatoire


def test_limite_des_tentatives():
    t = [0.0]
    lim = securite.LimiteTentatives(maximum=3, fenetre_s=10, horloge=lambda: t[0])
    for _ in range(3):
        lim.echec("ip:1")
    assert lim.bloque("ip:1") and not lim.bloque("ip:2")
    t[0] = 11.0
    assert not lim.bloque("ip:1")


# ---------- API ----------

def _admin():
    return psycopg.connect(get_settings().conninfo(admin=True))


@pytest.fixture(scope="module")
def compte():
    from scripts.creer_admin import creer
    ident = f"test-{uuid.uuid4().hex[:8]}"
    creer(get_settings().conninfo(admin=True), ident, "Compte de test", MDP)
    yield ident
    with _admin() as c:
        c.execute("DELETE FROM assistant.admin_comptes WHERE identifiant = %s", (ident,))
        c.execute("DELETE FROM assistant.journal_admin WHERE compte = %s OR objet_id = %s", (ident, ident))
        c.execute("DELETE FROM assistant.document_categories WHERE categorie_id IN "
                  "(SELECT id FROM assistant.categories WHERE code LIKE 'test\\_%')")
        c.execute("DELETE FROM assistant.categories WHERE code LIKE 'test\\_%'")


@pytest.fixture
def client(compte):
    from app.api.admin import _limite
    _limite._echecs.clear()
    c = TestClient(app, base_url="https://testserver")     # cookie « Secure » : HTTPS
    r = c.post("/api/admin/connexion", json={"identifiant": compte, "mot_de_passe": MDP}, headers=H)
    assert r.status_code == 200, r.text
    return c


def test_connexion_pose_un_cookie_protege(compte):
    c = TestClient(app, base_url="https://testserver")
    r = c.post("/api/admin/connexion", json={"identifiant": compte, "mot_de_passe": MDP}, headers=H)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie and "path=/api/admin" in cookie
    assert MDP not in r.text
    with _admin() as a:       # la base garde l'empreinte du jeton, jamais le jeton
        jeton = c.cookies.get("dalila_admin")
        assert a.execute("SELECT count(*) FROM assistant.admin_sessions WHERE jeton_sha256 = %s",
                         (securite.empreinte_jeton(jeton),)).fetchone()[0] == 1
        assert a.execute("SELECT count(*) FROM assistant.admin_sessions WHERE jeton_sha256 = %s",
                         (jeton,)).fetchone()[0] == 0


def test_mauvais_mot_de_passe_ou_compte_inconnu_meme_reponse(compte):
    from app.api.admin import _limite
    _limite._echecs.clear()
    c = TestClient(app, base_url="https://testserver")
    a = c.post("/api/admin/connexion", json={"identifiant": compte, "mot_de_passe": "faux"}, headers=H)
    b = c.post("/api/admin/connexion", json={"identifiant": "inconnu-xyz", "mot_de_passe": "faux"}, headers=H)
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    _limite._echecs.clear()


def test_trop_de_tentatives_bloque_meme_le_bon_mot_de_passe(compte):
    from app.api.admin import _limite
    _limite._echecs.clear()
    c = TestClient(app, base_url="https://testserver")
    for _ in range(securite.TENTATIVES_MAX):
        c.post("/api/admin/connexion", json={"identifiant": compte, "mot_de_passe": "faux"}, headers=H)
    r = c.post("/api/admin/connexion", json={"identifiant": compte, "mot_de_passe": MDP}, headers=H)
    assert r.status_code == 429
    _limite._echecs.clear()


def test_sans_session_rien_n_est_lisible():
    c = TestClient(app, base_url="https://testserver")
    for chemin in ("/api/admin/moi", "/api/admin/tableau", "/api/admin/documents", "/api/admin/journal"):
        assert c.get(chemin).status_code == 401


def test_modification_sans_en_tete_admin_refusee(client):
    r = client.post("/api/admin/categories", json={"code": "test_csrf", "nom": "X"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "en_tete_admin_absent"


def test_deconnexion_ferme_la_session(compte):
    c = TestClient(app, base_url="https://testserver")
    c.post("/api/admin/connexion", json={"identifiant": compte, "mot_de_passe": MDP}, headers=H)
    jeton = c.cookies.get("dalila_admin")
    assert c.post("/api/admin/deconnexion", headers=H).status_code == 200
    c.cookies.set("dalila_admin", jeton, domain="testserver.local", path="/api/admin")
    assert TestClient(app, base_url="https://testserver", cookies={"dalila_admin": jeton}).get(
        "/api/admin/moi").status_code == 401


def test_categorie_creee_modifiee_et_journalisee(client, compte):
    code = f"test_{uuid.uuid4().hex[:6]}"
    r = client.post("/api/admin/categories", json={"code": code, "nom": "Essai", "outils": ["avantages"]}, headers=H)
    assert r.status_code == 201 and r.json()["outils"] == ["avantages"] and r.json()["documents"] == 0
    cid = r.json()["id"]
    assert client.post("/api/admin/categories", json={"code": code, "nom": "Doublon"}, headers=H).status_code == 409
    assert client.patch(f"/api/admin/categories/{cid}", json={"outils": ["inventé"]}, headers=H).status_code == 422
    r = client.patch(f"/api/admin/categories/{cid}", json={"nom": "Essai 2", "actif": False}, headers=H)
    assert r.json()["nom"] == "Essai 2" and r.json()["actif"] is False
    with _admin() as a:
        lignes = a.execute("SELECT action, avant, apres FROM assistant.journal_admin WHERE compte = %s AND "
                           "objet = 'categorie' AND objet_id = %s ORDER BY id", (compte, str(cid))).fetchall()
    assert [l[0] for l in lignes] == ["creer", "modifier"]
    assert lignes[1][1] == {"nom": "Essai", "actif": True} and lignes[1][2] == {"nom": "Essai 2", "actif": False}


def test_classement_d_un_document_puis_restauration(client):
    with _admin() as a:
        doc = a.execute("SELECT min(id) FROM assistant.documents WHERE type = 'formulaire'").fetchone()[0]
    avant = client.get(f"/api/admin/documents/{doc}").json()["categories"]
    try:
        r = client.put(f"/api/admin/documents/{doc}/categories", json={"categories": avant + ["services_afi"]},
                       headers=H)
        assert sorted(r.json()["categories"]) == sorted(set(avant + ["services_afi"]))
        assert client.put(f"/api/admin/documents/{doc}/categories", json={"categories": ["inexistante"]},
                          headers=H).status_code == 422
        assert client.put("/api/admin/documents/999999999/categories", json={"categories": []},
                          headers=H).status_code == 404
    finally:
        client.put(f"/api/admin/documents/{doc}/categories", json={"categories": avant}, headers=H)
    assert client.get(f"/api/admin/documents/{doc}").json()["categories"] == avant


def test_liste_des_documents_filtree_par_categorie(client):
    with _admin() as a:
        attendu = a.execute("SELECT count(*) FROM assistant.document_categories dc JOIN assistant.categories k "
                            "ON k.id = dc.categorie_id WHERE k.code = 'demarches_administratives'").fetchone()[0]
    r = client.get("/api/admin/documents", params={"categorie": "demarches_administratives", "par_page": 10}).json()
    assert r["total"] == attendu and len(r["documents"]) == 10
    assert all("demarches_administratives" in d["categories"] for d in r["documents"])


def test_formulaires_avec_services_et_lieux_de_depot(client):
    r = client.get("/api/admin/formulaires").json()
    par_code = {f["code"]: f for f in r["formulaires"]}
    acq = par_code["demande_acquisition"]["services"]
    assert {s["parcours"] for s in acq} == {"acquisition-developpement-regional", "acquisition-littoral-grand-tunis"}
    assert all(s["lieux_depot"] for s in acq)
    admin = par_code["demande_service_administratif"]["services"]
    assert len(admin) == 6 and [s for s in admin if s["service"] == "mainlevee"][0]["lieux_depot"] == []
    assert [p["parcours"] for p in r["parcours_sans_formulaire"]] == ["vente-encheres-publiques"]


def test_choix_du_moteur_applique_au_banc_puis_restaure(client):
    from app.admin import parametres as params
    with _admin() as a:
        avant = a.execute("SELECT cle, valeur, modifie_par FROM assistant.parametres").fetchall()
    try:
        r = client.put("/api/admin/moteur", json={"llm_moteur": "ollama", "ollama_model": "modele-test:1b"},
                       headers=H)
        assert r.status_code == 200 and r.json()["llm_moteur"] == "ollama"
        s = params.effectifs(get_settings())
        assert s.llm_moteur == "ollama" and s.ollama_model == "modele-test:1b"
        assert client.put("/api/admin/moteur", json={"llm_moteur": "autre"}, headers=H).status_code == 422
    finally:
        with _admin() as a:
            a.execute("DELETE FROM assistant.parametres")
            for cle, valeur, par in avant:
                a.execute("INSERT INTO assistant.parametres (cle, valeur, modifie_par) VALUES (%s, %s, %s)",
                          (cle, valeur, par))


def test_tableau_de_bord_metier_sur_la_base(client):
    from datetime import datetime, timedelta, timezone

    from app.admin import analytique
    au = datetime.now(timezone.utc).astimezone(analytique.FUSEAU).date()
    du = au - timedelta(days=6)
    r = client.get("/api/admin/tableau", params={"du": str(du), "au": str(au), "simulation": "false"})
    assert r.status_code == 200, r.text
    t = r.json()
    debut, fin, _ = analytique.periode(du, au)
    with _admin() as a:                                                  # comptages indépendants, en SQL
        recherches = a.execute(
            "SELECT count(DISTINCT m.conversation_id) FROM assistant.conversation_messages m, "
            "jsonb_array_elements(m.outils) o WHERE m.cree_le >= %s AND m.cree_le < %s "
            "AND o.value->>'outil' IN ('chercher_lots', 'lots_proches')", (debut, fin)).fetchone()[0]
        formulaires = a.execute("SELECT count(*) FROM assistant.demandes WHERE envoyee_le >= %s AND envoyee_le < %s",
                                (debut, fin)).fetchone()[0]
        recherches_sim = a.execute(
            "SELECT count(DISTINCT conversation) FROM assistant.simulation_appels WHERE cree_le >= %s AND cree_le < %s "
            "AND outil IN ('chercher_lots', 'lots_proches')", (debut, fin)).fetchone()[0]
        formulaires_sim = a.execute("SELECT count(*) FROM assistant.simulation_formulaires "
                                    "WHERE envoyee_le >= %s AND envoyee_le < %s", (debut, fin)).fetchone()[0]
        conversations_sim = a.execute("SELECT count(DISTINCT conversation) FROM assistant.simulation_appels").fetchone()[0]
        lots_surface = a.execute("SELECT count(*) FROM afi.lots WHERE lot_sup_lotis > 0").fetchone()[0]
        services = a.execute("SELECT count(*) FROM assistant.services WHERE actif").fetchone()[0]
        contacts = [v for ligne in a.execute("SELECT * FROM assistant.demande_contacts LIMIT 20").fetchall()
                    for v in ligne if isinstance(v, str) and len(v) > 5]
    valeurs = {x["cle"]: x["total"] for x in t["series"]}
    assert valeurs["recherches"] == recherches and valeurs["formulaires"] == formulaires
    assert len(t["services"]) == services and len(t["points"]) == 7 and "besoins" not in t
    assert t["offre_source"]["type"] in ("dump", "carte_publique")
    assert t["simulation"] == {"conversations": conversations_sim, "formulaires": t["simulation"]["formulaires"],
                               "incluse": False}
    assert [s["libelle"] for s in t["surfaces"]] == list(analytique.TRANCHES["surface_m2"][1])
    assert 0 < sum(s["disponibles"] for s in t["surfaces"]) <= lots_surface
    assert not any(v in r.text for v in contacts)                        # aucun contact dans les totaux
    # usage simulé (migration 0024) : ajouté aux vrais chiffres seulement s'il est demandé (par défaut oui)
    s = client.get("/api/admin/tableau", params={"du": str(du), "au": str(au)}).json()
    totaux = {x["cle"]: x["total"] for x in s["series"]}
    assert s["simulation"]["incluse"] == bool(conversations_sim)
    assert totaux["recherches"] == recherches + recherches_sim and totaux["formulaires"] == formulaires + formulaires_sim
    o = client.get("/api/admin/tableau", params={"filtre": "origine:etranger"})
    assert o.status_code == 200 and o.json()["filtres_actifs"] == {"origine": "etranger"}

    # Sans paramètre : 30 derniers jours ; un jour à venir est ramené à aujourd'hui ; un seul jour : à l'heure
    assert len(client.get("/api/admin/tableau").json()["points"]) == 30
    assert client.get("/api/admin/tableau", params={"du": str(au), "au": str(au + timedelta(days=3))}).json()["grain"] == "heure"
    f = client.get("/api/admin/tableau", params={"filtre": ["gouvernorat:Sfax", "secteur:industrie"]}).json()
    assert f["filtres_actifs"] == {"gouvernorat": "Sfax", "secteur": "industrie"}
    assert next(x for x in f["series"] if x["cle"] == "formulaires")["total"] is None
    for mauvais in ({"du": str(au), "au": str(du)}, {"du": "2001-01-01"}, {"du": "pas-une-date"},
                    {"filtre": "inconnu:x"}, {"filtre": "secteur:"}, {"filtre": ["secteur:a"] * 13}):
        assert client.get("/api/admin/tableau", params=mauvais).status_code == 422, mauvais


def _gestion():
    s = get_settings()
    return psycopg.connect(psycopg.conninfo.make_conninfo(s.conninfo(), user=s.postgres_gestion_user,
                                                          password=s.postgres_gestion_password.get_secret_value()))


def test_role_gestion_lit_les_demandes_sans_les_modifier_ni_toucher_au_journal():
    # Migration 0014 : l'admin de l'AFI lit les formulaires reçus et le contact consenti, en lecture seule.
    with _gestion() as c:
        c.execute("SELECT count(*) FROM assistant.demande_contacts").fetchone()
        c.execute("SELECT valeurs FROM assistant.demandes LIMIT 1").fetchall()
        for requete in ("UPDATE assistant.demandes SET statut = 'envoyee'",
                        "DELETE FROM assistant.demande_contacts",
                        "UPDATE assistant.journal_admin SET compte = 'x'",
                        "DELETE FROM assistant.journal_admin",
                        "DELETE FROM assistant.simulation_appels",             # migration 0024 : lecture seule
                        "INSERT INTO assistant.simulation_formulaires (lot, envoyee_le, service) "
                        "VALUES ('x', now(), 'acquisition')",
                        "SELECT count(*) FROM afi.lots"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(requete)
            c.rollback()


# ---------- lieux de dépôt : brouillon, publication, abandon ----------

PARCOURS = "main-levee"           # démarche dont les sources ne donnent aucun lieu de dépôt (28/11)


@pytest.fixture
def parcours_restaure():
    """Remet la démarche comme avant : les versions créées par le test sont retirées, la v d'origine republiée.
    Les déclencheurs (versions figées) sont suspendus le temps du nettoyage, par le propriétaire des tables."""
    with _admin() as a:
        pid, vid, maxi = a.execute(
            "SELECT p.id, v.id, (SELECT max(numero) FROM assistant.parcours_versions WHERE parcours_id = p.id) "
            "FROM assistant.parcours p JOIN assistant.parcours_versions v ON v.parcours_id = p.id AND v.statut = 'publie' "
            "WHERE p.code = %s", (PARCOURS,)).fetchone()
        journal = a.execute("SELECT coalesce(max(id), 0) FROM assistant.journal_admin").fetchone()[0]
    yield pid, vid
    with _admin() as a:
        a.execute("ALTER TABLE assistant.parcours_versions DISABLE TRIGGER parcours_versions_figees")
        a.execute("ALTER TABLE assistant.parcours_elements DISABLE TRIGGER parcours_elements_figes")
        a.execute("DELETE FROM assistant.parcours_versions WHERE parcours_id = %s AND numero > %s", (pid, maxi))
        a.execute("UPDATE assistant.parcours_versions SET statut = 'publie' WHERE id = %s", (vid,))
        a.execute("ALTER TABLE assistant.parcours_versions ENABLE TRIGGER parcours_versions_figees")
        a.execute("ALTER TABLE assistant.parcours_elements ENABLE TRIGGER parcours_elements_figes")
        a.execute("DELETE FROM assistant.journal_admin WHERE id > %s AND objet = 'parcours' AND objet_id = %s",
                  (journal, PARCOURS))


def _dalila(service="mainlevee"):
    from app.processing.registre import executer
    d = executer("demarche", {"service": service})
    return next(p for p in d.donnees.parcours if p.code == PARCOURS), d.avertissements


def test_lieux_de_depot_brouillon_invisible_puis_publie(client, compte, parcours_restaure):
    pid, v_origine = parcours_restaure
    r = client.get(f"/api/admin/parcours/{PARCOURS}/depot").json()
    assert r["publie"]["numero"] == 1 and r["brouillon"] is None and r["dalila_dit"] == []
    lieux = [{"texte": "Bureau d'ordre de l'AFI, siège", "url": "https://www.afi.nat.tn/"},
             {"texte": "Puis la recette des finances du gouvernorat", "url": None}]
    r = client.put(f"/api/admin/parcours/{PARCOURS}/depot", json={"lieux": lieux}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["brouillon"]["lieux"] == lieux and r.json()["brouillon"]["origine"] == "admin"
    p, _ = _dalila()
    assert p.lieu_depot == [] and p.version == 1                         # brouillon : jamais montré
    with _admin() as a:                                                  # le brouillon copie la v publiée à l'identique
        bid = a.execute("SELECT id FROM assistant.parcours_versions WHERE parcours_id = %s AND statut = 'brouillon'",
                        (pid,)).fetchone()[0]
        cols = "type, groupe, ordre, titre, texte, texte_source, montant_dt, url, a_verifier, note_verification"
        def arbre(v):
            return sorted(a.execute(f"SELECT {cols}, (SELECT p.ordre FROM assistant.parcours_elements p "
                                    f"WHERE p.id = e.parent_id) FROM assistant.parcours_elements e "
                                    f"WHERE version_id = %s AND type <> 'depot'", (v,)).fetchall(), key=repr)
        assert arbre(bid) == arbre(v_origine)

    assert client.post(f"/api/admin/parcours/{PARCOURS}/publier", json={"source": ""}, headers=H).status_code == 422
    r = client.post(f"/api/admin/parcours/{PARCOURS}/publier", json={"source": "Note de test"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["publie"]["numero"] == 2 and r.json()["brouillon"] is None
    assert r.json()["dalila_dit"][:2] == [l["texte"] for l in lieux]
    p, avert = _dalila()
    assert p.lieu_depot[:2] == [l["texte"] for l in lieux] and p.version == 2
    assert not any(a.code == "lieu_depot_non_precise" and a.detail == PARCOURS for a in avert)
    with _admin() as a:
        assert a.execute("SELECT statut FROM assistant.parcours_versions WHERE id = %s", (v_origine,)).fetchone()[0] == "archive"
        actions = [x[0] for x in a.execute("SELECT action FROM assistant.journal_admin WHERE compte = %s AND objet = "
                                           "'parcours' AND objet_id = %s ORDER BY id", (compte, PARCOURS))]
        apres = a.execute("SELECT apres FROM assistant.journal_admin WHERE compte = %s AND action = 'publier' "
                          "ORDER BY id DESC LIMIT 1", (compte,)).fetchone()[0]
    assert actions == ["creer_brouillon", "modifier_lieux", "publier"]
    assert apres["source"] == "Note de test" and apres["version"] == 2
    assert client.post(f"/api/admin/parcours/{PARCOURS}/publier", json={"source": "x y z"},
                       headers=H).json()["detail"]["code"] == "aucun_brouillon"


def test_brouillon_abandonne_sans_toucher_la_version_publiee(client, parcours_restaure):
    assert client.delete(f"/api/admin/parcours/{PARCOURS}/brouillon", headers=H).status_code == 409
    client.put(f"/api/admin/parcours/{PARCOURS}/depot", json={"lieux": [{"texte": "Lieu provisoire"}]}, headers=H)
    r = client.delete(f"/api/admin/parcours/{PARCOURS}/brouillon", headers=H)
    assert r.status_code == 200 and r.json()["brouillon"] is None and r.json()["publie"]["numero"] == 1
    assert _dalila()[0].lieu_depot == []


def test_lieux_de_depot_controles(client, parcours_restaure):
    url = f"/api/admin/parcours/{PARCOURS}/depot"
    double = [{"texte": "Siège de l'AFI"}, {"texte": "siège de l'afi"}]
    assert client.put(url, json={"lieux": double}, headers=H).json()["detail"]["code"] == "lieu_en_double"
    for faux in ([{"texte": "ok ok", "url": "javascript:alert(1)"}], [{"texte": "a"}], [{"texte": "x" * 501}],
                 [{"texte": f"Lieu {i}"} for i in range(11)]):
        assert client.put(url, json={"lieux": faux}, headers=H).status_code == 422
    assert client.put("/api/admin/parcours/inconnu-xyz/depot", json={"lieux": []}, headers=H).status_code == 404
    assert client.put(url, json={"lieux": []}).status_code == 403                        # sans en-tête anti-CSRF
    with _admin() as a:
        assert a.execute("SELECT count(*) FROM assistant.parcours_versions v JOIN assistant.parcours p ON p.id = "
                         "v.parcours_id WHERE p.code = %s AND v.statut = 'brouillon'", (PARCOURS,)).fetchone()[0] == 0


def test_formulaires_signalent_le_brouillon(client, parcours_restaure):
    client.put(f"/api/admin/parcours/{PARCOURS}/depot", json={"lieux": [{"texte": "Lieu provisoire"}]}, headers=H)
    services = [s for f in client.get("/api/admin/formulaires").json()["formulaires"] for s in f["services"]]
    assert {s["parcours"]: s["brouillon"] for s in services}[PARCOURS] == 2


# ---------- documents : ajout, fichier, désactivation, indexation ----------

ORG_TEST = "Organisme de test"


@pytest.fixture
def documents_de_test(monkeypatch, tmp_path):
    """Fichiers rangés dans un dossier temporaire ; tout ce que le test ajoute en base est retiré ensuite."""
    import app.sources.stockage as stockage
    monkeypatch.setattr(stockage, "dossier_stockage", lambda: tmp_path)
    with _admin() as a:
        maxi = a.execute("SELECT coalesce(max(id), 0) FROM assistant.documents").fetchone()[0]
        maxs = a.execute("SELECT coalesce(max(id), 0) FROM assistant.sources").fetchone()[0]
    yield tmp_path
    with _admin() as a:
        ids = [r[0] for r in a.execute("SELECT id FROM assistant.documents WHERE id > %s", (maxi,))]
        a.execute("DELETE FROM assistant.ingestion_runs WHERE version_id IN (SELECT id FROM assistant.document_versions "
                  "WHERE document_id = ANY(%s))", (ids,))
        a.execute("DELETE FROM assistant.document_chunks WHERE version_id IN (SELECT id FROM "
                  "assistant.document_versions WHERE document_id = ANY(%s))", (ids,))
        a.execute("DELETE FROM assistant.fichiers WHERE document_id = ANY(%s)", (ids,))
        a.execute("DELETE FROM assistant.document_versions WHERE document_id = ANY(%s)", (ids,))
        a.execute("DELETE FROM assistant.document_categories WHERE document_id = ANY(%s)", (ids,))
        a.execute("DELETE FROM assistant.documents WHERE id = ANY(%s)", (ids,))
        a.execute("DELETE FROM assistant.sources WHERE id > %s AND organisation = %s", (maxs, ORG_TEST))
        a.execute("DELETE FROM assistant.journal_admin WHERE objet = 'document' AND objet_id = ANY(%s)",
                  ([str(i) for i in ids],))


def _nouveau(client, **kw):
    corps = {"titre": "Guide de test des incitations", "type": "page_organisme", "organisation": ORG_TEST,
             "url": None, "langue": "fr", "categories": ["avantages"]} | kw
    return client.post("/api/admin/documents", json=corps, headers=H)


def _deposer(client, did, nom, octets):
    return client.put(f"/api/admin/documents/{did}/fichier", params={"nom": nom}, content=octets,
                      headers=H | {"Content-Type": "application/octet-stream"})


MD = ("# Primes à l'investissement\n\nLa prime de développement régional couvre une part du coût du projet. "
      "Les conditions sont fixées par décret.\n\n## Dossier\n\nLe dossier est déposé auprès de l'organisme.\n").encode()


def test_document_cree_puis_fichier_depose_lu_et_telechargeable(client, documents_de_test):
    r = _nouveau(client)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["actif"] and d["categories"] == ["avantages"] and d["organisation"] == ORG_TEST and d["versions"] == 0
    assert _nouveau(client, type="type_invente").json()["detail"]["code"] == "type_inconnu"
    assert _nouveau(client, categories=["inexistante"]).status_code == 422

    r = _deposer(client, d["id"], "../../Guide incitations.md", MD)
    assert r.status_code == 200, r.text
    assert r.json()["texte"] and r.json()["passages"] >= 1 and r.json()["fichier"] == "Guide incitations.md"
    detail = client.get(f"/api/admin/documents/{d['id']}").json()
    assert detail["versions"] == 1 and detail["passages"] == r.json()["passages"]
    f = detail["liste_fichiers"][0]
    rangés = [p for p in documents_de_test.rglob("*") if p.is_file()]
    assert [p.relative_to(documents_de_test).as_posix() for p in rangés] == [f"documents/{d['id']}/v1/Guide incitations.md"]
    t = client.get(f"/api/admin/fichiers/{f['id']}")
    assert t.content == MD and "attachment" in t.headers["content-disposition"]
    assert t.headers["x-content-type-options"] == "nosniff"

    # même contenu : refusé, rien de plus sur disque ; nouveau contenu : version 2, la 1 reste
    assert _deposer(client, d["id"], "autre.md", MD).json()["detail"]["code"] == "version_identique"
    assert len([p for p in documents_de_test.rglob("*") if p.is_file()]) == 1
    assert _deposer(client, d["id"], "guide v2.md", MD + b"\nMise a jour.\n").status_code == 200
    assert client.get(f"/api/admin/documents/{d['id']}").json()["versions"] == 2
    with _admin() as a:
        actions = [x[0] for x in a.execute("SELECT action FROM assistant.journal_admin WHERE objet = 'document' "
                                           "AND objet_id = %s ORDER BY id", (str(d["id"]),))]
    assert actions == ["creer", "classer", "nouvelle_version", "nouvelle_version"]


def test_fichier_refuse_si_le_contenu_ne_correspond_pas(client, documents_de_test):
    did = _nouveau(client).json()["id"]
    for nom, octets, code in (("faux.pdf", b"bonjour", "contenu_ne_correspond_pas"),
                              ("outil.exe", b"MZ\x90\x00", "format_non_accepte"),
                              ("vide.md", b"", "fichier_vide"),
                              ("binaire.md", b"\x00\x01\x02", "contenu_ne_correspond_pas")):
        r = _deposer(client, did, nom, octets)
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, (nom, r.text)
    assert _deposer(client, did, "x.md", MD).status_code == 200
    assert client.put(f"/api/admin/documents/{did}/fichier", params={"nom": "y.md"}, content=MD).status_code == 403
    assert not list((documents_de_test / "depots_en_cours").glob("*"))           # aucun reste de dépôt


def test_pdf_scanne_garde_sans_texte(client, documents_de_test):
    import io

    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(width=595, height=842)
    tampon = io.BytesIO()
    w.write(tampon)
    did = _nouveau(client).json()["id"]
    r = _deposer(client, did, "scan.pdf", tampon.getvalue())
    assert r.status_code == 200 and r.json()["texte"] is False and r.json()["sans_texte"] == "pdf_sans_texte"
    assert r.json()["passages"] == 0
    assert client.post(f"/api/admin/documents/{did}/indexer", headers=H).json()["detail"]["code"] == "aucun_passage"


def test_document_desactive_n_est_plus_lu_par_dalila(client, documents_de_test):
    from app.db import get_engine
    from app.repositories.documents import documents_des_outils
    did = _nouveau(client).json()["id"]
    _deposer(client, did, "guide.md", MD)
    with get_engine().connect() as c:
        assert did in documents_des_outils(c, ["avantages"])
    r = client.patch(f"/api/admin/documents/{did}", json={"actif": False}, headers=H)
    assert r.status_code == 200 and r.json()["actif"] is False
    with get_engine().connect() as c:
        assert did not in documents_des_outils(c, ["avantages"])
        from app.repositories.documents import passages_a_indexer
        assert did not in {p["document_id"] for p in passages_a_indexer(c)}
    assert client.get("/api/admin/documents", params={"etat": "desactives", "organisation": ORG_TEST}).json()["total"] == 1
    r = client.patch(f"/api/admin/documents/{did}", json={"actif": True, "titre": "Nouveau titre"}, headers=H)
    assert r.json()["actif"] and r.json()["titre"] == "Nouveau titre"
    with _admin() as a:
        actions = [x[0] for x in a.execute("SELECT action FROM assistant.journal_admin WHERE objet = 'document' "
                                           "AND objet_id = %s ORDER BY id", (str(did),))]
    assert actions[-2:] == ["desactiver", "modifier"]


def test_document_d_une_demarche_publiee_jamais_desactive(client):
    with _admin() as a:
        did = a.execute("SELECT dv.document_id FROM assistant.parcours_versions v JOIN assistant.document_versions dv "
                        "ON dv.id = v.document_version_id WHERE v.statut = 'publie' LIMIT 1").fetchone()[0]
    r = client.patch(f"/api/admin/documents/{did}", json={"actif": False}, headers=H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "document_lie"
    assert client.get(f"/api/admin/documents/{did}").json()["actif"] is True


class _Encodeur:
    nom, dimension = "test-encodeur", 8

    def passages(self, textes):
        from app.semantique.passages import VecteurHybride
        return [VecteurHybride([float(len(t) % 7 + 1)] + [1.0] * 7, {len(t): 1.0}) for t in textes]

    def requete(self, texte):
        return self.passages([texte])[0]


def test_indexation_d_un_document_remplace_l_ancienne_version(client, documents_de_test, monkeypatch):
    qdrant_client = pytest.importorskip("qdrant_client")
    from app.semantique import passages as sem
    q = qdrant_client.QdrantClient(":memory:")
    collection = get_settings().qdrant_collection_passages
    sem.creer_collection(q, collection, _Encodeur())
    monkeypatch.setattr(sem, "client_qdrant", lambda: q)
    monkeypatch.setattr(sem, "encodeur", lambda: _Encodeur())

    did = _nouveau(client).json()["id"]
    sans_categorie = _nouveau(client, categories=[]).json()["id"]
    assert client.post(f"/api/admin/documents/{sans_categorie}/indexer", headers=H).json()["detail"]["code"] \
        == "document_non_lu_par_dalila"
    v1 = _deposer(client, did, "a.md", MD).json()
    assert client.post(f"/api/admin/documents/{did}/indexer", headers=H).status_code == 202
    v2 = _deposer(client, did, "b.md", MD + b"\n## Nouveau\n\nTexte ajoute pour la seconde version du guide.\n").json()
    r = client.post(f"/api/admin/documents/{did}/indexer", headers=H)
    assert r.status_code == 202 and r.json()["version_id"] == v2["version_id"]
    points, _ = q.scroll(collection, limit=100, with_payload=True)
    assert {p.payload["version_id"] for p in points if p.payload["document_id"] == did} == {v2["version_id"]}
    assert v1["version_id"] != v2["version_id"]
    detail = client.get(f"/api/admin/documents/{did}").json()
    assert detail["indexations"][0]["status"] == "reussi" and detail["indexations"][0]["counts"]["passages"] == v2["passages"]


# ---------- onglets en lecture : SICAD, fiches AFI, lots ----------

def test_onglet_sicad_avec_liens_et_filtres(client):
    with _admin() as a:
        total = a.execute("SELECT count(*) FROM assistant.documents WHERE type = 'fiche_sicad'").fetchone()[0]
        env = a.execute("SELECT count(DISTINCT d.id) FROM assistant.documents d JOIN assistant.document_versions v "
                        "ON v.document_id = d.id JOIN assistant.demarches_externes de ON de.version_id = v.id "
                        "WHERE d.type = 'fiche_sicad' AND de.secteur = 'Environnement'").fetchone()[0]
    r = client.get("/api/admin/sicad", params={"par_page": 100}).json()
    assert r["total"] == total and sum(s["n"] for s in r["secteurs"]) == total
    assert all(f["url"].startswith("http") for f in r["fiches"])
    assert client.get("/api/admin/sicad", params={"secteur": "Environnement"}).json()["total"] == env
    cdc = client.get("/api/admin/sicad", params={"type_fiche": "cahier_des_charges", "par_page": 100}).json()
    assert cdc["fiches"] and all(f["type_fiche"] == "cahier_des_charges" for f in cdc["fiches"])
    org = r["organismes"][0]["valeur"]
    assert all(org in f["organismes"] for f in client.get("/api/admin/sicad", params={"organisme": org}).json()["fiches"])


def test_onglet_fiches_afi(client):
    with _admin() as a:
        total = a.execute("SELECT count(*) FROM assistant.documents WHERE type = 'fiche_afi'").fetchone()[0]
    r = client.get("/api/admin/fiches-afi", params={"par_page": 100}).json()
    assert r["total"] == total == len(r["fiches"])
    assert all(isinstance(f["fiche"], int) and f["question"] and not f["reponse"].startswith("#") for f in r["fiches"])
    assert client.get("/api/admin/fiches-afi", params={"q": "Manouba"}).json()["total"] >= 1


def test_onglet_lots_lecture_seule_sans_champ_interdit(client):
    from app.db import get_engine
    from sqlalchemy import text
    with get_engine().connect() as c:
        tous = c.execute(text("SELECT count(*) FROM afi.lots")).scalar_one()
        # Disponibles : étape 1, hors zones masquées sur la carte publique (zone_show = 0, décision du 29/11)
        dispo = c.execute(text("SELECT count(*) FROM afi.lots l LEFT JOIN afi.zones z ON z.code_zone::text = l.zone_id "
                               "WHERE l.lot_etape = 1 AND z.zone_show IS DISTINCT FROM 0")).scalar_one()
        orphelins = c.execute(text("SELECT count(*) FROM afi.lots l LEFT JOIN afi.zones z "
                                   "ON z.code_zone::text = l.zone_id WHERE z.code_zone IS NULL")).scalar_one()
    r = client.get("/api/admin/lots").json()
    assert r["total"] == tous and sum(r["par_statut"].values()) == tous and len(r["lots"]) == 25
    assert client.get("/api/admin/lots", params={"statut": "disponible"}).json()["total"] == dispo == r["par_statut"]["disponible"]
    o = client.get("/api/admin/lots", params={"orphelins": True, "par_page": 50}).json()
    assert o["total"] == orphelins and all("lot_orphelin" in l["avertissements"] for l in o["lots"])
    zone = r["zones"][0]["code"]
    assert all(l["zone_id"] == zone for l in client.get("/api/admin/lots", params={"zone": zone}).json()["lots"])
    texte = client.get("/api/admin/lots", params={"par_page": 100}).text.lower()
    for interdit in ("promoteur", "contrat", "dossier", "inv_id", "lot_projet"):
        assert interdit not in texte
    assert client.post("/api/admin/lots", headers=H).status_code == 405                 # aucune écriture


# ---------- liens des organismes (migration 0012) ----------

@pytest.fixture
def liens_restaures():
    with _admin() as a:
        maxi = a.execute("SELECT coalesce(max(id), 0) FROM assistant.liens_organismes").fetchone()[0]
        etat = a.execute("SELECT id, organisation, sujet, titre, actif, note, modifie_par, modifie_le "
                         "FROM assistant.liens_organismes").fetchall()
        docs = a.execute("SELECT id, actif, modifie_par, modifie_le FROM assistant.documents").fetchall()
    yield
    with _admin() as a:
        ids = [r[0] for r in a.execute("SELECT id FROM assistant.liens_organismes WHERE id > %s", (maxi,))]
        a.execute("DELETE FROM assistant.liens_organismes WHERE id = ANY(%s)", (ids,))
        for i, org, suj, tit, act, note, par, le in etat:
            a.execute("UPDATE assistant.liens_organismes SET organisation = %s, sujet = %s, titre = %s, actif = %s, "
                      "note = %s, modifie_par = %s, modifie_le = %s WHERE id = %s", (org, suj, tit, act, note, par, le, i))
        for i, act, par, le in docs:
            a.execute("UPDATE assistant.documents SET actif = %s, modifie_par = %s, modifie_le = %s WHERE id = %s "
                      "AND (actif, modifie_par, modifie_le) IS DISTINCT FROM (%s, %s, %s)", (act, par, le, i, act, par, le))
        a.execute("DELETE FROM assistant.journal_admin WHERE objet = 'lien'")


def test_liens_en_base_avec_leur_etat_de_lecture(client):
    r = client.get("/api/admin/liens").json()
    with _admin() as a:
        assert len(r["liens"]) == a.execute("SELECT count(*) FROM assistant.liens_organismes").fetchone()[0] >= 33
    lus = [l for l in r["liens"] if l["statut_lecture"] == "ok"]
    assert lus and all(l["document_id"] and l["passages"] > 0 for l in lus)
    assert [l for l in r["liens"] if l["lien_seul"]][0]["document_id"] is None       # contenu jamais stocké
    assert {x["organisation"] for x in r["a_trouver"]} == {"TIA"}


def test_lien_ajoute_puis_desactive_avec_ses_documents(client, liens_restaures):
    from app.sources.liens import liens_actifs
    corps = {"organisation": "APII", "sujet": "avantages", "titre": "Page de test", "url": "https://example.org/test-lien"}
    r = client.post("/api/admin/liens", json=corps, headers=H)
    assert r.status_code == 201 and r.json()["actif"] and r.json()["statut_lecture"] is None
    assert client.post("/api/admin/liens", json=corps, headers=H).status_code == 409
    assert client.post("/api/admin/liens", json=corps | {"url": "ftp://x"}, headers=H).status_code == 422
    assert client.post("/api/admin/liens", json=corps | {"url": "https://a.org/2", "sujet": "Pas Bon"}, headers=H).status_code == 422
    with psycopg.connect(get_settings().conninfo()) as c:
        assert "https://example.org/test-lien" in {l["url"] for l in liens_actifs(c)}

    lu = next(l for l in client.get("/api/admin/liens").json()["liens"] if l["statut_lecture"] == "ok")
    r = client.patch(f"/api/admin/liens/{lu['id']}", json={"actif": False}, headers=H)
    assert r.status_code == 200 and r.json()["actif"] is False
    assert client.get(f"/api/admin/documents/{lu['document_id']}").json()["actif"] is False
    with psycopg.connect(get_settings().conninfo()) as c:
        assert lu["url"] not in {l["url"] for l in liens_actifs(c)}
    client.patch(f"/api/admin/liens/{lu['id']}", json={"actif": True}, headers=H)
    assert client.get(f"/api/admin/documents/{lu['document_id']}").json()["actif"] is True
    with _admin() as a:
        actions = [x[0] for x in a.execute("SELECT action FROM assistant.journal_admin WHERE objet = 'lien' "
                                           "AND objet_id = %s ORDER BY id", (str(lu["id"]),))]
    assert actions == ["desactiver", "reactiver"]
    assert client.patch("/api/admin/liens/999999999", json={"titre": "x y"}, headers=H).status_code == 404


# ---------- ancien et nouveau régime (migration 0013) ----------

@pytest.fixture
def regimes_restaures():
    with _admin() as a:
        cols = "id, intitule, motif, en_vigueur, remplace_par, source_cle, citation, modifie_par, modifie_le"
        etat = a.execute(f"SELECT {cols} FROM assistant.regimes_juridiques").fetchall()
        maxr = a.execute("SELECT coalesce(max(id), 0) FROM assistant.regimes_juridiques").fetchone()[0]
        maxd = a.execute("SELECT coalesce(max(id), 0) FROM assistant.decisions_passages").fetchone()[0]
    yield
    with _admin() as a:
        a.execute("DELETE FROM assistant.decisions_passages WHERE id > %s", (maxd,))
        a.execute("UPDATE assistant.decisions_passages SET actif = true WHERE id <= %s", (maxd,))
        a.execute("DELETE FROM assistant.regimes_juridiques WHERE id > %s", (maxr,))
        for i, *v in etat:
            a.execute("UPDATE assistant.regimes_juridiques SET intitule = %s, motif = %s, en_vigueur = %s, remplace_par = %s, "
                      "source_cle = %s, citation = %s, modifie_par = %s, modifie_le = %s WHERE id = %s", (*v, i))
        a.execute("DELETE FROM assistant.journal_admin WHERE objet IN ('regime', 'passage')")


def test_regimes_en_base_avec_phrase_source_verifiee(client):
    r = client.get("/api/admin/regimes").json()
    par_code = {x["code"]: x for x in r["regimes"]}
    ancien = par_code["loi_93_120"]
    assert not ancien["en_vigueur"] and ancien["remplace_par"] == "loi_2016_71" and ancien["citation_verifiee"]
    assert ancien["source_cle"] == "connaissance:55" and par_code["loi_2016_71"]["en_vigueur"]
    assert r["passages"] and all(p["detection"] == "loi_93_120" or p["decision"] for p in r["passages"])
    assert {p["organisation"] for p in r["passages"]} >= {"APIA"}


def test_regime_modifie_seulement_avec_une_source_reelle(client, regimes_restaures):
    base = {"intitule": "Code d'incitation aux investissements (loi n° 93-120)", "motif": "93\\s*-\\s*120",
            "en_vigueur": False, "remplace_par": "loi_2016_71", "source_cle": "connaissance:55"}
    faux = base | {"citation": "une phrase qui ne figure dans aucune source de la base"}
    assert client.put("/api/admin/regimes/loi_93_120", json=faux, headers=H).json()["detail"]["code"] == "citation_absente"
    assert client.put("/api/admin/regimes/loi_93_120", json=base | {"motif": "(ab", "citation": None, "source_cle": None},
                      headers=H).json()["detail"]["code"] == "motif_invalide"
    assert client.put("/api/admin/regimes/loi_93_120", json=base | {"citation": None, "source_cle": None},
                      headers=H).json()["detail"]["code"] == "remplacement_sans_source"
    vrai = base | {"citation": "remplacé depuis 2017 par la loi de l'investissement n° 2016-71"}
    r = client.put("/api/admin/regimes/loi_93_120", json=vrai, headers=H)
    assert r.status_code == 200 and r.json()["motif"] == "93\\s*-\\s*120"
    assert client.put("/api/admin/regimes/inconnu", json=vrai, headers=H).status_code == 404


def test_remplacement_donne_avec_sa_source_ou_signale(regimes_restaures):
    from app.processing.avantages import SourcePassagesOrganismes, avantages, brancher_source
    from app.processing.schemas import AvantagesEntree, CodeAvertissement as C, Incitation

    class Source:
        def rechercher(self, *a, **k):
            return [Incitation(intitule="Prime", extrait="Prime selon la loi n°93-120", organisme="APIA",
                               url="https://example.org/ancien", document=None, page=None, date_source=None,
                               regime_ancien=True, regime="loi_93_120")]
    brancher_source(Source())
    try:
        r = avantages(AvantagesEntree(secteur="agriculture"))
        rem = r.donnees.remplacements
        assert len(rem) == 1 and rem[0].citation_verifiee and "2016-71" in rem[0].nouveau
        assert rem[0].citation in rem[0].citation and rem[0].source.startswith("Où et en combien de temps")
        assert C.remplacement_non_source not in [a.code for a in r.avertissements]
        with _admin() as a:      # la source perd la phrase (ex. fiche modifiée) : le remplacement n'est plus affirmé
            a.execute("UPDATE assistant.regimes_juridiques SET source_cle = 'connaissance:41' WHERE code = 'loi_93_120'")
        r = avantages(AvantagesEntree(secteur="agriculture"))
        assert not r.donnees.remplacements[0].citation_verifiee
        assert C.remplacement_non_source in [a.code for a in r.avertissements]
    finally:
        brancher_source(SourcePassagesOrganismes())


def test_decision_de_l_admin_appliquee_par_avantages(client, regimes_restaures):
    qdrant_client = pytest.importorskip("qdrant_client")
    from app.db import get_engine
    from app.processing.avantages import SourcePassagesOrganismes
    from app.repositories.documents import passages_a_indexer
    from app.semantique import passages as sem

    revue = client.get("/api/admin/regimes").json()
    p = next(x for x in revue["passages"] if x["detection"] == "loi_93_120" and not x["decision"])
    remplace = next(d for d in revue["documents"] if d["id"] != p["document_id"])
    q = qdrant_client.QdrantClient(":memory:")
    with get_engine().connect() as c:
        lignes = [l for l in passages_a_indexer(c) if l["document_id"] == p["document_id"]]
    sem.indexer(q, _Encodeur(), lignes, "test_regimes")
    source = SourcePassagesOrganismes(client=q, enc=_Encodeur(), collection="test_regimes")

    def classement():
        trouves = source.rechercher("prime", [p["organisation"]], limite=len(lignes))
        return next(i for i in trouves if " ".join(i.extrait.split())[:200] == " ".join(p["texte"].split())[:200])

    assert classement().regime_ancien and classement().regime == "loi_93_120" and not classement().decision_admin
    corps = {"document_id": p["document_id"], "empreinte": p["empreinte"], "decision": "regime_actuel", "note": "test"}
    assert client.post("/api/admin/regimes/decisions", json=corps, headers=H).status_code == 200
    i = classement()
    assert not i.regime_ancien and i.decision_admin                    # l'admin a tranché : règle actuelle
    corps |= {"decision": "ancien_regime", "regime": "loi_93_120", "remplace_par_document": remplace["id"]}
    assert client.post("/api/admin/regimes/decisions", json=corps, headers=H).status_code == 200
    i = classement()
    assert i.regime_ancien and i.remplacee_par == remplace["titre"]
    with _admin() as a:      # une seule décision active ; la précédente reste (journal et historique)
        assert a.execute("SELECT count(*), count(*) FILTER (WHERE actif) FROM assistant.decisions_passages "
                         "WHERE document_id = %s AND empreinte = %s", (p["document_id"], p["empreinte"])).fetchone() == (2, 1)
    assert client.post("/api/admin/regimes/decisions/retirer", json={"document_id": p["document_id"],
                       "empreinte": p["empreinte"]}, headers=H).status_code == 200
    assert classement().regime_ancien and not classement().decision_admin
    faux = corps | {"empreinte": "0" * 64}
    assert client.post("/api/admin/regimes/decisions", json=faux, headers=H).json()["detail"]["code"] == "passage_introuvable"


def test_decision_dont_le_texte_a_change_est_a_reprendre(client, regimes_restaures):
    with _admin() as a:      # décision sur un texte qui n'existe plus (nouvelle version de la page)
        did = a.execute("SELECT id FROM assistant.documents WHERE type = 'page_organisme' LIMIT 1").fetchone()[0]
        a.execute("INSERT INTO assistant.decisions_passages (document_id, empreinte, extrait, decision, decide_par) "
                  "VALUES (%s, %s, 'ancien texte', 'regime_actuel', 'test')", (did, "a" * 64))
    r = client.get("/api/admin/regimes").json()
    assert any(x["empreinte"] == "a" * 64 and x["extrait"] == "ancien texte" for x in r["a_reprendre"])


# ---------- formulaires reçus (migration 0014) ----------

@pytest.fixture
def demande_de_test():
    """Une demande envoyée (formulaire des services administratifs) avec un contact consenti ; retirée ensuite."""
    from psycopg.types.json import Jsonb
    ref = "T" + uuid.uuid4().hex[:3].upper() + "-" + uuid.uuid4().hex[:4].upper()
    with _admin() as a:
        f, p, v, langue = a.execute(
            "SELECT f.id, p.id, pv.id, fv.langue FROM assistant.formulaires f "
            "JOIN assistant.parcours_formulaires pf ON pf.formulaire_id = f.id JOIN assistant.parcours p ON p.id = pf.parcours_id "
            "JOIN assistant.parcours_versions pv ON pv.parcours_id = p.id AND pv.statut = 'publie' "
            "JOIN assistant.formulaire_variantes fv ON fv.formulaire_id = f.id "
            "WHERE f.code = 'demande_service_administratif' ORDER BY p.ordre LIMIT 1").fetchone()
        did = a.execute(
            "INSERT INTO assistant.demandes (reference, parcours_id, parcours_version_id, formulaire_id, langue, valeurs) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (ref, p, v, f, langue, Jsonb({"objet_demande": "Mainlevée du lot de test", "document_demande": "3"}))
        ).fetchone()[0]
        a.execute("INSERT INTO assistant.demande_contacts (demande_id, valeurs, consentement_texte) VALUES (%s, %s, %s)",
                  (did, Jsonb({"email": "test@example.invalid"}), "accord de test"))
    yield {"id": did, "reference": ref}
    with _admin() as a:
        a.execute("DELETE FROM assistant.demandes WHERE id = %s", (did,))
        a.execute("DELETE FROM assistant.journal_admin WHERE objet = 'demande' AND objet_id = %s", (str(did),))


def test_formulaires_recus_listes_sans_valeurs(client, demande_de_test):
    r = client.get("/api/admin/demandes").json()
    with _admin() as a:
        assert r["total"] == a.execute("SELECT count(*) FROM assistant.demandes").fetchone()[0]
    ligne = next(x for x in r["demandes"] if x["id"] == demande_de_test["id"])
    assert ligne["contact"] and ligne["formulaire"] == "demande_service_administratif" and ligne["service_nom"]
    assert ligne["consultee_le"] is None and ligne["promoteur_email"] is None      # nouvelle, envoyée sans compte
    assert r["nouvelles"] >= 1
    assert "test@example.invalid" not in str(r) and "Mainlevée du lot" not in str(r)      # liste : ni valeurs ni contact
    assert {f["code"] for f in r["par_formulaire"]} == {"demande_acquisition", "demande_service_administratif"}
    seul = client.get("/api/admin/demandes", params={"formulaire": "demande_acquisition"}).json()
    assert all(x["formulaire"] == "demande_acquisition" for x in seul["demandes"])


def test_formulaire_recu_ouvert_champ_par_champ_et_journalise(client, compte, demande_de_test):
    d = client.get(f"/api/admin/demandes/{demande_de_test['id']}").json()
    champs = {c["code"]: c for s in d["sections"] for c in s["champs"]}
    assert champs["email"]["valeur"] == "test@example.invalid" and champs["email"]["categorie"] == "contact"
    # libellé du choix dans la langue du formulaire envoyé, pas le code « 3 »
    assert champs["document_demande"]["valeur"] == {"fr": "Attestation de mainlevée", "ar": "شهادة في رفع اليد"}[d["langue"]]
    assert d["a_un_contact"] and d["consentement_texte"] == "accord de test"
    assert not any(k.startswith(("cin", "signature", "passeport")) for k in champs)
    with _admin() as a:      # l'ouverture d'un contact est tracée
        assert a.execute("SELECT count(*) FROM assistant.journal_admin WHERE compte = %s AND action = 'consulter' "
                         "AND objet = 'demande' AND objet_id = %s", (compte, str(demande_de_test["id"]))).fetchone()[0] == 1
    assert d["consultee_par"] == compte and d["consultee_le"]                     # n'est plus « nouvelle »
    premiere = d["consultee_le"]
    assert client.get(f"/api/admin/demandes/{demande_de_test['id']}").json()["consultee_le"] == premiere   # inchangée
    ligne = next(x for x in client.get("/api/admin/demandes").json()["demandes"] if x["id"] == demande_de_test["id"])
    assert ligne["consultee_le"] == premiere
    assert client.get("/api/admin/demandes/999999999").status_code == 404


# ---------- démarches SICAD : ajout par lien, relecture de la fiche ----------

# Page inventée pour les tests, même structure que les fiches SICAD (bloc #imprim, tableau des étapes, onglets).
PAGE_SICAD = """<html><head><meta charset="utf-8"><title>SICAD</title></head><body>
<div id="menu"><a href="x">Accueil</a></div>
<div id="imprim"><h3 class="sous_titre_prestation">Autorisation de test d'une activité</h3>
<ul class="liste_pres">
 <li><p><strong>Conditions d'obtention de la prestation :</strong></p><p><ul><li>Être une société de test</li></ul></p></li>
 <li><p><strong>Pièces à fournir :</strong></p><p><ul><li>Demande sur papier libre</li><li>Copie du registre</li></ul></p>
  <p><table><tr><th>Etapes</th><th>Intervenants</th><th>Délais</th></tr>
   <tr><td>Dépôt du dossier</td><td>&nbsp;</td><td>&nbsp;</td></tr>
   <tr><td>Etude du dossier</td><td>Service de test</td><td>Dix jours</td></tr></table></p></li>
 <li><p><strong>Lieu de dépôt du dossier : </strong></p><p><strong>Service : </strong></p><p><ul><li>Bureau d'ordre de test</li></ul></p>
  <p><strong>Adresse : </strong></p><p><ul><li>1, rue de Test 1000 Tunis</li></ul></p></li>
</ul>
<ul class="tabNavigation2"><li><a href="#a">Ministères & Organismes</a></li><li><a href="#b">Secteurs & Domaines</a></li></ul>
<div id="a"><table><tr><td><a rel="mere_1"><strong>Ministère de test</strong></a></td><td><div class="popup">
 <div class="titre_popup">Ministère de test</div>
 <table><tr><td><p>Adresse</p></td><td>2, avenue de Test 1001 Tunis</td></tr><tr><td><p>Téléphone</p></td><td>71.000.000</td></tr></table>
</div></td></tr></table></div>
<div id="b"><p><strong>Secteur de test</strong></p><p><strong>Domaine de test</strong></p></div>
<div id="noimprim"><h3>Ajouter un commentaire</h3><a>Partager</a></div>
</div></body></html>""".encode()


def test_fiche_sicad_lue_dans_la_page_comme_dans_le_dump():
    from app.sources import sicad
    titre, contenu = sicad.contenu_de_la_page(PAGE_SICAD)
    f = sicad.analyser(None, "http://sicad.test/Fr/Prestations_1_2_D3", titre, contenu)
    assert f.titre == "Autorisation de test d'une activité" and f.type_fiche == "prestation"
    assert f.sections["pieces"] == ["Demande sur papier libre", "Copie du registre"]
    assert f.sections["etapes"] == ["Dépôt du dossier", "Etude du dossier — Service de test — Dix jours"]
    assert f.sections["lieu_depot"] == ["Bureau d'ordre de test", "Adresse : 1, rue de Test 1000 Tunis"]
    assert f.organismes == ["Ministère de test"] and f.secteur == "Secteur de test" and f.domaine == "Domaine de test"
    assert "commentaire" not in contenu.lower() and "Accueil" not in contenu      # hors de la fiche : ignoré
    assert sicad.contenu_de_la_page(b"<html><body><p>rien</p></body></html>") is None


@pytest.fixture
def demarches_de_test(monkeypatch):
    """Démarches ajoutées par le test retirées ensuite ; aucune relecture réelle n'est lancée."""
    from app.sources import relecture
    lancees: list = []
    monkeypatch.setattr(relecture, "lancer", lambda **kw: lancees.append(kw) or True)
    with _admin() as a:
        maxi = a.execute("SELECT coalesce(max(id), 0) FROM assistant.documents").fetchone()[0]
        maxs = a.execute("SELECT coalesce(max(id), 0) FROM assistant.sources").fetchone()[0]
        hote = a.execute("SELECT split_part(so.url, '/', 3) FROM assistant.documents d JOIN assistant.sources so "
                         "ON so.id = d.source_id WHERE d.type = 'fiche_sicad' LIMIT 1").fetchone()[0]
    yield {"lancees": lancees, "url": f"http://{hote}/Fr/Prestations_99_9_D{uuid.uuid4().int % 10**8}"}
    with _admin() as a:
        ids = [r[0] for r in a.execute("SELECT id FROM assistant.documents WHERE id > %s", (maxi,))]
        versions = "SELECT id FROM assistant.document_versions WHERE document_id = ANY(%s)"
        a.execute(f"DELETE FROM assistant.demarches_externes WHERE version_id IN ({versions})", (ids,))
        a.execute(f"DELETE FROM assistant.document_chunks WHERE version_id IN ({versions})", (ids,))
        a.execute("DELETE FROM assistant.document_versions WHERE document_id = ANY(%s)", (ids,))
        a.execute("DELETE FROM assistant.document_categories WHERE document_id = ANY(%s)", (ids,))
        a.execute("DELETE FROM assistant.documents WHERE id = ANY(%s)", (ids,))
        a.execute("DELETE FROM assistant.sources WHERE id > %s", (maxs,))
        a.execute("DELETE FROM assistant.journal_admin WHERE objet IN ('demarche', 'document') AND objet_id = ANY(%s)",
                  ([str(i) for i in ids],))


def test_demarche_ajoutee_par_son_lien_puis_lue(client, demarches_de_test, monkeypatch):
    from scripts import lire_sources as ls
    from scripts import relire_sources as rs
    url = demarches_de_test["url"]
    r = client.post("/api/admin/sicad", json={"url": url, "titre": "Démarche saisie"}, headers=H)
    assert r.status_code == 201, r.text
    did = r.json()["document_id"]
    assert demarches_de_test["lancees"] == [{"demarches": [url], "par": client.get("/api/admin/moi").json()["identifiant"]}]
    fiche = next(f for f in client.get("/api/admin/sicad", params={"q": "Démarche saisie"}).json()["fiches"] if f["document_id"] == did)
    assert not fiche["lue"] and fiche["titre"] == "Démarche saisie"
    with _admin() as a:      # mêmes catégories que les autres fiches SICAD (rien d'écrit dans le code)
        cats = {x for (x,) in a.execute("SELECT k.code FROM assistant.document_categories dc JOIN assistant.categories k "
                                        "ON k.id = dc.categorie_id WHERE dc.document_id = %s", (did,))}
        attendu = a.execute("SELECT k.code FROM assistant.document_categories dc JOIN assistant.categories k ON k.id = dc.categorie_id "
                            "JOIN assistant.documents d ON d.id = dc.document_id WHERE d.type = 'fiche_sicad' AND d.id <> %s "
                            "GROUP BY 1 ORDER BY count(*) DESC LIMIT 1", (did,)).fetchone()[0]
    assert cats == {attendu}

    monkeypatch.setattr(ls, "_robots", lambda hote, cache: None)
    monkeypatch.setattr(ls, "lire", lambda u: (200, "text/html", PAGE_SICAD))
    monkeypatch.setattr(ls, "PAUSE_S", 0.0)
    bilan = rs._lire_demarches([url])
    assert bilan == {"liens": 1, "lus": 1, "echecs": [], "modifiees": [url]}
    fiche = next(f for f in client.get("/api/admin/sicad", params={"q": "Autorisation de test"}).json()["fiches"] if f["document_id"] == did)
    assert fiche["lue"] and fiche["statut_lecture"] == "ok" and fiche["titre"] == "Autorisation de test d'une activité"
    assert fiche["organismes"] == ["Ministère de test"] and fiche["secteur"] == "Secteur de test"
    assert rs._lire_demarches([url])["modifiees"] == []                    # page inchangée : pas de nouvelle version
    with _admin() as a:
        assert a.execute("SELECT count(*) FROM assistant.document_versions WHERE document_id = %s", (did,)).fetchone()[0] == 1

    assert client.post("/api/admin/sicad", json={"url": url, "titre": "Encore"}, headers=H).json()["detail"]["code"] == "demarche_existante"
    autre = client.post("/api/admin/sicad", json={"url": "https://exemple.test/fiche", "titre": "Hors SICAD"}, headers=H)
    assert autre.status_code == 422 and autre.json()["detail"]["code"] == "adresse_hors_sicad"


def test_relecture_d_une_demarche_refusee_par_robots_garde_la_version(client, demarches_de_test, monkeypatch):
    import urllib.robotparser

    from scripts import lire_sources as ls
    from scripts import relire_sources as rs
    url = demarches_de_test["url"]
    assert client.post("/api/admin/sicad", json={"url": url, "titre": "Démarche bloquée"}, headers=H).status_code == 201
    interdit = urllib.robotparser.RobotFileParser()
    interdit.parse(["User-agent: *", "Disallow: /"])
    monkeypatch.setattr(ls, "_robots", lambda hote, cache: interdit)
    monkeypatch.setattr(ls, "lire", lambda u: pytest.fail("page lue malgré robots.txt"))
    assert rs._lire_demarches([url]) == {"liens": 1, "lus": 0, "echecs": [url], "modifiees": []}
    fiche = client.get("/api/admin/sicad", params={"q": "Démarche bloquée"}).json()["fiches"][0]
    assert not fiche["lue"] and fiche["statut_lecture"] == "interdit_robots"


def test_relecture_des_demarches_controlee(client, demarches_de_test):
    inconnue = client.post("/api/admin/relecture", json={"demarches": ["http://inconnu.test/x"]}, headers=H)
    assert inconnue.status_code == 422 and inconnue.json()["detail"]["code"] == "demarche_inconnue_ou_inactive"
    melange = client.post("/api/admin/relecture", json={"demarches": [demarches_de_test["url"]], "tout": True}, headers=H)
    assert melange.status_code == 422
    with _admin() as a:
        url = a.execute("SELECT so.url FROM assistant.documents d JOIN assistant.sources so ON so.id = d.source_id "
                        "WHERE d.type = 'fiche_sicad' AND d.actif LIMIT 1").fetchone()[0]
    r = client.post("/api/admin/relecture", json={"demarches": [url]}, headers=H)
    assert r.status_code == 202 and r.json()["demarches"] == [url]
    assert demarches_de_test["lancees"][-1]["demarches"] == [url]
    with _admin() as a:
        a.execute("DELETE FROM assistant.journal_admin WHERE action = 'lancer_relecture' AND objet = 'demarches' "
                  "AND apres->'demarches' ? %s", (url,))


# ---------- relevés de la carte publique (migration 0023) ----------

def test_releve_carte_ecarts_appliquer_retirer(client, compte, monkeypatch):
    from app.sources import carte_afi
    from tests.conftest import LOT_RAS_EL_MORJ_37
    lances = []
    monkeypatch.setattr(carte_afi, "lancer", lambda url, par: lances.append((url, par)))
    par = f"test-releve-{uuid.uuid4().hex[:6]}"
    with _admin() as a:
        rid = a.execute("INSERT INTO assistant.releves_carte (source_url, demande_par, statut, fin_le) "
                        "VALUES ('https://carte.test/', %s, 'termine', now()) RETURNING id", (par,)).fetchone()[0]
        a.execute("INSERT INTO assistant.carte_lots (releve_id, lot_id, zone_id, numero, etape, source) "
                  "VALUES (%s, %s, 932119, '37', 3, 'geometrie')", (rid, LOT_RAS_EL_MORJ_37))
        a.commit()
    try:
        r = client.get("/api/admin/carte/releves").json()
        assert any(x["id"] == rid for x in r["releves"]) and r["applique"] is None
        e = client.get(f"/api/admin/carte/releves/{rid}/ecarts", params={"type": "statut"}).json()
        assert e["total"] == 1 and e["ecarts"][0]["lot_id"] == LOT_RAS_EL_MORJ_37
        assert e["ecarts"][0]["dump"]["statut"] == "disponible" and e["ecarts"][0]["carte"]["statut"] == "non_disponible"
        assert "promoteur" not in json.dumps(e).lower()

        assert client.post(f"/api/admin/carte/releves/{rid}/appliquer").status_code == 403     # en-tête anti-CSRF
        assert client.post(f"/api/admin/carte/releves/{rid}/appliquer", headers=H).json()["applique"] == rid
        assert client.get("/api/admin/carte/releves").json()["applique"] == rid
        from app.processing.lots import details_lot
        from app.processing.schemas import DetailsLotEntree, StatutLot
        assert details_lot(DetailsLotEntree(lot_id=LOT_RAS_EL_MORJ_37)).donnees.lot.statut is StatutLot.non_disponible
        assert client.post(f"/api/admin/carte/releves/{rid}/appliquer", headers=H).json()["detail"]["code"] == "deja_applique"
        assert client.post("/api/admin/carte/retirer", headers=H).json() == {"applique": None, "avant": rid}
        assert details_lot(DetailsLotEntree(lot_id=LOT_RAS_EL_MORJ_37)).donnees.lot.statut is StatutLot.disponible
        assert client.post("/api/admin/carte/retirer", headers=H).status_code == 409

        assert client.post("/api/admin/carte/releves", json={"url": "javascript:alert(1)"}, headers=H).status_code == 422
        assert client.post("/api/admin/carte/releves", json={}, headers=H).status_code == 202
        assert lances == [(get_settings().carte_afi_url, compte)]
        with _admin() as a:
            a.execute("INSERT INTO assistant.releves_carte (source_url, demande_par) VALUES ('https://carte.test/', %s)", (par,))
            a.commit()
            actions = [x[0] for x in a.execute("SELECT action FROM assistant.journal_admin WHERE compte = %s "
                                               "AND action LIKE '%%releve_carte' ORDER BY id", (compte,))]
        assert client.post("/api/admin/carte/releves", json={}, headers=H).status_code == 409       # un à la fois
        assert actions == ["appliquer_releve_carte", "retirer_releve_carte", "lancer_releve_carte"]
    finally:
        with _admin() as a:
            a.execute("DELETE FROM assistant.releves_carte WHERE demande_par = %s", (par,))
            a.commit()
        from app.repositories import afi
        afi.vider_caches()
