"""Phase 6 : relecture des pages des organismes (lecture, extraction, import, indexation), sans réseau.

La lecture réseau est remplacée ; le dossier de stockage est un dossier temporaire ; les lignes de journal
ajoutées sont retirées.
"""
import json

import psycopg
import pytest

from app.config import get_settings

pytestmark = pytest.mark.usefixtures("base_disponible")


@pytest.fixture
def stockage(monkeypatch, tmp_path):
    import app.sources.relecture as relecture
    import app.sources.stockage as st
    monkeypatch.setattr(st, "dossier_stockage", lambda: tmp_path)
    monkeypatch.setattr(relecture, "dossier_stockage", lambda: tmp_path)
    yield tmp_path
    with psycopg.connect(get_settings().conninfo(admin=True)) as a:
        a.execute("DELETE FROM assistant.journal_admin WHERE compte = 'test-relecture' OR action = 'lancer_relecture'")


def _faux(appels, echec_import=False):
    return {"lecture": lambda tout, urls: appels.append(("lecture", tout, urls)) or {"liens": 1, "lus": 1, "echecs": []},
            "extraction": lambda urls: appels.append(("extraction", urls)) or {"sources": 1, "avec_texte": 1},
            "import": lambda: appels.append(("import",)) or {"ok": not echec_import, "erreurs": ["refus de test"]
                                                             if echec_import else [], "modifiees": ["https://x.org/a"]},
            "indexation": lambda modifiees: appels.append(("indexation", modifiees)) or {"documents": 1, "passages": 3}}


def test_relecture_complete_enchaine_les_etapes_et_libere_le_verrou(stockage):
    from scripts.relire_sources import relire
    appels = []
    etat = relire(tout=True, par="test-relecture", etapes=_faux(appels))
    assert [a[0] for a in appels] == ["lecture", "extraction", "import", "indexation"]
    assert appels[3] == ("indexation", ["https://x.org/a"])
    assert etat["ok"] and etat["derniere_complete"] == etat["fin"] and etat["etapes"]["indexation"]["passages"] == 3
    assert json.loads((stockage / "relecture.json").read_text(encoding="utf-8"))["ok"] is True
    assert not (stockage / "relecture.verrou").exists()
    with psycopg.connect(get_settings().conninfo(admin=True)) as a:
        assert a.execute("SELECT count(*) FROM assistant.journal_admin WHERE compte = 'test-relecture' "
                         "AND action = 'relire'").fetchone()[0] == 1


def test_une_seule_relecture_a_la_fois_et_echec_note(stockage):
    from scripts.relire_sources import relire
    (stockage / "relecture.verrou").write_text("")
    assert relire(par="test-relecture", etapes=_faux([]))["refus"] == "relecture_en_cours"
    (stockage / "relecture.verrou").unlink()
    etat = relire(urls=["https://x.org/a"], par="test-relecture", etapes=_faux([], echec_import=True))
    assert etat["ok"] is False and "refus de test" in etat["erreur"] and "derniere_complete" not in etat
    assert not (stockage / "relecture.verrou").exists()


def test_lecture_d_un_seul_lien_sans_reseau(monkeypatch, tmp_path):
    from scripts import lire_sources
    with psycopg.connect(get_settings().conninfo()) as c:
        from app.sources.liens import liens_actifs
        url = next(l["url"] for l in liens_actifs(c) if not l["lien_seul"])
    (tmp_path / "manifeste.json").write_text("{}", encoding="utf-8")
    lus = []
    monkeypatch.setattr(lire_sources, "DOSSIER", tmp_path)
    monkeypatch.setattr(lire_sources, "PAUSE_S", 0.0)
    monkeypatch.setattr(lire_sources, "_robots", lambda hote, cache: None)
    monkeypatch.setattr(lire_sources, "lire", lambda u: lus.append(u) or (200, "text/html", b"<html><title>Page</title></html>"))
    bilan = lire_sources.executer(urls={url})
    manifeste = json.loads((tmp_path / "manifeste.json").read_text(encoding="utf-8"))
    assert lus == [url] and bilan == {"liens": 1, "lus": 1, "echecs": []} and manifeste[url]["statut"] == "ok"


def test_api_lance_la_relecture_en_arriere_plan(monkeypatch, stockage):
    from fastapi.testclient import TestClient

    import app.sources.relecture as relecture
    from app.main import app
    from scripts.creer_admin import creer
    lances = []
    monkeypatch.setattr(relecture, "lancer", lambda **k: lances.append(k) or True)
    creer(get_settings().conninfo(admin=True), "test-relecture", "Test", "mot-de-passe-de-test-relecture")
    try:
        c = TestClient(app, base_url="https://testserver")
        h = {"X-Dalila-Admin": "1"}
        assert c.post("/api/admin/connexion", json={"identifiant": "test-relecture",
                                                     "mot_de_passe": "mot-de-passe-de-test-relecture"}, headers=h).status_code == 200
        url = next(l["url"] for l in c.get("/api/admin/liens").json()["liens"] if l["actif"] and not l["lien_seul"])
        assert c.post("/api/admin/relecture", json={"urls": ["https://inconnu.example/x"]}, headers=h).status_code == 422
        r = c.post("/api/admin/relecture", json={"urls": [url]}, headers=h)
        assert r.status_code == 202 and lances == [{"tout": False, "urls": [url], "par": "test-relecture", "demarches": None}]
        assert r.json()["par"] == "test-relecture" and r.json()["urls"] == [url] and r.json()["fin"] is None
        assert c.post("/api/admin/relecture", json={"tout": True}, headers=h).status_code == 202
        assert lances[-1]["tout"] is True
        monkeypatch.setattr(relecture, "lancer", lambda **k: False)
        assert c.post("/api/admin/relecture", json={"tout": True}, headers=h).json()["detail"]["code"] == "relecture_en_cours"
        e = c.get("/api/admin/relecture").json()
        assert e["en_cours"] is False and e["automatique"] is False and e["prochaine"] is None
    finally:
        with psycopg.connect(get_settings().conninfo(admin=True)) as a:
            a.execute("DELETE FROM assistant.admin_comptes WHERE identifiant = 'test-relecture'")


def test_robots_txt_selon_la_norme_rfc_9309(monkeypatch):
    """4xx (dont 403, cas de SICAD) : lecture permise ; 5xx ou réseau : tout interdit ; 2xx : règles du site."""
    import io
    import urllib.error

    from scripts import lire_sources as ls
    reponses = {}

    def ouvrir(req, timeout):
        r = reponses[req.full_url]
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(r)
    monkeypatch.setattr(ls.urllib.request, "urlopen", ouvrir)
    for code, permis, etat in ((403, True, "indisponible"), (401, True, "indisponible"), (404, True, "indisponible"),
                               (500, False, "injoignable"), (503, False, "injoignable")):
        reponses["http://site.test/robots.txt"] = urllib.error.HTTPError("http://site.test/robots.txt", code, "x", {}, None)
        rp = ls._robots("http://site.test", {})
        assert (rp.can_fetch(ls.AGENT, "http://site.test/page"), rp.etat) == (permis, etat), code
    reponses["http://site.test/robots.txt"] = urllib.error.URLError("réseau")
    assert not ls._robots("http://site.test", {}).can_fetch(ls.AGENT, "http://site.test/page")
    reponses["http://site.test/robots.txt"] = b"User-agent: *\nDisallow: /prive/\n"
    rp = ls._robots("http://site.test", {})
    assert rp.etat == "lu" and rp.can_fetch(ls.AGENT, "http://site.test/page")
    assert not rp.can_fetch(ls.AGENT, "http://site.test/prive/x")
