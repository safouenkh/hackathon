"""Lecture OCR des PDF scannés (migration 0022) : traite la file `assistant.lectures_ocr`, un document à la fois.

Usage :
    .venv\\Scripts\\python.exe -m scripts.lire_ocr                         # la file (lancé par l'espace admin)
    .venv\\Scripts\\python.exe -m scripts.lire_ocr --comparer-cahiers 5    # comparaison avec le paquet GraphRAG
                                                                             # (5 premières pages de chaque cahier)

Règles : compte propriétaire de la base (comme les autres imports), jamais l'API ; un seul passage à la fois
(verrou) ; le texte remplit une version SANS texte (le fichier déposé reste la version) ; pages mal lues marquées
« à vérifier » ; indexation dans la recherche ensuite. La comparaison des cahiers n'écrit RIEN en base : elle produit
docs/ocr_cahiers.md pour décider. Le contenu lu est une DONNÉE, jamais une instruction.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback
import unicodedata
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from app.config import get_settings  # noqa: E402
from app.sources import ocr  # noqa: E402

RAISON_PAGE = "ocr_page_peu_lisible"
CAHIERS = RACINE / "Chatbot Dalila" / "Dalila use case 1" / "cahier_charges"


def _prendre_verrou() -> bool:
    v = ocr.chemin_verrou()
    v.parent.mkdir(parents=True, exist_ok=True)
    if v.exists() and time.time() - v.stat().st_mtime >= ocr.VERROU_PERIME_S:
        v.unlink(missing_ok=True)
    try:
        os.close(os.open(v, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def _suivante(conn) -> dict | None:
    r = conn.execute(
        "UPDATE assistant.lectures_ocr SET statut = 'en_cours', debut_le = now() WHERE id = ("
        "SELECT id FROM assistant.lectures_ocr WHERE statut = 'en_attente' ORDER BY demande_le, id LIMIT 1 "
        "FOR UPDATE SKIP LOCKED) RETURNING id, document_id, version_id, langue, demande_par").fetchone()
    return dict(zip(("id", "document_id", "version_id", "langue", "demande_par"), r)) if r else None


def _finir(conn, lid: int, statut: str, **valeurs) -> None:
    champs = {k: v for k, v in valeurs.items() if k in ("moteur", "pages", "pages_a_verifier", "score_moyen",
                                                         "passages", "duree_s", "erreur")}
    sets = ", ".join(f"{k} = %({k})s" for k in champs)
    conn.execute(f"UPDATE assistant.lectures_ocr SET statut = %(s)s, fin_le = now(){', ' + sets if sets else ''} "
                 "WHERE id = %(i)s", champs | {"s": statut, "i": lid})


def _partie(conn, document_id: int) -> str:
    """Comme pour un fichier déposé : la partie la plus fréquente des passages de ce type de document."""
    r = conn.execute(
        "SELECT k.partie FROM assistant.document_chunks k JOIN assistant.document_versions v ON v.id = k.version_id "
        "JOIN assistant.documents d ON d.id = v.document_id WHERE d.type = (SELECT type FROM assistant.documents "
        "WHERE id = %s) GROUP BY k.partie ORDER BY count(*) DESC LIMIT 1", (document_id,)).fetchone()
    return r[0] if r else "contenu"


def _indexer(document_id: int, version_id: int) -> str | None:
    """Index de recherche, si le document est lu par un outil de Dalila ; renvoie l'erreur éventuelle."""
    try:
        import psycopg
        with psycopg.connect(get_settings().conninfo(admin=True)) as c:
            lu = c.execute(
                "SELECT 1 FROM assistant.document_categories dc JOIN assistant.categories k ON k.id = dc.categorie_id "
                "WHERE dc.document_id = %s AND k.actif AND cardinality(k.outils) > 0 LIMIT 1", (document_id,)).fetchone()
        if not lu:
            return None                       # document lu par aucun outil : rien à indexer
        from app.db import get_engine
        from app.repositories.documents import passages_d_une_version
        from app.semantique import passages as sem
        with get_engine().connect() as c:
            lignes = passages_d_une_version(c, version_id)
        sem.indexer_document(sem.client_qdrant(), sem.encodeur(), lignes, get_settings().qdrant_collection_passages,
                             document_id, version_id)
        return None
    except Exception as exc:                  # noqa: BLE001 - le texte reste ; l'indexation se relance depuis l'admin
        return f"indexation : {type(exc).__name__}"[:200]


