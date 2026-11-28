"""Relecture des pages des organismes (phase 6) : lecture, extraction, import en base, indexation des pages modifiées.

Usage :
    .venv\\Scripts\\python.exe -m scripts.relire_sources                  # liens jamais lus ou en échec
    .venv\\Scripts\\python.exe -m scripts.relire_sources --tout           # toutes les pages (relecture hebdomadaire)
    .venv\\Scripts\\python.exe -m scripts.relire_sources --url <URL> ...  # ces pages seulement (bouton de la page admin)
    .venv\\Scripts\\python.exe -m scripts.relire_sources --demarche <URL> # fiche SICAD d'une démarche (page Démarches)

Règles : seules les URL actives de assistant.liens_organismes sont lues (robots.txt, une page par seconde) ; une
lecture en échec garde la dernière version (BNF14) ; un seul passage à la fois (verrou) ; l'état est écrit dans
<stockage>/relecture.json (affiché par la page admin) et chaque passage va au journal. Le contenu lu est une DONNÉE.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from app.config import get_settings  # noqa: E402
from app.sources.relecture import VERROU_PERIME_S, chemin_etat, chemin_verrou, lire_etat  # noqa: E402

def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ecrire_etat(etat: dict) -> None:
    chemin_etat().parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin_etat().with_suffix(".partiel")
    provisoire.write_text(json.dumps(etat, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    provisoire.replace(chemin_etat())


def _prendre_verrou() -> bool:
    v = chemin_verrou()
    v.parent.mkdir(parents=True, exist_ok=True)
    if v.exists() and time.time() - v.stat().st_mtime >= VERROU_PERIME_S:
        v.unlink(missing_ok=True)
    try:
        os.close(os.open(v, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


# ---------- étapes (remplaçables dans les tests : aucune lecture réseau) ----------

def _lire(tout: bool, urls: set[str] | None) -> dict:
    from scripts import lire_sources
    return lire_sources.executer(tout=tout, urls=urls)


def _extraire(urls: set[str] | None) -> dict:
    from scripts import extraire_sources
    return extraire_sources.executer(urls=urls)


def _importer() -> dict:
    from app.sources.organismes import importer
    r = importer(get_settings().conninfo(admin=True), RACINE / "sources-organismes", appliquer=True)
    return {"ok": r.ok, "erreurs": r.erreurs[:20], "avertissements": len(r.avertissements), **r.compteurs(),
            "modifiees": r.versions_creees + r.redecoupees}


def _indexer(modifiees: list[str]) -> dict:
    """Met dans l'index de recherche les pages dont la version a changé (documents lus par un outil de Dalila)."""
    if not modifiees:
        return {"documents": 0, "passages": 0}
    import psycopg

    from app.db import get_engine
    from app.repositories.documents import passages_d_une_version
    from app.semantique import passages as sem
    with psycopg.connect(get_settings().conninfo(admin=True)) as c:
        cibles = c.execute("""
            SELECT d.id, (SELECT v.id FROM assistant.document_versions v WHERE v.document_id = d.id
                          ORDER BY v.retrieved_at DESC NULLS LAST, v.id DESC LIMIT 1)
            FROM assistant.documents d JOIN assistant.sources so ON so.id = d.source_id
            WHERE so.url = ANY(%s) AND d.actif AND EXISTS (
                SELECT 1 FROM assistant.document_categories dc JOIN assistant.categories k ON k.id = dc.categorie_id
                WHERE dc.document_id = d.id AND k.actif AND cardinality(k.outils) > 0)
            LIMIT 500""", (modifiees,)).fetchall()
    if not cibles:
        return {"documents": 0, "passages": 0}
    client, enc, n = sem.client_qdrant(), sem.encodeur(), 0
    with get_engine().connect() as c:
        for document_id, version_id in cibles:
            n += sem.indexer_document(client, enc, passages_d_une_version(c, version_id),
                                      get_settings().qdrant_collection_passages, document_id, version_id)
    return {"documents": len(cibles), "passages": n}


def _lire_demarches(urls: list[str]) -> dict:
    """Lit les pages SICAD de ces démarches (robots.txt, une page par seconde) ; nouvelle version si la fiche a changé.

    Une lecture en échec garde la dernière version ; l'état de chaque page est noté dans assistant.sources."""
    from datetime import date

    import psycopg

    from app.sources import organismes as org
    from app.sources import sicad
    from scripts import lire_sources as ls
    from urllib.parse import urlsplit
    robots: dict = {}
    derniere, lus, echecs, modifiees = 0.0, 0, [], []
    # autocommit : chaque page est sa propre transaction (une page en échec n'annule pas les autres)
    with psycopg.connect(get_settings().conninfo(admin=True), autocommit=True) as conn:
        def noter(url: str, statut: str, erreur: str | None) -> None:
            conn.execute("UPDATE assistant.sources SET last_status = %s, last_error = %s, last_checked_at = now() "
                         "WHERE url = %s", (statut, erreur, url))
        for url in urls[:100]:
            p = urlsplit(url)
            rp = ls._robots(f"{p.scheme}://{p.netloc}", robots)
            if rp is not None and not rp.can_fetch(ls.AGENT, url):
                noter(url, "interdit_robots", "robots.txt du site : lecture refusée"
                      + (" (robots.txt injoignable : tout est interdit, RFC 9309)" if getattr(rp, "etat", "") == "injoignable" else ""))
                echecs.append(url)
                continue
            time.sleep(max(0.0, ls.PAUSE_S - (time.monotonic() - derniere)))
            derniere = time.monotonic()
            try:
                _code, type_, corps = ls.lire(url)
                if ls.page_erreur(type_, corps) or type_ != "text/html":
                    raise ValueError(f"pas une fiche SICAD ({type_})")
                fiche = sicad.contenu_de_la_page(corps)
                if fiche is None:
                    raise ValueError("fiche absente de la page")
            except Exception as exc:          # noqa: BLE001 - noté par page ; la dernière version reste
                noter(url, "echec", f"{type(exc).__name__}: {exc}"[:300])
                echecs.append(url)
                continue
            titre, contenu = fiche
            f = sicad.analyser(None, url, titre, contenu, date.today())
            ligne = conn.execute(
                "SELECT so.id, (SELECT de.id_source FROM assistant.demarches_externes de JOIN assistant.document_versions v "
                "ON v.id = de.version_id JOIN assistant.documents d ON d.id = v.document_id WHERE d.cle = %s "
                "ORDER BY v.id DESC LIMIT 1) FROM assistant.sources so WHERE so.url = %s LIMIT 1",
                (org.cle_document(url), url)).fetchone()
            if ligne is None:
                echecs.append(url)
                continue
            with conn.transaction():
                r = org.Rapport(appliquer=True)
                vid = org._version(
                    conn, r, source_id=ligne[0], url=url, titre=f.titre, texte=f.markdown(), chemin=None,
                    provenance=(f"Page SICAD lue le {date.today()} ({ls.AGENT}), SHA-256 de la réponse "
                                f"{hashlib.sha256(corps).hexdigest()} ; remise en forme par sections (phrases inchangées, "
                                "cellules du tableau des étapes séparées par « — ») ; non relu."),
                    recupere_le=date.today(), etiquette=url, type_document=sicad.TYPE_DOCUMENT)
                conn.execute(
                    "INSERT INTO assistant.demarches_externes (version_id, origine, id_source, type_fiche, titre, organismes, "
                    "secteur, domaines, documents_joints) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (version_id) DO UPDATE SET type_fiche = EXCLUDED.type_fiche, titre = EXCLUDED.titre, "
                    "organismes = EXCLUDED.organismes, secteur = EXCLUDED.secteur, domaines = EXCLUDED.domaines, "
                    "documents_joints = EXCLUDED.documents_joints",
                    (vid, sicad.ORIGINE, ligne[1], f.type_fiche, f.titre, f.organismes, f.secteur, f.domaines, f.documents))
                conn.execute("UPDATE assistant.documents SET title = %s WHERE cle = %s AND title IS DISTINCT FROM %s",
                             (f.titre, org.cle_document(url), f.titre))
                conn.execute("UPDATE assistant.sources SET last_status = 'ok', last_error = NULL, last_checked_at = now(), "
                             "title = %s WHERE id = %s", (f.titre, ligne[0]))
            lus += 1
            if r.versions_creees or r.redecoupees:
                modifiees.append(url)
    return {"liens": len(urls), "lus": lus, "echecs": echecs, "modifiees": modifiees}