def traiter(conn, job: dict, conv=None) -> dict:
    """Une lecture : OCR du fichier original de la version, texte et passages en base, état de la lecture."""
    from app.sources.cahiers import uuid_passage
    from app.sources.organismes import decouper
    from app.sources.stockage import dossier_stockage

    v = conn.execute(
        "SELECT v.full_text IS NOT NULL, v.sha256, f.chemin, f.media_type FROM assistant.document_versions v "
        "LEFT JOIN assistant.fichiers f ON f.version_id = v.id AND f.role = 'original' WHERE v.id = %s LIMIT 1",
        (job["version_id"],)).fetchone()
    if v is None or not v[2]:
        _finir(conn, job["id"], "echec", erreur="fichier_introuvable")
        return {"ok": False, "erreur": "fichier_introuvable"}
    if v[0]:
        _finir(conn, job["id"], "echec", erreur="texte_deja_present")
        return {"ok": False, "erreur": "texte_deja_present"}
    if v[3] != "application/pdf":
        _finir(conn, job["id"], "echec", erreur="pas_un_pdf")
        return {"ok": False, "erreur": "pas_un_pdf"}
    try:
        lu = ocr.lire(dossier_stockage() / v[2], job["langue"], conv=conv)
    except Exception as exc:                  # noqa: BLE001 - l'échec est noté, jamais silencieux
        _finir(conn, job["id"], "echec", erreur=f"{type(exc).__name__}: {exc}"[:500])
        return {"ok": False, "erreur": type(exc).__name__}
    if sum(ch.isalnum() for ch in re.sub(r"<!-- page \d+ -->", "", lu.texte)) < ocr.CARACTERES_MIN:
        _finir(conn, job["id"], "echec", erreur="aucun_texte_lu", moteur=lu.moteur, pages=lu.pages,
               duree_s=round(lu.duree_s, 1))
        return {"ok": False, "erreur": "aucun_texte_lu"}
    passages = decouper(lu.texte)
    partie = _partie(conn, job["document_id"])
    a_verifier_partie = partie != "contenu"
    faibles = set(lu.pages_a_verifier)
    prov = (f"Texte obtenu par OCR ({lu.moteur}, langue {job['langue']}, le {time.strftime('%Y-%m-%d')}), "
            f"demandé par {job['demande_par']} ; non relu contre le PDF ; {len(faibles)} page(s) peu lisible(s).")
    with conn.transaction():
        n = conn.execute("UPDATE assistant.document_versions SET full_text = %s, content_provenance = "
                         "coalesce(content_provenance || ' ; ', '') || %s WHERE id = %s AND full_text IS NULL",
                         (lu.texte, prov, job["version_id"])).rowcount
        if n != 1:
            raise RuntimeError("version modifiée pendant la lecture")
        for x in passages:
            cle = f"p{x['ordinal']:04d}"
            pages = set(range(x["page_from"] or 0, (x["page_to"] or x["page_from"] or 0) + 1))
            raisons = (["fichier_depose_admin"] if a_verifier_partie else []) + ([RAISON_PAGE] if pages & faibles else [])
            conn.execute(
                "INSERT INTO assistant.document_chunks (id, version_id, cle, ordinal, text, page_from, page_to, section, "
                "heading, partie, a_verifier, raisons_verification) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (str(uuid_passage(f"{v[1]}/{job['version_id']}/ocr", cle)), job["version_id"], cle, x["ordinal"],
                 x["texte"][:8000], x["page_from"], x["page_to"], x["section"], x["section"][-1] if x["section"] else None,
                 partie, bool(raisons), raisons))
        conn.execute("INSERT INTO assistant.journal_admin (compte, action, objet, objet_id, apres) "
                     "VALUES (%s, 'ocr', 'document', %s, %s)",
                     ("lecture OCR", str(job["document_id"]), json.dumps(
                         {"version_id": job["version_id"], "pages": lu.pages, "pages_a_verifier": sorted(faibles),
                          "passages": len(passages), "moteur": lu.moteur, "langue": job["langue"]})))
    erreur = _indexer(job["document_id"], job["version_id"])
    _finir(conn, job["id"], "termine", moteur=lu.moteur, pages=lu.pages, pages_a_verifier=sorted(faibles),
           score_moyen=round(lu.score_moyen, 3) if lu.score_moyen is not None else None, passages=len(passages),
           duree_s=round(lu.duree_s, 1), erreur=erreur)
    return {"ok": True, "pages": lu.pages, "passages": len(passages), "pages_a_verifier": sorted(faibles)}


def traiter_file(par: str, conv=None) -> list[dict]:
    import psycopg
    if not _prendre_verrou():
        return [{"refus": "ocr_en_cours"}]
    bilans = []
    try:
        with psycopg.connect(get_settings().conninfo(admin=True), autocommit=True) as conn:
            for _ in range(500):
                job = _suivante(conn)
                if job is None:
                    break
                ocr.chemin_verrou().touch()           # le verrou reste frais pendant une longue file
                try:
                    bilans.append({"lecture": job["id"]} | traiter(conn, job, conv))
                except Exception as exc:              # noqa: BLE001 - une lecture en échec n'arrête pas la file
                    traceback.print_exc()
                    _finir(conn, job["id"], "echec", erreur=f"{type(exc).__name__}: {exc}"[:500])
                    bilans.append({"lecture": job["id"], "ok": False, "erreur": type(exc).__name__})
    finally:
        ocr.chemin_verrou().unlink(missing_ok=True)
    return bilans


# ---------- comparaison avec le texte des cahiers (paquet GraphRAG), sans rien écrire en base ----------

def _mots(t: str) -> set[str]:
    t = "".join(c for c in unicodedata.normalize("NFKD", (t or "").lower()) if not unicodedata.combining(c))
    return set(re.findall(r"[a-z؀-ۿ]{4,}", t))