def _journaliser(par: str, apres: dict) -> None:
    import psycopg
    from psycopg.types.json import Jsonb
    with psycopg.connect(get_settings().conninfo(admin=True)) as c:
        c.execute("INSERT INTO assistant.journal_admin (compte, action, objet, apres) VALUES (%s, 'relire', %s, %s)",
                  (par, "demarches" if apres.get("demarches") else "liens", Jsonb(json.loads(json.dumps(apres, default=str)))))


ETAPES = {"lecture": _lire, "extraction": _extraire, "import": _importer, "indexation": _indexer,
          "demarches": _lire_demarches}


def relire(tout: bool = False, urls: list[str] | None = None, par: str = "relecture", etapes: dict | None = None,
           demarches: list[str] | None = None) -> dict:
    """Un passage complet ; renvoie l'état final (aussi écrit dans relecture.json). Refusé si un autre tourne.
    `demarches` : pages SICAD de ces démarches seulement (lecture, nouvelle version si changée, indexation)."""
    e = ETAPES | (etapes or {})
    if not _prendre_verrou():
        return {"refus": "relecture_en_cours"}
    choix = set(urls) if urls else None
    etat = {"en_cours": True, "debut": _maintenant(), "fin": None, "par": par,
            "tout": bool(tout and not choix and not demarches), "urls": sorted(choix) if choix else None,
            "demarches": sorted(set(demarches)) if demarches else None, "etapes": {}, "ok": None, "erreur": None}
    _ecrire_etat(lire_etat() | etat)
    try:
        if demarches:
            lu = e["demarches"](sorted(set(demarches)))
            etat["etapes"]["lecture"] = {k: v for k, v in lu.items() if k != "modifiees"}
            etat["etapes"]["import"] = {"versions_creees": len(lu.get("modifiees", [])), "redecoupees": 0}
            modifiees = lu.get("modifiees", [])
        else:
            etat["etapes"]["lecture"] = e["lecture"](tout, choix)
            _ecrire_etat(etat)
            etat["etapes"]["extraction"] = e["extraction"](choix)
            _ecrire_etat(etat)
            imp = e["import"]()
            etat["etapes"]["import"] = {k: v for k, v in imp.items() if k != "modifiees"} | {"modifiees": len(imp.get("modifiees", []))}
            if not imp.get("ok", True):
                raise RuntimeError("import refusé : " + "; ".join(imp.get("erreurs", []))[:300])
            modifiees = imp.get("modifiees", [])
        _ecrire_etat(etat)
        try:
            etat["etapes"]["indexation"] = e["indexation"](modifiees)
        except ImportError:
            etat["etapes"]["indexation"] = {"erreur": "vecteurs_non_installes"}
        etat["ok"] = True
    except Exception as exc:                 # noqa: BLE001 - l'échec est écrit et journalisé, jamais silencieux
        etat["ok"], etat["erreur"] = False, f"{type(exc).__name__}: {exc}"[:500]
        traceback.print_exc()
    finally:
        etat["en_cours"], etat["fin"] = False, _maintenant()
        if etat["ok"] and etat["tout"]:
            etat["derniere_complete"] = etat["fin"]
        _ecrire_etat(lire_etat() | etat)
        chemin_verrou().unlink(missing_ok=True)
    try:
        _journaliser(par, {k: etat[k] for k in ("tout", "urls", "demarches", "ok", "erreur", "etapes")})
    except Exception:                        # noqa: BLE001 - base injoignable : l'état reste dans relecture.json
        traceback.print_exc()
    return etat


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tout", action="store_true")
    p.add_argument("--url", action="append", default=[])
    p.add_argument("--demarche", action="append", default=[], help="URL de la fiche SICAD d'une démarche")
    p.add_argument("--par", default="scripts.relire_sources")
    a = p.parse_args()
    etat = relire(tout=a.tout, urls=a.url or None, par=a.par, demarches=a.demarche or None)
    if etat.get("refus"):
        print("Une relecture est déjà en cours.")
        return 2
    print(json.dumps({k: etat[k] for k in ("ok", "erreur", "etapes")}, ensure_ascii=False, indent=2, default=str))
    return 0 if etat["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