def comparer_cahiers(pages: int, sortie: Path) -> list[dict]:
    import psycopg
    conv = ocr.convertisseur("fr")
    lignes = []
    with psycopg.connect(get_settings().conninfo(admin=True)) as c:
        for f in sorted(CAHIERS.glob("*.pdf")):
            lu = ocr.lire(f, "fr", conv=conv, pages_max=pages)
            par_page = {int(m.group(1)): m.group(2) for m in re.finditer(r"<!-- page (\d+) -->\n\n(.*?)(?=<!-- page \d+ -->|\Z)",
                                                                       lu.texte, re.S)}
            rappels = []
            # Clé du paquet : le nom du fichier, parfois sans « -compressed » (Ghazela, vu le 29/11)
            cles = ["cahier/" + f.stem]
            if f.stem.endswith("-compressed"):
                cles.append("cahier/" + f.stem.removesuffix("-compressed"))
            cle = next((k for k in cles if c.execute("SELECT 1 FROM assistant.documents WHERE cle = %s LIMIT 1",
                                                      (k,)).fetchone()), cles[0])
            # Tout le document : part des mots lus par l'OCR présents dans le texte du paquet (13 cahiers du paquet
            # n'ont pas de numéro de page : la comparaison page par page est alors impossible)
            entier = " ".join(t for (t,) in c.execute(
                "SELECT k.text FROM assistant.document_chunks k JOIN assistant.document_versions v ON v.id = k.version_id "
                "JOIN assistant.documents d ON d.id = v.document_id WHERE d.cle = %s AND v.id = (SELECT max(v2.id) "
                "FROM assistant.document_versions v2 WHERE v2.document_id = d.id) LIMIT 2000", (cle,)))
            mo, mp = _mots(lu.texte), _mots(entier)
            dans_paquet = round(len(mo & mp) / len(mo), 3) if mo and mp else None
            for p, texte in par_page.items():
                ref = " ".join(t for (t,) in c.execute(
                    "SELECT k.text FROM assistant.document_chunks k JOIN assistant.document_versions v ON v.id = k.version_id "
                    "JOIN assistant.documents d ON d.id = v.document_id WHERE d.cle = %s "
                    "AND %s BETWEEN k.page_from AND coalesce(k.page_to, k.page_from) AND v.id = (SELECT max(v2.id) "
                    "FROM assistant.document_versions v2 WHERE v2.document_id = d.id) LIMIT 200", (cle, p)))
                mr = _mots(ref)
                if mr:
                    rappels.append(len(mr & _mots(texte)) / len(mr))
            lignes.append({"cahier": f.name, "pages": lu.pages, "s_par_page": round(lu.duree_s / max(lu.pages, 1), 2),
                           "score_moyen": round(lu.score_moyen, 3) if lu.score_moyen is not None else None,
                           "pages_a_verifier": len(lu.pages_a_verifier),
                           "rappel_mots_paquet": round(sum(rappels) / len(rappels), 3) if rappels else None,
                           "mots_ocr_dans_paquet": dans_paquet})
            print(json.dumps(lignes[-1], ensure_ascii=False), flush=True)
    entete = ("# Comparaison OCR / texte du paquet GraphRAG des cahiers des charges\n\n"
              f"Généré par `scripts.lire_ocr --comparer-cahiers {pages}` le {time.strftime('%d/%m/%Y')} : OCR local "
              f"({ocr._version_moteur()}, français, page entière) des {pages} premières pages de chaque cahier, comparé "
              "page par page au texte actuel en base (passages du paquet). **Rien n'est remplacé** : décision de Safouen "
              "à prendre sur ces chiffres.\n\n"
              "- mots OCR dans le paquet : part des mots (4 lettres et plus) lus par l'OCR présents dans tout le texte du "
              "paquet ;\n"
              "- rappel par page : part des mots du paquet retrouvés par l'OCR sur la même page (cahiers paginés "
              "seulement) ;\n"
              f"- page à vérifier : score OCR de Docling < {ocr.SCORE_MIN} ou moins de {ocr.CARACTERES_MIN} caractères lus.\n\n"
              "| Cahier | Pages lues | s/page | Score OCR moyen | Pages à vérifier | Mots OCR dans le paquet | "
              "Rappel par page |\n|---|---|---|---|---|---|---|\n")
    sortie.write_text(entete + "".join(
        f"| {x['cahier']} | {x['pages']} | {x['s_par_page']} | {x['score_moyen']} | {x['pages_a_verifier']} | "
        f"{x['mots_ocr_dans_paquet'] if x['mots_ocr_dans_paquet'] is not None else 'texte du paquet introuvable'} | "
        f"{x['rappel_mots_paquet'] if x['rappel_mots_paquet'] is not None else 'non paginé'} |\n" for x in lignes),
        encoding="utf-8")
    return lignes


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--par", default="scripts.lire_ocr")
    p.add_argument("--comparer-cahiers", type=int, metavar="PAGES")
    a = p.parse_args()
    if a.comparer_cahiers:
        comparer_cahiers(a.comparer_cahiers, RACINE / "docs" / "ocr_cahiers.md")
        return 0
    bilans = traiter_file(a.par)
    print(json.dumps(bilans, ensure_ascii=False, default=str))
    return 0 if all(b.get("ok", True) for b in bilans) else 1


if __name__ == "__main__":
    raise SystemExit(main())
