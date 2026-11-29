"""Requêtes de l'espace admin (compte `assistant_gestion`) : SQL paramétré, LIMIT partout.

Chaque modification est écrite au journal dans la MÊME transaction (rien de modifié sans trace).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Connection, text

from app.sources.connaissances import PREFIXE_CLE


def journaliser(c: Connection, compte: str, action: str, objet: str, objet_id: Any = None,
                avant: Any = None, apres: Any = None) -> None:
    c.execute(text("INSERT INTO assistant.journal_admin (compte, action, objet, objet_id, avant, apres) "
                   "VALUES (:c, :a, :o, :i, CAST(:av AS jsonb), CAST(:ap AS jsonb))"),
              {"c": compte, "a": action, "o": objet, "i": None if objet_id is None else str(objet_id),
               "av": None if avant is None else json.dumps(avant, ensure_ascii=False, default=str),
               "ap": None if apres is None else json.dumps(apres, ensure_ascii=False, default=str)})


# ---------- comptes et sessions ----------

def compte_par_identifiant(c: Connection, identifiant: str) -> dict | None:
    r = c.execute(text("SELECT id, identifiant, nom_affiche, mot_de_passe, actif FROM assistant.admin_comptes "
                       "WHERE identifiant = :i LIMIT 1"), {"i": identifiant}).mappings().first()
    return dict(r) if r else None


def ouvrir_session(c: Connection, compte_id: int, jeton_sha256: str, heures: float) -> datetime:
    expire = datetime.now(timezone.utc) + timedelta(hours=heures)
    c.execute(text("DELETE FROM assistant.admin_sessions WHERE compte_id = :c AND expire_le < now()"),
              {"c": compte_id})
    c.execute(text("INSERT INTO assistant.admin_sessions (jeton_sha256, compte_id, expire_le) "
                   "VALUES (:j, :c, :e)"), {"j": jeton_sha256, "c": compte_id, "e": expire})
    c.execute(text("UPDATE assistant.admin_comptes SET derniere_connexion = now() WHERE id = :c"), {"c": compte_id})
    return expire


def session_valide(c: Connection, jeton_sha256: str) -> dict | None:
    r = c.execute(text("""
        SELECT k.id, k.identifiant, k.nom_affiche, s.expire_le
        FROM assistant.admin_sessions s JOIN assistant.admin_comptes k ON k.id = s.compte_id
        WHERE s.jeton_sha256 = :j AND s.expire_le > now() AND k.actif LIMIT 1"""), {"j": jeton_sha256}).mappings().first()
    return dict(r) if r else None


def fermer_session(c: Connection, jeton_sha256: str) -> None:
    c.execute(text("DELETE FROM assistant.admin_sessions WHERE jeton_sha256 = :j"), {"j": jeton_sha256})


# ---------- catégories ----------

_CATEGORIE = """
    SELECT k.id, k.code, k.nom, k.description, k.outils, k.ordre, k.actif, k.modifie_par, k.modifie_le,
           (SELECT count(*) FROM assistant.document_categories dc WHERE dc.categorie_id = k.id) AS documents
    FROM assistant.categories k
"""


def categories(c: Connection) -> list[dict]:
    return [dict(r) for r in c.execute(text(_CATEGORIE + " ORDER BY k.ordre, k.nom LIMIT 200")).mappings()]


def categorie(c: Connection, categorie_id: int) -> dict | None:
    r = c.execute(text(_CATEGORIE + " WHERE k.id = :i LIMIT 1"), {"i": categorie_id}).mappings().first()
    return dict(r) if r else None


def creer_categorie(c: Connection, compte: str, valeurs: dict) -> int:
    cid = c.execute(text("INSERT INTO assistant.categories (code, nom, description, outils, ordre, actif, cree_par) "
                         "VALUES (:code, :nom, :description, CAST(:outils AS text[]), :ordre, :actif, :p) RETURNING id"),
                    valeurs | {"p": compte}).scalar_one()
    journaliser(c, compte, "creer", "categorie", cid, apres=valeurs)
    return cid


def modifier_categorie(c: Connection, compte: str, categorie_id: int, valeurs: dict) -> dict | None:
    avant = categorie(c, categorie_id)
    if avant is None:
        return None
    colonnes = {k: v for k, v in valeurs.items() if k in ("nom", "description", "outils", "ordre", "actif")}
    if colonnes:
        affect = ", ".join(f"{k} = CAST(:{k} AS text[])" if k == "outils" else f"{k} = :{k}" for k in colonnes)
        c.execute(text(f"UPDATE assistant.categories SET {affect}, modifie_par = :p, modifie_le = now() "
                       "WHERE id = :i"), colonnes | {"p": compte, "i": categorie_id})
        journaliser(c, compte, "modifier", "categorie", categorie_id,
                    avant={k: avant[k] for k in colonnes}, apres=colonnes)
    return categorie(c, categorie_id)


# ---------- documents ----------

_DOCUMENT = """
    SELECT d.id, d.title AS titre, d.type, d.language AS langue, d.zone_id, d.created_at AS cree_le,
           d.actif, d.modifie_par, d.modifie_le, so.id AS source_id, so.organisation, so.url AS source_url,
           (SELECT count(*) FROM assistant.document_versions v WHERE v.document_id = d.id) AS versions,
           (SELECT max(v.retrieved_at) FROM assistant.document_versions v WHERE v.document_id = d.id) AS collecte_le,
           (SELECT count(*) FROM assistant.fichiers f WHERE f.document_id = d.id) AS fichiers,
           (SELECT count(*) FROM assistant.document_chunks k JOIN assistant.document_versions v ON v.id = k.version_id
             WHERE v.document_id = d.id) AS passages,
           COALESCE((SELECT array_agg(k.code ORDER BY k.ordre) FROM assistant.document_categories dc
                     JOIN assistant.categories k ON k.id = dc.categorie_id WHERE dc.document_id = d.id), '{}')
             AS categories
    FROM assistant.documents d JOIN assistant.sources so ON so.id = d.source_id
"""


def documents(c: Connection, q: str | None, categorie: str | None, type_: str | None, sans_categorie: bool,
              limite: int, decalage: int, organisation: str | None = None,
              actif: bool | None = None) -> tuple[list[dict], int]:
    conditions, p = [], {"n": limite, "o": decalage}
    if organisation:
        conditions.append("so.organisation = :org")
        p["org"] = organisation
    if actif is not None:
        conditions.append("d.actif = :actif")
        p["actif"] = actif
    if q:
        conditions.append("(d.title ILIKE :q OR so.organisation ILIKE :q)")
        p["q"] = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    if categorie:
        conditions.append("EXISTS (SELECT 1 FROM assistant.document_categories dc JOIN assistant.categories k "
                          "ON k.id = dc.categorie_id WHERE dc.document_id = d.id AND k.code = :cat)")
        p["cat"] = categorie
    if type_:
        conditions.append("d.type = :t")
        p["t"] = type_
    if sans_categorie:
        conditions.append("NOT EXISTS (SELECT 1 FROM assistant.document_categories dc WHERE dc.document_id = d.id)")
    ou = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    total = c.execute(text("SELECT count(*) FROM assistant.documents d JOIN assistant.sources so "
                           f"ON so.id = d.source_id{ou}"), p).scalar_one()
    lignes = c.execute(text(_DOCUMENT + ou + " ORDER BY d.id LIMIT :n OFFSET :o"), p).mappings().all()
    return [dict(r) for r in lignes], total


def document(c: Connection, document_id: int) -> dict | None:
    r = c.execute(text(_DOCUMENT + " WHERE d.id = :i LIMIT 1"), {"i": document_id}).mappings().first()
    if r is None:
        return None
    doc = dict(r)
    doc["liste_versions"] = [dict(v) for v in c.execute(text(
        "SELECT v.id, v.media_type, v.retrieved_at AS collecte_le, v.publication_date, v.validity_status, "
        "v.created_at AS cree_le, v.content_provenance AS provenance, v.full_text IS NOT NULL AS a_du_texte, "
        "(SELECT count(*) FROM assistant.document_chunks k WHERE k.version_id = v.id) AS passages "
        "FROM assistant.document_versions v WHERE v.document_id = :i "
        "ORDER BY v.retrieved_at DESC NULLS LAST, v.id DESC LIMIT 50"), {"i": document_id}).mappings()]
    doc["indexations"] = [dict(r) for r in c.execute(text(
        "SELECT r.id, r.version_id, r.status, r.error, r.counts, r.started_at, r.finished_at "
        "FROM assistant.ingestion_runs r JOIN assistant.document_versions v ON v.id = r.version_id "
        "WHERE v.document_id = :i ORDER BY r.id DESC LIMIT 5"), {"i": document_id}).mappings()]
    doc["lu_par"] = list(c.execute(text(
        "SELECT DISTINCT unnest(k.outils) FROM assistant.document_categories dc JOIN assistant.categories k "
        "ON k.id = dc.categorie_id WHERE dc.document_id = :i AND k.actif ORDER BY 1 LIMIT 20"), {"i": document_id}).scalars())
    doc["lie_a"] = _liens_metier(c, document_id)
    doc["liste_fichiers"] = [dict(f) for f in c.execute(text(
        "SELECT id, version_id, role, nom_origine, media_type, taille, ajoute_par, ajoute_le FROM assistant.fichiers "
        "WHERE document_id = :i ORDER BY id LIMIT 50"), {"i": document_id}).mappings()]
    return doc


def types_documents(c: Connection, categorie: str | None = None) -> list[str]:
    """Types de documents en base ; avec `categorie` : ceux des documents de cette catégorie, le plus fréquent d'abord."""
    if categorie:
        return list(c.execute(text(
            "SELECT d.type FROM assistant.documents d JOIN assistant.document_categories dc ON dc.document_id = d.id "
            "JOIN assistant.categories k ON k.id = dc.categorie_id WHERE k.code = :c GROUP BY d.type "
            "ORDER BY count(*) DESC, d.type LIMIT 100"), {"c": categorie}).scalars())
    return list(c.execute(text("SELECT DISTINCT type FROM assistant.documents ORDER BY 1 LIMIT 100")).scalars())


def classer_document(c: Connection, compte: str, document_id: int, codes: list[str]) -> list[str] | None:
    """Remplace les catégories du document par `codes` ; renvoie les catégories finales (None : document absent)."""
    if c.execute(text("SELECT 1 FROM assistant.documents WHERE id = :i"), {"i": document_id}).first() is None:
        return None
    avant = list(c.execute(text("SELECT k.code FROM assistant.document_categories dc JOIN assistant.categories k "
                                "ON k.id = dc.categorie_id WHERE dc.document_id = :i ORDER BY k.code LIMIT 100"),
                           {"i": document_id}).scalars())
    voulus = sorted(set(codes))
    connus = set(c.execute(text("SELECT code FROM assistant.categories WHERE code = ANY(CAST(:c AS text[])) "
                                "LIMIT 100"), {"c": voulus}).scalars())
    inconnus = sorted(set(voulus) - connus)
    if inconnus:
        raise ValueError(",".join(inconnus))
    if voulus == avant:
        return avant
    c.execute(text("DELETE FROM assistant.document_categories dc USING assistant.categories k "
                   "WHERE k.id = dc.categorie_id AND dc.document_id = :i AND NOT (k.code = ANY(CAST(:c AS text[])))"),
              {"i": document_id, "c": voulus})
    c.execute(text("INSERT INTO assistant.document_categories (document_id, categorie_id, ajoute_par) "
                   "SELECT :i, k.id, :p FROM assistant.categories k WHERE k.code = ANY(CAST(:c AS text[])) "
                   "ON CONFLICT DO NOTHING"), {"i": document_id, "c": voulus, "p": compte})
    journaliser(c, compte, "classer", "document", document_id, avant=avant, apres=voulus)
    return voulus


# ---------- documents : ajout, modification, désactivation, nouvelle version ----------

class DocumentLie(Exception):
    """Le document porte une démarche publiée ou un formulaire : on ne le désactive pas d'ici."""


class VersionIdentique(Exception):
    pass


class IndexationEnCours(Exception):
    pass


def _liens_metier(c: Connection, document_id: int) -> list[str]:
    """Ce qui s'appuie sur ce document en dehors des catégories (démarches publiées, formulaires)."""
    return list(c.execute(text("""
        SELECT 'demarche:' || p.code FROM assistant.parcours_versions v JOIN assistant.parcours p ON p.id = v.parcours_id
        JOIN assistant.document_versions dv ON dv.id = v.document_version_id
        WHERE dv.document_id = :i AND v.statut = 'publie'
        UNION
        SELECT 'formulaire:' || f.code FROM assistant.formulaire_variantes fv JOIN assistant.formulaires f
          ON f.id = fv.formulaire_id JOIN assistant.document_versions dv ON dv.id = fv.document_version_id
        WHERE dv.document_id = :i
        ORDER BY 1 LIMIT 20"""), {"i": document_id}).scalars())


def par_organisation(c: Connection, categorie: str | None, sans_categorie: bool, actif: bool | None) -> list[dict]:
    """Nombre de documents par organisme dans l'onglet affiché (catégorie, état), avec le lien de chaque source."""
    conditions, p = [], {}
    if categorie:
        conditions.append("EXISTS (SELECT 1 FROM assistant.document_categories dc JOIN assistant.categories k "
                          "ON k.id = dc.categorie_id WHERE dc.document_id = d.id AND k.code = :cat)")
        p["cat"] = categorie
    if sans_categorie:
        conditions.append("NOT EXISTS (SELECT 1 FROM assistant.document_categories dc WHERE dc.document_id = d.id)")
    if actif is not None:
        conditions.append("d.actif = :actif")
        p["actif"] = actif
    ou = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    return [dict(r) for r in c.execute(text(
        "SELECT so.organisation, count(*) AS documents FROM assistant.documents d JOIN assistant.sources so "
        f"ON so.id = d.source_id{ou} GROUP BY so.organisation ORDER BY count(*) DESC, so.organisation LIMIT 100"),
        p).mappings()]


def organisations(c: Connection) -> list[str]:
    return list(c.execute(text("SELECT DISTINCT organisation FROM assistant.sources ORDER BY 1 LIMIT 200")).scalars())


def creer_document(c: Connection, compte: str, v: dict) -> int:
    """Nouveau document (sans fichier : il arrive par `ajouter_version`). Source : celle de l'URL si elle existe."""
    import uuid as _uuid
    sid = None
    if v["url"]:
        sid = c.execute(text("SELECT id FROM assistant.sources WHERE url = :u LIMIT 1"), {"u": v["url"]}).scalar()
    if sid is None:
        sid = c.execute(text("INSERT INTO assistant.sources (organisation, title, url, ingestion_mode) "
                             "VALUES (:o, :t, :u, 'manuel') RETURNING id"),
                        {"o": v["organisation"], "t": v["titre"], "u": v["url"]}).scalar_one()
    did = c.execute(text(
        "INSERT INTO assistant.documents (source_id, cle, title, type, zone_id, language, modifie_par, modifie_le) "
        "VALUES (:s, :k, :t, :ty, :z, :l, :p, now()) RETURNING id"),
        {"s": sid, "k": f"admin/{_uuid.uuid4().hex}", "t": v["titre"], "ty": v["type"], "z": v["zone_id"],
         "l": v["langue"], "p": compte}).scalar_one()
    journaliser(c, compte, "creer", "document", did, apres={k: v[k] for k in v if k != "categories"})
    if v["categories"]:
        classer_document(c, compte, did, v["categories"])
    return did


def modifier_document(c: Connection, compte: str, document_id: int, valeurs: dict) -> dict | None:
    avant = document(c, document_id)
    if avant is None:
        return None
    colonnes = {"titre": "title", "langue": "language", "zone_id": "zone_id", "actif": "actif"}
    changes = {k: v for k, v in valeurs.items() if k in colonnes and avant[k] != v}
    if changes.get("actif") is False and avant["lie_a"]:
        raise DocumentLie(",".join(avant["lie_a"]))
    if changes:
        affect = ", ".join(f"{colonnes[k]} = :{k}" for k in changes)
        c.execute(text(f"UPDATE assistant.documents SET {affect}, modifie_par = :p, modifie_le = now() WHERE id = :i"),
                  changes | {"p": compte, "i": document_id})
        action = {False: "desactiver", True: "reactiver"}.get(changes.get("actif"), "modifier") \
            if set(changes) == {"actif"} else "modifier"
        journaliser(c, compte, action, "document", document_id,
                    avant={k: avant[k] for k in changes}, apres=changes)
    return document(c, document_id)


def ajouter_version(c: Connection, compte: str, document_id: int, *, sha: str, media_type: str, chemin: str,
                    nom: str, taille: int, texte: str | None, raison: str | None, passages: list[dict],
                    partie: str, a_verifier: bool) -> dict:
    """Nouvelle version du document avec son fichier et ses passages ; les anciennes restent."""
    from app.sources.cahiers import uuid_passage
    if c.execute(text("SELECT 1 FROM assistant.document_versions WHERE document_id = :d AND sha256 = :s"),
                 {"d": document_id, "s": sha}).first():
        raise VersionIdentique(sha)
    vid = c.execute(text(
        "INSERT INTO assistant.document_versions (document_id, sha256, media_type, original_path, full_text, "
        "content_provenance, retrieved_at) VALUES (:d, :s, :m, :c, :t, :prov, current_date) RETURNING id"),
        {"d": document_id, "s": sha, "m": media_type, "c": chemin, "t": texte,
         "prov": f"Fichier déposé par {compte} (espace admin)"}).scalar_one()
    c.execute(text("INSERT INTO assistant.fichiers (document_id, version_id, role, chemin, nom_origine, media_type, "
                   "taille, sha256, ajoute_par) VALUES (:d, :v, 'original', :c, :n, :m, :ta, :s, :p)"),
              {"d": document_id, "v": vid, "c": chemin, "n": nom, "m": media_type, "ta": taille, "s": sha, "p": compte})
    raisons = ["fichier_depose_admin"] if a_verifier else []
    for x in passages:
        cle = f"p{x['ordinal']:04d}"
        c.execute(text(
            "INSERT INTO assistant.document_chunks (id, version_id, cle, ordinal, text, page_from, page_to, section, "
            "heading, partie, a_verifier, raisons_verification) VALUES (:id, :v, :k, :o, :t, :pf, :pt, "
            "CAST(:sec AS text[]), :h, :partie, :av, CAST(:r AS text[]))"),
            {"id": str(uuid_passage(f"{sha}/{vid}", cle)),           # unique même si le fichier est déposé deux fois
             "v": vid, "k": cle, "o": x["ordinal"], "t": x["texte"][:8000],
             "pf": x["page_from"], "pt": x["page_to"], "sec": x["section"],
             "h": x["section"][-1] if x["section"] else None, "partie": partie, "av": a_verifier, "r": raisons})
    c.execute(text("UPDATE assistant.documents SET modifie_par = :p, modifie_le = now() WHERE id = :d"),
              {"p": compte, "d": document_id})
    resume = {"version_id": vid, "fichier": nom, "taille": taille, "sha256": sha, "texte": texte is not None,
              "sans_texte": raison, "passages": len(passages)}
    journaliser(c, compte, "nouvelle_version", "document", document_id, apres=resume)
    return resume


def demander_ocr(c: Connection, compte: str, document_id: int, langue: str) -> dict:
    """Lecture OCR de la dernière version du document : seulement un PDF sans texte (migration 0022)."""
    v = c.execute(text(
        "SELECT dv.id, dv.full_text IS NOT NULL AS a_du_texte, f.media_type FROM assistant.documents d "
        "JOIN assistant.document_versions dv ON dv.document_id = d.id "
        "LEFT JOIN assistant.fichiers f ON f.version_id = dv.id AND f.role = 'original' WHERE d.id = :d "
        "ORDER BY dv.retrieved_at DESC NULLS LAST, dv.id DESC LIMIT 1"), {"d": document_id}).mappings().first()
    if v is None:
        return {"refus": "document_introuvable"}
    if v["media_type"] != "application/pdf":
        return {"refus": "pas_un_pdf"}
    if v["a_du_texte"]:
        return {"refus": "texte_deja_present"}
    lid = c.execute(text("INSERT INTO assistant.lectures_ocr (document_id, version_id, langue, demande_par) "
                         "VALUES (:d, :v, :l, :p) RETURNING id"),
                    {"d": document_id, "v": v["id"], "l": langue, "p": compte}).scalar_one()
    journaliser(c, compte, "demander_ocr", "document", document_id, apres={"version_id": v["id"], "langue": langue})
    return {"lecture_id": lid, "version_id": v["id"], "langue": langue, "statut": "en_attente"}


def lectures_ocr(c: Connection, document_id: int) -> list[dict]:
    return [dict(r) for r in c.execute(text(
        "SELECT id, version_id, langue, statut, moteur, pages, pages_a_verifier, score_moyen, passages, duree_s, erreur, "
        "demande_par, demande_le, debut_le, fin_le FROM assistant.lectures_ocr WHERE document_id = :d "
        "ORDER BY id DESC LIMIT 10"), {"d": document_id}).mappings()]


def ouvrir_indexation(c: Connection, document_id: int) -> dict | None:
    """Dernière version du document et son nombre de passages ; une indexation en cours est refusée."""
    v = c.execute(text(
        "SELECT dv.id AS version_id, d.source_id, (SELECT count(*) FROM assistant.document_chunks k "
        "WHERE k.version_id = dv.id) AS passages FROM assistant.documents d JOIN assistant.document_versions dv "
        "ON dv.document_id = d.id WHERE d.id = :d ORDER BY dv.retrieved_at DESC NULLS LAST, dv.id DESC LIMIT 1"),
        {"d": document_id}).mappings().first()
    if v is None:
        return None
    en_cours = c.execute(text("SELECT 1 FROM assistant.ingestion_runs WHERE version_id = :v AND status = 'en_cours' "
                              "AND started_at > now() - interval '1 hour'"), {"v": v["version_id"]}).first()
    if en_cours:
        raise IndexationEnCours(document_id)
    rid = c.execute(text("INSERT INTO assistant.ingestion_runs (source_id, version_id, status, counts) "
                         "VALUES (:s, :v, 'en_cours', CAST(:c AS jsonb)) RETURNING id"),
                    {"s": v["source_id"], "v": v["version_id"],
                     "c": json.dumps({"origine": "espace_admin"})}).scalar_one()
    return dict(v) | {"run_id": rid}


def fermer_indexation(c: Connection, run_id: int, ok: bool, counts: dict, erreur: str | None) -> None:
    c.execute(text("UPDATE assistant.ingestion_runs SET status = :s, error = :e, counts = CAST(:c AS jsonb), "
                   "finished_at = now() WHERE id = :i"),
              {"s": "reussi" if ok else "echec", "e": erreur, "c": json.dumps(counts), "i": run_id})


def fichier(c: Connection, fichier_id: int) -> dict | None:
    r = c.execute(text("SELECT id, document_id, chemin, nom_origine, media_type, taille, sha256 FROM assistant.fichiers "
                       "WHERE id = :i LIMIT 1"), {"i": fichier_id}).mappings().first()
    return dict(r) if r else None


# ---------- onglets : démarches SICAD, fiches AFI ----------

_DERNIERE = """dv.id = (SELECT v2.id FROM assistant.document_versions v2 WHERE v2.document_id = d.id
                    ORDER BY v2.retrieved_at DESC NULLS LAST, v2.id DESC LIMIT 1)"""


def _motif(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def sicad(c: Connection, q: str | None, secteur: str | None, type_fiche: str | None, organisme: str | None,
          actif: bool | None, limite: int, decalage: int) -> dict:
    """Fiches SICAD (dernière version) avec leurs liens, filtres et nombre par secteur / type / organisme.
    Une démarche ajoutée depuis l'admin et pas encore lue apparaît aussi (sans version : titre saisi, état de lecture)."""
    from app.sources.sicad import TYPE_DOCUMENT
    conditions, p = ["d.type = :type_doc"], {"n": limite, "o": decalage, "type_doc": TYPE_DOCUMENT}
    if q:
        conditions.append("(COALESCE(de.titre, d.title) ILIKE :q OR array_to_string(de.domaines, ' ') ILIKE :q "
                          "OR array_to_string(de.documents_joints, ' ') ILIKE :q)")
        p["q"] = _motif(q)
    if actif is not None:
        conditions.append("d.actif = :actif")
        p["actif"] = actif
    base = ("FROM assistant.documents d JOIN assistant.sources so ON so.id = d.source_id "
            "LEFT JOIN LATERAL (SELECT v2.id, v2.retrieved_at, v2.content_provenance FROM assistant.document_versions v2 "
            "  WHERE v2.document_id = d.id ORDER BY v2.retrieved_at DESC NULLS LAST, v2.id DESC LIMIT 1) dv ON true "
            "LEFT JOIN assistant.demarches_externes de ON de.version_id = dv.id "
            "WHERE " + " AND ".join(conditions))
    facettes = {
        "secteurs": [dict(r) for r in c.execute(text(f"SELECT de.secteur AS valeur, count(*) AS n {base} "
                                                     "AND de.secteur IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 50"), p).mappings()],
        "types": [dict(r) for r in c.execute(text(f"SELECT de.type_fiche AS valeur, count(*) AS n {base} "
                                                  "AND de.type_fiche IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 20"), p).mappings()],
        "organismes": [dict(r) for r in c.execute(text(
            f"SELECT o AS valeur, count(*) AS n FROM (SELECT de.organismes {base}) t "
            "CROSS JOIN LATERAL unnest(t.organismes) o GROUP BY 1 ORDER BY 2 DESC LIMIT 50"), p).mappings()],
    }
    for nom, colonne in (("secteur", "de.secteur = :secteur"), ("type_fiche", "de.type_fiche = :type_fiche"),
                         ("organisme", ":organisme = ANY(de.organismes)")):
        valeur = {"secteur": secteur, "type_fiche": type_fiche, "organisme": organisme}[nom]
        if valeur:
            base += f" AND {colonne}"
            p[nom] = valeur
    total = c.execute(text(f"SELECT count(*) {base}"), p).scalar_one()
    lignes = [dict(r) for r in c.execute(text(
        "SELECT d.id AS document_id, d.actif, COALESCE(de.titre, d.title) AS titre, de.type_fiche, "
        "COALESCE(de.organismes, '{}') AS organismes, de.secteur, COALESCE(de.domaines, '{}') AS domaines, "
        "COALESCE(de.documents_joints, '{}') AS documents_joints, so.url, dv.retrieved_at AS collecte_le, "
        "dv.id IS NOT NULL AS lue, so.last_status AS statut_lecture, so.last_error AS erreur_lecture, "
        f"so.last_checked_at AS lu_le {base} ORDER BY dv.id IS NOT NULL, de.secteur, COALESCE(de.titre, d.title), d.id "
        "LIMIT :n OFFSET :o"), p).mappings()]
    return {"fiches": lignes, "total": total, **facettes}


class DemarcheExistante(Exception):
    pass


class AdresseRefusee(Exception):
    pass


def hotes_sicad(c: Connection) -> set[str]:
    """Sites des fiches SICAD déjà en base (dump AFI) : seule origine acceptée pour une démarche ajoutée."""
    from urllib.parse import urlsplit

    from app.sources.sicad import TYPE_DOCUMENT
    urls = c.execute(text("SELECT DISTINCT so.url FROM assistant.documents d JOIN assistant.sources so "
                          "ON so.id = d.source_id WHERE d.type = :t AND so.url IS NOT NULL LIMIT 2000"),
                     {"t": TYPE_DOCUMENT}).scalars()
    return {urlsplit(u).netloc.lower() for u in urls if urlsplit(u).netloc}


def creer_demarche(c: Connection, compte: str, url: str, titre: str) -> int:
    """Démarche SICAD ajoutée par l'admin : source + document (catégories des autres fiches SICAD), sans version.
    Son texte arrive à la première lecture de la page (scripts.relire_sources --demarche)."""
    from urllib.parse import urlsplit

    from app.sources.organismes import cle_document
    from app.sources.sicad import ORGANISATION, TYPE_DOCUMENT
    if urlsplit(url).netloc.lower() not in hotes_sicad(c):
        raise AdresseRefusee(url)
    if c.execute(text("SELECT 1 FROM assistant.sources WHERE url = :u UNION SELECT 1 FROM assistant.documents "
                      "WHERE cle = :k LIMIT 1"), {"u": url, "k": cle_document(url)}).first():
        raise DemarcheExistante(url)
    sid = c.execute(text("INSERT INTO assistant.sources (organisation, title, url, ingestion_mode) "
                         "VALUES (:o, :t, :u, 'automatique') RETURNING id"),
                    {"o": ORGANISATION, "t": titre, "u": url}).scalar_one()
    did = c.execute(text(
        "INSERT INTO assistant.documents (source_id, cle, title, type, language, modifie_par, modifie_le) "
        "VALUES (:s, :k, :t, :ty, 'fr', :p, now()) RETURNING id"),
        {"s": sid, "k": cle_document(url), "t": titre, "ty": TYPE_DOCUMENT, "p": compte}).scalar_one()
    journaliser(c, compte, "creer", "demarche", did, apres={"url": url, "titre": titre})
    # Mêmes catégories que les fiches SICAD déjà en base (la plus fréquente), jamais un code écrit ici.
    codes = list(c.execute(text(
        "SELECT k.code FROM assistant.document_categories dc JOIN assistant.categories k ON k.id = dc.categorie_id "
        "JOIN assistant.documents d ON d.id = dc.document_id WHERE d.type = :t AND d.id <> :i AND k.actif "
        "GROUP BY k.code ORDER BY count(*) DESC LIMIT 1"), {"t": TYPE_DOCUMENT, "i": did}).scalars())
    if codes:
        classer_document(c, compte, did, codes)
    return did


def demarches_a_relire(c: Connection, urls: list[str]) -> set[str]:
    """Parmi `urls`, celles d'une démarche SICAD active (seules pages SICAD qu'on relit)."""
    from app.sources.sicad import TYPE_DOCUMENT
    return set(c.execute(text(
        "SELECT so.url FROM assistant.documents d JOIN assistant.sources so ON so.id = d.source_id "
        "WHERE d.type = :t AND d.actif AND so.url = ANY(CAST(:u AS text[])) LIMIT 100"),
        {"t": TYPE_DOCUMENT, "u": urls}).scalars())


def fiches_afi(c: Connection, q: str | None, actif: bool | None, limite: int, decalage: int) -> dict:
    """Fiches de la base de connaissances de l'AFI (dernière version) : question et réponse."""
    conditions, p = ["d.type = 'fiche_afi'", _DERNIERE], {"n": limite, "o": decalage}
    if q:
        conditions.append("(d.title ILIKE :q OR dv.full_text ILIKE :q)")
        p["q"] = _motif(q)
    if actif is not None:
        conditions.append("d.actif = :actif")
        p["actif"] = actif
    base = ("FROM assistant.documents d JOIN assistant.document_versions dv ON dv.document_id = d.id "
            "WHERE " + " AND ".join(conditions))
    total = c.execute(text(f"SELECT count(*) {base}"), p).scalar_one()
    lignes = []
    for r in c.execute(text(
            "SELECT d.id AS document_id, d.cle, d.actif, d.title AS question, left(dv.full_text, 6000) AS texte, "
            "dv.retrieved_at AS collecte_le, COALESCE((SELECT array_agg(k.code ORDER BY k.ordre) FROM "
            "assistant.document_categories dc JOIN assistant.categories k ON k.id = dc.categorie_id "
            f"WHERE dc.document_id = d.id), '{{}}') AS categories {base} ORDER BY d.id LIMIT :n OFFSET :o"), p).mappings():
        x = dict(r)
        texte = x.pop("texte") or ""
        titre = f"# {x['question']}"
        x["reponse"] = texte[len(titre):].strip() if texte.startswith(titre) else texte.strip()
        cle, n = x.pop("cle") or "", len(PREFIXE_CLE)
        x["fiche"] = int(cle[n:]) if cle.startswith(PREFIXE_CLE) and cle[n:].isdigit() else None
        lignes.append(x)
    return {"fiches": lignes, "total": total}


# ---------- liens des organismes (migration 0012) ----------

_LIEN = """
    SELECT l.id, l.organisation, l.sujet, l.titre, l.url, l.lien_seul, l.actif, l.note, l.cree_par, l.cree_le,
           l.modifie_par, l.modifie_le, so.last_status AS statut_lecture, so.last_error AS erreur_lecture,
           so.last_checked_at AS lu_le,
           (SELECT d.id FROM assistant.documents d WHERE d.source_id = so.id ORDER BY d.id LIMIT 1) AS document_id,
           (SELECT count(*) FROM assistant.document_chunks k JOIN assistant.document_versions v ON v.id = k.version_id
             JOIN assistant.documents d ON d.id = v.document_id WHERE d.source_id = so.id
             AND v.id = (SELECT v2.id FROM assistant.document_versions v2 WHERE v2.document_id = d.id
                         ORDER BY v2.retrieved_at DESC NULLS LAST, v2.id DESC LIMIT 1)) AS passages
    FROM assistant.liens_organismes l LEFT JOIN assistant.sources so ON so.url = l.url
"""


def liens(c: Connection) -> list[dict]:
    return [dict(r) for r in c.execute(text(_LIEN + " ORDER BY l.organisation, l.sujet, l.id LIMIT 1000")).mappings()]


def lien(c: Connection, lien_id: int) -> dict | None:
    r = c.execute(text(_LIEN + " WHERE l.id = :i LIMIT 1"), {"i": lien_id}).mappings().first()
    return dict(r) if r else None


def creer_lien(c: Connection, compte: str, v: dict) -> int:
    lid = c.execute(text("INSERT INTO assistant.liens_organismes (organisation, sujet, titre, url, lien_seul, note, "
                         "cree_par) VALUES (:organisation, :sujet, :titre, :url, :lien_seul, :note, :p) RETURNING id"),
                    v | {"p": compte}).scalar_one()
    journaliser(c, compte, "creer", "lien", lid, apres=v)
    return lid


def modifier_lien(c: Connection, compte: str, lien_id: int, valeurs: dict) -> dict | None:
    """Modifie un lien ; le désactiver (ou le réactiver) fait de même pour les documents lus à cette adresse."""
    avant = lien(c, lien_id)
    if avant is None:
        return None
    changes = {k: v for k, v in valeurs.items() if k in ("organisation", "sujet", "titre", "actif", "note")
               and avant[k] != v}
    if not changes:
        return avant
    affect = ", ".join(f"{k} = :{k}" for k in changes)
    c.execute(text(f"UPDATE assistant.liens_organismes SET {affect}, modifie_par = :p, modifie_le = now() WHERE id = :i"),
              changes | {"p": compte, "i": lien_id})
    documents = []
    if "actif" in changes:
        documents = list(c.execute(text(
            "UPDATE assistant.documents d SET actif = :a, modifie_par = :p, modifie_le = now() FROM assistant.sources so "
            "WHERE so.id = d.source_id AND so.url = :u AND d.actif <> :a RETURNING d.id"),
            {"a": changes["actif"], "p": compte, "u": avant["url"]}).scalars())
    action = {False: "desactiver", True: "reactiver"}.get(changes.get("actif"), "modifier")         if set(changes) == {"actif"} else "modifier"
    journaliser(c, compte, action, "lien", lien_id, avant={k: avant[k] for k in changes},
                apres=changes | ({"documents": documents} if documents else {}))
    return lien(c, lien_id)


# ---------- ancien et nouveau régime (migration 0013) ----------

class CitationAbsente(Exception):
    pass


class PassageIntrouvable(Exception):
    pass


def _regime_brut(c: Connection, code: str) -> dict | None:
    r = c.execute(text("SELECT r.id, r.code, r.intitule, r.motif, r.en_vigueur, p.code AS remplace_par, r.source_cle, "
                       "r.citation FROM assistant.regimes_juridiques r LEFT JOIN assistant.regimes_juridiques p "
                       "ON p.id = r.remplace_par WHERE r.code = :c LIMIT 1"), {"c": code}).mappings().first()
    return dict(r) if r else None


def _verifier_citation(c: Connection, source_cle: str | None, citation: str | None) -> None:
    if not citation:
        return
    t = c.execute(text("SELECT v.full_text FROM assistant.documents d JOIN assistant.document_versions v "
                       "ON v.document_id = d.id WHERE d.cle = :k ORDER BY v.retrieved_at DESC NULLS LAST, v.id DESC "
                       "LIMIT 1"), {"k": source_cle}).scalar()
    if not t or " ".join(citation.split()) not in " ".join(t.split()):
        raise CitationAbsente(source_cle)


def enregistrer_regime(c: Connection, compte: str, code: str, v: dict, nouveau: bool) -> dict:
    """Crée ou modifie un régime ; la phrase source doit figurer dans la dernière version du document cité."""
    avant = _regime_brut(c, code)
    final = (avant or {}) | v
    _verifier_citation(c, final.get("source_cle"), final.get("citation"))
    remplace = None
    if final.get("remplace_par"):
        remplace = c.execute(text("SELECT id FROM assistant.regimes_juridiques WHERE code = :c"),
                             {"c": final["remplace_par"]}).scalar()
        if remplace is None or final["remplace_par"] == code:
            raise ValueError("remplace_par")
    valeurs = {"intitule": final["intitule"], "motif": final["motif"], "en_vigueur": final["en_vigueur"],
               "remplace_par": remplace, "source_cle": final.get("source_cle"), "citation": final.get("citation")}
    if nouveau:
        c.execute(text("INSERT INTO assistant.regimes_juridiques (code, intitule, motif, en_vigueur, remplace_par, "
                       "source_cle, citation, cree_par) VALUES (:code, :intitule, :motif, :en_vigueur, :remplace_par, "
                       ":source_cle, :citation, :p)"), valeurs | {"code": code, "p": compte})
        journaliser(c, compte, "creer", "regime", code, apres=v)
    else:
        c.execute(text("UPDATE assistant.regimes_juridiques SET intitule = :intitule, motif = :motif, "
                       "en_vigueur = :en_vigueur, remplace_par = :remplace_par, source_cle = :source_cle, "
                       "citation = :citation, modifie_par = :p, modifie_le = now() WHERE code = :code"),
                  valeurs | {"code": code, "p": compte})
        journaliser(c, compte, "modifier", "regime", code, avant={k: avant[k] for k in v if k in avant},
                    apres=v)
    return _regime_brut(c, code)


def passage_courant(c: Connection, document_id: int, empreinte_: str) -> str | None:
    """Texte du passage d'empreinte donnée dans la dernière version du document (None s'il n'y est plus)."""
    from app.processing.regimes import empreinte
    for (t,) in c.execute(text(
            "SELECT k.text FROM assistant.document_chunks k WHERE k.version_id = (SELECT v.id FROM "
            "assistant.document_versions v WHERE v.document_id = :d ORDER BY v.retrieved_at DESC NULLS LAST, v.id DESC "
            "LIMIT 1) ORDER BY k.ordinal LIMIT 5000"), {"d": document_id}):
        if empreinte(t) == empreinte_:
            return t
    return None


def _decision_active(c: Connection, document_id: int, empreinte_: str) -> dict | None:
    r = c.execute(text("SELECT dp.id, dp.decision, r.code AS regime, dp.remplace_par_document, dp.note "
                       "FROM assistant.decisions_passages dp LEFT JOIN assistant.regimes_juridiques r ON r.id = dp.regime_id "
                       "WHERE dp.document_id = :d AND dp.empreinte = :e AND dp.actif LIMIT 1"),
                  {"d": document_id, "e": empreinte_}).mappings().first()
    return dict(r) if r else None


def decider_passage(c: Connection, compte: str, v: dict) -> dict:
    """Décision de l'admin sur un passage (remplace la précédente, qui reste au journal)."""
    texte = passage_courant(c, v["document_id"], v["empreinte"])
    if texte is None:
        raise PassageIntrouvable(v["empreinte"])
    regime_id = None
    if v["decision"] == "ancien_regime" and v.get("regime"):
        regime_id = c.execute(text("SELECT id FROM assistant.regimes_juridiques WHERE code = :c AND NOT en_vigueur"),
                              {"c": v["regime"]}).scalar()
        if regime_id is None:
            raise ValueError("regime")
    avant = _decision_active(c, v["document_id"], v["empreinte"])
    if avant:
        c.execute(text("UPDATE assistant.decisions_passages SET actif = false WHERE id = :i"), {"i": avant["id"]})
    remplace = v.get("remplace_par_document") if v["decision"] == "ancien_regime" else None
    c.execute(text("INSERT INTO assistant.decisions_passages (document_id, empreinte, extrait, decision, regime_id, "
                   "remplace_par_document, note, decide_par) VALUES (:d, :e, :x, :dec, :r, :rp, :n, :p)"),
              {"d": v["document_id"], "e": v["empreinte"], "x": texte[:8000], "dec": v["decision"], "r": regime_id,
               "rp": remplace, "n": v.get("note"), "p": compte})
    apres = {"decision": v["decision"], "regime": v.get("regime") if regime_id else None,
             "remplace_par_document": remplace, "note": v.get("note")}
    journaliser(c, compte, "decider", "passage", f"{v['document_id']}:{v['empreinte'][:12]}",
                avant={k: avant[k] for k in ("decision", "regime", "remplace_par_document", "note")} if avant else None,
                apres=apres)
    return apres


def retirer_decision(c: Connection, compte: str, document_id: int, empreinte_: str) -> bool:
    avant = _decision_active(c, document_id, empreinte_)
    if avant is None:
        return False
    c.execute(text("UPDATE assistant.decisions_passages SET actif = false WHERE id = :i"), {"i": avant["id"]})
    journaliser(c, compte, "retirer_decision", "passage", f"{document_id}:{empreinte_[:12]}",
                avant={k: avant[k] for k in ("decision", "regime", "remplace_par_document", "note")})
    return True


def revue_regimes(c: Connection) -> dict:
    """Passages des documents lus par l'outil `avantages` qui relèvent d'un régime remplacé (motif) ou portent une
    décision ; décisions « à reprendre » (le texte du passage a changé : la décision ne s'applique plus)."""
    from app.processing import regimes as rg
    from app.repositories.documents import documents_des_outils
    liste = rg.regimes(c)
    anciens = [r for r in liste if not r.en_vigueur]
    docs = documents_des_outils(c, ["avantages"])
    lignes = c.execute(text(
        "SELECT k.id::text AS passage_id, k.text AS texte, k.section, d.id AS document_id, d.title AS titre, "
        "so.organisation, so.url, left(dv.full_text, 300) AS debut FROM assistant.document_chunks k "
        "JOIN assistant.document_versions dv ON dv.id = k.version_id JOIN assistant.documents d ON d.id = dv.document_id "
        "JOIN assistant.sources so ON so.id = d.source_id WHERE d.id = ANY(CAST(:docs AS bigint[])) "
        "AND dv.id = (SELECT v2.id FROM assistant.document_versions v2 WHERE v2.document_id = d.id "
        "ORDER BY v2.retrieved_at DESC NULLS LAST, v2.id DESC LIMIT 1) ORDER BY so.organisation, d.id, k.ordinal "
        "LIMIT 20000"), {"docs": docs}).mappings().all()
    cles = [(l["document_id"], rg.empreinte(l["texte"])) for l in lignes]
    decisions = rg.decisions(c, cles)
    passages, vus = [], set()
    for l, cle in zip(lignes, cles):
        reconnu = rg.regime_du_texte(anciens, l["texte"], l["debut"], *(l["section"] or []))
        d = decisions.get(cle)
        vus.add(cle)
        if reconnu is None and d is None:
            continue
        passages.append({"document_id": l["document_id"], "empreinte": cle[1], "titre": l["titre"],
                         "organisation": l["organisation"], "url": l["url"], "section": l["section"],
                         "texte": l["texte"][:1500], "detection": reconnu.code if reconnu else None,
                         "decision": None if d is None else {k: d[k] for k in ("decision", "regime", "remplace_par_document",
                                                                              "remplace_par_titre", "decide_par", "decide_le")}})
    a_reprendre = [dict(r) for r in c.execute(text(
        "SELECT dp.document_id, dp.empreinte, dp.extrait, dp.decision, r.code AS regime, dp.decide_par, dp.decide_le, "
        "d.title AS titre FROM assistant.decisions_passages dp JOIN assistant.documents d ON d.id = dp.document_id "
        "LEFT JOIN assistant.regimes_juridiques r ON r.id = dp.regime_id WHERE dp.actif ORDER BY dp.id LIMIT 500")).mappings()
        if (r["document_id"], r["empreinte"]) not in vus]
    documents_actuels = [dict(r) for r in c.execute(text(
        "SELECT d.id, d.title AS titre, so.organisation FROM assistant.documents d JOIN assistant.sources so "
        "ON so.id = d.source_id WHERE d.id = ANY(CAST(:docs AS bigint[])) ORDER BY so.organisation, d.title LIMIT 500"),
        {"docs": docs}).mappings()]
    return {"regimes": [{"code": r.code, "intitule": r.intitule, "motif": r.motif.pattern, "en_vigueur": r.en_vigueur,
                         "remplace_par": r.remplace_par_code, "remplace_par_intitule": r.remplace_par_intitule,
                         "source_cle": r.source_cle, "source_titre": r.source_titre, "source_date": r.source_date,
                         "citation": r.citation, "citation_verifiee": r.citation_verifiee} for r in liste],
            "passages": passages, "a_reprendre": a_reprendre, "documents": documents_actuels}


# ---------- lieux de dépôt d'une démarche (brouillon puis publication) ----------

class BrouillonImport(Exception):
    """Un brouillon venu de l'import attend sa relecture : l'admin ne le mélange pas avec sa saisie."""


class SansVersionPubliee(Exception):
    pass


class AucunBrouillon(Exception):
    pass


_ELEMENT_COLONNES = ("type", "groupe", "ordre", "titre", "texte", "texte_source", "responsable", "montant_dt",
                     "unite_montant", "url", "a_verifier", "note_verification")


def _parcours_actif(c: Connection, code: str) -> dict | None:
    r = c.execute(text("SELECT p.id, p.code, p.titre, s.code AS service, s.nom AS service_nom "
                       "FROM assistant.parcours p JOIN assistant.services s ON s.id = p.service_id "
                       "WHERE p.code = :c AND p.actif LIMIT 1"), {"c": code}).mappings().first()
    return dict(r) if r else None


def _version(c: Connection, parcours_id: int, statut: str) -> dict | None:
    r = c.execute(text("SELECT id, numero, origine, note, cree_par, cree_le, publie_par, publie_le "
                       "FROM assistant.parcours_versions WHERE parcours_id = :p AND statut = :s "
                       "ORDER BY numero DESC LIMIT 1"), {"p": parcours_id, "s": statut}).mappings().first()
    return dict(r) if r else None


def _lieux(c: Connection, version_id: int) -> list[dict]:
    return [dict(r) for r in c.execute(text(
        "SELECT texte, url FROM assistant.parcours_elements WHERE version_id = :v AND type = 'depot' "
        "AND parent_id IS NULL ORDER BY ordre, id LIMIT 50"), {"v": version_id}).mappings()]


def brouillons_par_parcours(c: Connection) -> dict[str, int]:
    """Numéro du brouillon en cours, par code de parcours."""
    return dict(c.execute(text(
        "SELECT p.code, max(v.numero) FROM assistant.parcours_versions v JOIN assistant.parcours p "
        "ON p.id = v.parcours_id WHERE v.statut = 'brouillon' GROUP BY p.code LIMIT 100")).all())


def depot(c: Connection, code: str) -> dict | None:
    """Lieux saisis dans la version publiée et dans le brouillon en cours (None : démarche absente)."""
    p = _parcours_actif(c, code)
    if p is None:
        return None
    publie, brouillon = _version(c, p["id"], "publie"), _version(c, p["id"], "brouillon")
    for v in (publie, brouillon):
        if v:
            v["lieux"] = _lieux(c, v["id"])
            del v["id"]
    return p | {"publie": publie, "brouillon": brouillon}


def _verrou(c: Connection, parcours_id: int) -> None:
    """Deux admins ne créent ni ne publient le même brouillon en même temps (verrou de transaction)."""
    c.execute(text("SELECT pg_advisory_xact_lock(hashtext('assistant.parcours_versions'), CAST(:p AS integer))"),
              {"p": parcours_id})


def _ouvrir_brouillon(c: Connection, compte: str, parcours: dict) -> int:
    """Brouillon de l'admin : celui en cours, sinon une copie exacte de la version publiée."""
    b = _version(c, parcours["id"], "brouillon")
    if b is not None:
        if b["origine"] != "admin":
            raise BrouillonImport(parcours["code"])
        return b["id"]
    publie = _version(c, parcours["id"], "publie")
    if publie is None:
        raise SansVersionPubliee(parcours["code"])
    numero = c.execute(text("SELECT coalesce(max(numero), 0) + 1 FROM assistant.parcours_versions "
                            "WHERE parcours_id = :p"), {"p": parcours["id"]}).scalar_one()
    vid = c.execute(text(
        "INSERT INTO assistant.parcours_versions (parcours_id, numero, origine, document_version_id, cree_par, note) "
        "SELECT parcours_id, :n, 'admin', document_version_id, :par, :note FROM assistant.parcours_versions "
        "WHERE id = :src RETURNING id"),
        {"n": numero, "par": compte, "src": publie["id"],
         "note": f"Copie de la v{publie['numero']} par l'espace admin"}).scalar_one()
    elements = c.execute(text(
        "SELECT id, parent_id, " + ", ".join(_ELEMENT_COLONNES) +
        " FROM assistant.parcours_elements WHERE version_id = :v ORDER BY id LIMIT 5000"),
        {"v": publie["id"]}).mappings().all()
    nouveaux: dict[int, int] = {}
    restants = list(elements)
    while restants:                     # parents d'abord, quel que soit l'ordre des identifiants
        suivants = [e for e in restants if e["parent_id"] is not None and e["parent_id"] not in nouveaux]
        for e in (e for e in restants if e["parent_id"] is None or e["parent_id"] in nouveaux):
            nouveaux[e["id"]] = c.execute(text(
                "INSERT INTO assistant.parcours_elements (version_id, parent_id, " + ", ".join(_ELEMENT_COLONNES) +
                ") VALUES (:version_id, :parent, " + ", ".join(f":{k}" for k in _ELEMENT_COLONNES) +
                ") RETURNING id"),
                {k: e[k] for k in _ELEMENT_COLONNES} | {"version_id": vid, "parent": nouveaux.get(e["parent_id"])}
            ).scalar_one()
        if len(suivants) == len(restants):
            raise ValueError("éléments sans parent dans la version publiée")
        restants = suivants
    journaliser(c, compte, "creer_brouillon", "parcours", parcours["code"],
                apres={"version": numero, "copie_de": publie["numero"], "elements": len(elements)})
    return vid


def enregistrer_lieux(c: Connection, compte: str, code: str, lieux: list[dict]) -> dict | None:
    """Remplace les lieux de dépôt du brouillon (créé au besoin) par `lieux`, dans l'ordre donné."""
    p = _parcours_actif(c, code)
    if p is None:
        return None
    _verrou(c, p["id"])
    vid = _ouvrir_brouillon(c, compte, p)
    avant = _lieux(c, vid)
    if avant != lieux:
        c.execute(text("DELETE FROM assistant.parcours_elements WHERE version_id = :v AND type = 'depot'"),
                  {"v": vid})
        for i, l in enumerate(lieux):
            c.execute(text("INSERT INTO assistant.parcours_elements (version_id, type, ordre, texte, url) "
                           "VALUES (:v, 'depot', :o, :t, :u)"), {"v": vid, "o": i, "t": l["texte"], "u": l["url"]})
        journaliser(c, compte, "modifier_lieux", "parcours", code, avant=avant, apres=lieux)
    return depot(c, code)


def publier_brouillon(c: Connection, compte: str, code: str, source: str) -> dict | None:
    """Archive la version publiée et publie le brouillon de l'admin ; `source` dit d'où viennent les lieux."""
    p = _parcours_actif(c, code)
    if p is None:
        return None
    _verrou(c, p["id"])
    b, publie = _version(c, p["id"], "brouillon"), _version(c, p["id"], "publie")
    if b is None:
        raise AucunBrouillon(code)
    if b["origine"] != "admin":
        raise BrouillonImport(code)
    avant = _lieux(c, publie["id"]) if publie else []
    c.execute(text("UPDATE assistant.parcours_versions SET statut = 'archive' WHERE parcours_id = :p "
                   "AND statut = 'publie'"), {"p": p["id"]})
    c.execute(text("UPDATE assistant.parcours_versions SET statut = 'publie', publie_par = :par, publie_le = now(), "
                   "note = concat_ws(' | ', note, CAST(:n AS text)) WHERE id = :v"),
              {"par": compte, "n": f"Lieux de dépôt, source : {source}", "v": b["id"]})
    journaliser(c, compte, "publier", "parcours", code,
                avant={"version": publie["numero"] if publie else None, "lieux": avant},
                apres={"version": b["numero"], "lieux": _lieux(c, b["id"]), "source": source})
    return depot(c, code)


def abandonner_brouillon(c: Connection, compte: str, code: str) -> dict | None:
    p = _parcours_actif(c, code)
    if p is None:
        return None
    _verrou(c, p["id"])
    b = _version(c, p["id"], "brouillon")
    if b is None:
        raise AucunBrouillon(code)
    if b["origine"] != "admin":
        raise BrouillonImport(code)
    lieux = _lieux(c, b["id"])
    c.execute(text("DELETE FROM assistant.parcours_versions WHERE id = :v AND statut = 'brouillon'"), {"v": b["id"]})
    journaliser(c, compte, "abandonner_brouillon", "parcours", code, avant={"version": b["numero"], "lieux": lieux})
    return depot(c, code)


# ---------- formulaires reçus (demandes envoyées par les investisseurs) ----------

def demandes(c: Connection, formulaire: str | None, limite: int, decalage: int) -> dict:
    """Demandes reçues, plus récentes d'abord, et leur nombre par formulaire. Sans les valeurs ni le contact."""
    ou, p = "", {"n": limite, "o": decalage}
    if formulaire:
        ou, p["f"] = " WHERE f.code = :f", formulaire
    base = ("FROM assistant.demandes d JOIN assistant.formulaires f ON f.id = d.formulaire_id "
            "JOIN assistant.parcours p ON p.id = d.parcours_id JOIN assistant.services s ON s.id = p.service_id")
    total = c.execute(text(f"SELECT count(*) {base}{ou}"), p).scalar_one()
    lignes = [dict(r) for r in c.execute(text(
        "SELECT d.id, d.reference, f.code AS formulaire, f.titre AS formulaire_titre, s.nom AS service_nom, "
        "p.code AS parcours, p.titre AS parcours_titre, d.langue, d.lot_ids, d.statut, d.envoyee_le, "
        "d.consultee_le, pr.email AS promoteur_email, "
        "EXISTS (SELECT 1 FROM assistant.demande_contacts k WHERE k.demande_id = d.id) AS contact "
        f"{base} LEFT JOIN assistant.promoteurs pr ON pr.id = d.promoteur_id{ou} "
        "ORDER BY d.envoyee_le DESC, d.id DESC LIMIT :n OFFSET :o"), p).mappings()]
    nouvelles = c.execute(text("SELECT count(*) FROM assistant.demandes WHERE consultee_le IS NULL")).scalar_one()
    par_formulaire = [dict(r) for r in c.execute(text(
        "SELECT f.code, f.titre, count(d.id) AS demandes FROM assistant.formulaires f "
        "LEFT JOIN assistant.demandes d ON d.formulaire_id = f.id GROUP BY f.id, f.code, f.titre ORDER BY f.id LIMIT 50"
    )).mappings()]
    return {"demandes": lignes, "total": total, "nouvelles": nouvelles, "par_formulaire": par_formulaire}


def _champs_du_formulaire(c: Connection, formulaire_id: int, langue: str) -> list[dict]:
    """Champs dans l'ordre du formulaire officiel, libellés dans la langue de la demande (sinon en français)."""
    return [dict(r) for r in c.execute(text("""
        SELECT ch.code, ch.section, ch.type, ch.categorie_donnee, ch.choix, ch.unite,
               COALESCE(l.libelle, lf.libelle, ch.code) AS libelle,
               COALESCE(sl.libelle, slf.libelle, ch.section) AS section_libelle
        FROM assistant.formulaire_champs ch
        JOIN assistant.formulaire_sections se ON se.formulaire_id = ch.formulaire_id AND se.code = ch.section
        LEFT JOIN assistant.formulaire_champ_libelles l ON l.champ_id = ch.id AND l.langue = :l
        LEFT JOIN assistant.formulaire_champ_libelles lf ON lf.champ_id = ch.id AND lf.langue = 'fr'
        LEFT JOIN assistant.formulaire_section_libelles sl ON sl.section_id = se.id AND sl.langue = :l
        LEFT JOIN assistant.formulaire_section_libelles slf ON slf.section_id = se.id AND slf.langue = 'fr'
        WHERE ch.formulaire_id = :f ORDER BY se.ordre, ch.ordre LIMIT 300"""), {"f": formulaire_id, "l": langue}).mappings()]


def _valeur_lisible(champ: dict, valeur: str, langue: str) -> str:
    for ch in champ.get("choix") or []:
        if ch.get("valeur") == valeur:
            libelles = ch.get("libelles") or {}
            return libelles.get(langue) or libelles.get("fr") or valeur
    return valeur


def demande(c: Connection, compte: str, demande_id: int) -> dict | None:
    """Une demande reçue, champ par champ comme le formulaire officiel, avec le contact consenti.
    L'ouverture d'une demande qui porte un contact est écrite au journal (même transaction)."""
    d = c.execute(text(
        "SELECT d.id, d.reference, d.formulaire_id, f.code AS formulaire, f.titre AS formulaire_titre, s.nom AS service_nom, "
        "p.code AS parcours, p.titre AS parcours_titre, d.parcours_version_id, d.langue, d.lot_ids, d.valeurs, d.statut, "
        "d.envoyee_le, d.consultee_le, d.consultee_par, pr.email AS promoteur_email, "
        "k.valeurs AS contact, k.consentement_texte, k.consentement_le "
        "FROM assistant.demandes d JOIN assistant.formulaires f ON f.id = d.formulaire_id "
        "JOIN assistant.parcours p ON p.id = d.parcours_id JOIN assistant.services s ON s.id = p.service_id "
        "LEFT JOIN assistant.promoteurs pr ON pr.id = d.promoteur_id "
        "LEFT JOIN assistant.demande_contacts k ON k.demande_id = d.id WHERE d.id = :i LIMIT 1"),
        {"i": demande_id}).mappings().first()
    if d is None:
        return None
    d = dict(d)
    if d["consultee_le"] is None:            # première ouverture : la demande n'est plus « nouvelle » (migration 0016)
        d["consultee_le"], d["consultee_par"] = c.execute(text(
            "UPDATE assistant.demandes SET consultee_le = now(), consultee_par = :a WHERE id = :i "
            "AND consultee_le IS NULL RETURNING consultee_le, consultee_par"), {"a": compte, "i": demande_id}).one()
    projet, contact = d.pop("valeurs") or {}, d.pop("contact") or {}
    sections: list[dict] = []
    for ch in _champs_du_formulaire(c, d.pop("formulaire_id"), d["langue"]):
        source = contact if ch["categorie_donnee"] == "contact" else projet if ch["categorie_donnee"] == "projet" else {}
        if ch["code"] not in source:
            continue
        if not sections or sections[-1]["code"] != ch["section"]:
            sections.append({"code": ch["section"], "libelle": ch["section_libelle"], "champs": []})
        sections[-1]["champs"].append({"code": ch["code"], "libelle": ch["libelle"], "categorie": ch["categorie_donnee"],
                                       "valeur": _valeur_lisible(ch, source[ch["code"]], d["langue"]),
                                       "unite": ch["unite"]})
    d["sections"] = sections
    d["a_un_contact"] = bool(contact)
    if contact:
        journaliser(c, compte, "consulter", "demande", demande_id,
                    apres={"reference": d["reference"], "contact": True})
    return d


# ---------- bulle du site : conversations, promoteurs, visiteurs (migration 0015) ----------

def conversations_admin(c: Connection, qui: str | None, promoteur_id: int | None, visiteur_id: int | None,
                        q: str | None, limite: int, decalage: int, avis: str | None = None) -> tuple[list[dict], int]:
    conditions, p = [], {"n": limite, "o": decalage}
    if avis == "negatifs":
        conditions.append("EXISTS (SELECT 1 FROM assistant.avis_reponses a WHERE a.conversation_id = cv.id AND a.valeur = -1)")
    elif avis == "commentaires":
        conditions.append("EXISTS (SELECT 1 FROM assistant.avis_reponses a WHERE a.conversation_id = cv.id "
                          "AND a.commentaire IS NOT NULL)")
    if qui == "promoteurs":
        conditions.append("cv.promoteur_id IS NOT NULL")
    elif qui == "visiteurs":
        conditions.append("cv.promoteur_id IS NULL")
    if promoteur_id:
        conditions.append("cv.promoteur_id = :p")
        p["p"] = promoteur_id
    if visiteur_id:
        conditions.append("cv.visiteur_id = :v")
        p["v"] = visiteur_id
    if q:
        conditions.append("(cv.titre ILIKE :q OR pr.email ILIKE :q OR EXISTS (SELECT 1 FROM assistant.conversation_messages "
                          "m WHERE m.conversation_id = cv.id AND m.texte ILIKE :q))")
        p["q"] = _motif(q)
    ou = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    base = "FROM assistant.conversations cv LEFT JOIN assistant.promoteurs pr ON pr.id = cv.promoteur_id"
    total = c.execute(text(f"SELECT count(*) {base}{ou}"), p).scalar_one()
    lignes = [dict(r) for r in c.execute(text(
        "SELECT cv.id, cv.titre, cv.langue, cv.cree_le, cv.mise_a_jour_le, cv.visiteur_id, cv.promoteur_id, "
        "pr.email AS promoteur_email, pr.nom_affiche AS promoteur_nom, "
        "(SELECT count(*) FROM assistant.conversation_messages m WHERE m.conversation_id = cv.id) AS messages, "
        "(SELECT count(*) FILTER (WHERE a.valeur = 1) FROM assistant.avis_reponses a WHERE a.conversation_id = cv.id) AS avis_positifs, "
        "(SELECT count(*) FILTER (WHERE a.valeur = -1) FROM assistant.avis_reponses a WHERE a.conversation_id = cv.id) AS avis_negatifs, "
        "(SELECT count(a.commentaire) FROM assistant.avis_reponses a WHERE a.conversation_id = cv.id) AS commentaires "
        f"{base}{ou} ORDER BY cv.mise_a_jour_le DESC LIMIT :n OFFSET :o"), p).mappings()]
    return lignes, total


def profil_du_besoin(appels: list[list[dict]]) -> dict:
    """Fiche du besoin : ce que la personne a demandé, d'après les arguments des outils appelés pour elle
    (activité, gouvernorat, zone, surface, budget, service…), sans rien déduire d'autre."""
    outils: dict[str, int] = {}
    criteres: dict[str, list] = {}
    for liste in appels:
        for a in liste or []:
            outils[a.get("outil", "?")] = outils.get(a.get("outil", "?"), 0) + 1
            arguments = dict(a.get("arguments") or {})
            for k, v in list(arguments.items()):          # projet {activite, nombre_emplois…} : un niveau aplati
                if isinstance(v, dict) and k != "point":
                    arguments.pop(k)
                    arguments.update({kk: vv for kk, vv in v.items() if kk not in arguments})
            for k, v in arguments.items():
                for x in (v if isinstance(v, list) else [v]):
                    if x in (None, "", [], {}) or isinstance(x, dict):
                        continue
                    vals = criteres.setdefault(k, [])
                    if x not in vals and len(vals) < 10:
                        vals.append(x)
    return {"outils": outils, "criteres": criteres}


def conversation_admin(c: Connection, conversation_id: str) -> dict | None:
    r = c.execute(text(
        "SELECT cv.id, cv.titre, cv.langue, cv.cree_le, cv.mise_a_jour_le, cv.visiteur_id, cv.promoteur_id, "
        "pr.email AS promoteur_email, pr.nom_affiche AS promoteur_nom FROM assistant.conversations cv "
        "LEFT JOIN assistant.promoteurs pr ON pr.id = cv.promoteur_id WHERE cv.id = CAST(:i AS uuid) LIMIT 1"),
        {"i": conversation_id}).mappings().first()
    if r is None:
        return None
    d = dict(r)
    d["messages"] = [dict(m) for m in c.execute(text(       # les 400 derniers, dans l'ordre
        "SELECT * FROM (SELECT m.id, m.role, m.texte, m.langue, m.donnees_masquees, m.outils, m.sources, m.a_confirmer, "
        "m.controle_ok, m.duree_ms, m.modele, m.cree_le, a.valeur AS avis, a.raison AS avis_raison, "
        "a.commentaire AS avis_commentaire, a.modifie_le AS avis_le FROM assistant.conversation_messages m "
        "LEFT JOIN assistant.avis_reponses a ON a.message_id = m.id "
        "WHERE m.conversation_id = CAST(:i AS uuid) ORDER BY m.id DESC LIMIT 400) d ORDER BY id"),
        {"i": conversation_id}).mappings()]
    d["profil"] = profil_du_besoin([m["outils"] for m in d["messages"] if m["role"] == "utilisateur"])
    # Faits : questions notées comme besoins non couverts (outil noter_besoin), sans modèle
    d["profil"]["besoins_non_couverts"] = list(dict.fromkeys(
        a["arguments"]["question"] for m in d["messages"] if m["role"] == "utilisateur" for a in (m["outils"] or [])
        if a.get("outil") == "noter_besoin" and (a.get("arguments") or {}).get("question")))[:10]
    f = c.execute(text("SELECT fiche, messages_lus, modele, genere_par, genere_le FROM assistant.conversation_fiches "
                       "WHERE conversation_id = CAST(:i AS uuid) LIMIT 1"), {"i": conversation_id}).mappings().first()
    d["fiche_ia"] = (dict(f) | {"a_jour": f["messages_lus"] == len(d["messages"])}) if f else None
    return d


def enregistrer_fiche(c: Connection, compte: str, conversation_id: str, fiche: dict, messages_lus: int,
                      modele: str) -> None:
    """Fiche estimée par l'IA (migration 0018) : remplacée à chaque génération ; la génération est journalisée."""
    c.execute(text(
        "INSERT INTO assistant.conversation_fiches (conversation_id, fiche, messages_lus, modele, genere_par) "
        "VALUES (CAST(:i AS uuid), CAST(:f AS jsonb), :n, :m, :p) ON CONFLICT (conversation_id) DO UPDATE SET fiche = EXCLUDED.fiche, "
        "messages_lus = EXCLUDED.messages_lus, modele = EXCLUDED.modele, genere_par = EXCLUDED.genere_par, "
        "genere_le = now()"), {"i": conversation_id, "f": json.dumps(fiche, ensure_ascii=False), "n": messages_lus, "m": modele, "p": compte})
    journaliser(c, compte, "generer_fiche", "conversation", conversation_id,
                apres={"modele": modele, "messages_lus": messages_lus})


def promoteurs_admin(c: Connection, q: str | None, limite: int, decalage: int) -> tuple[list[dict], int]:
    ou, p = "", {"n": limite, "o": decalage}
    if q:
        ou, p["q"] = " WHERE (pr.email ILIKE :q OR pr.nom_affiche ILIKE :q)", _motif(q)
    total = c.execute(text(f"SELECT count(*) FROM assistant.promoteurs pr{ou}"), p).scalar_one()
    lignes = [dict(r) for r in c.execute(text(
        "SELECT pr.id, pr.email, pr.nom_affiche, pr.actif, pr.cree_le, pr.derniere_connexion, pr.accord_version, "
        "pr.desactive_par, pr.desactive_le, "
        "(SELECT count(*) FROM assistant.conversations cv WHERE cv.promoteur_id = pr.id) AS conversations, "
        "(SELECT max(cv.mise_a_jour_le) FROM assistant.conversations cv WHERE cv.promoteur_id = pr.id) AS derniere_activite, "
        "(SELECT count(*) FROM assistant.promoteur_sessions s WHERE s.promoteur_id = pr.id AND s.expire_le > now()) "
        f"AS sessions FROM assistant.promoteurs pr{ou} ORDER BY pr.cree_le DESC LIMIT :n OFFSET :o"), p).mappings()]
    return lignes, total


def activer_promoteur(c: Connection, compte: str, promoteur_id: int, actif: bool) -> dict | None:
    """Désactiver (décision du 28/11 : désactiver, jamais supprimer d'ici) ferme aussi ses sessions ; réactivable."""
    avant = c.execute(text("SELECT id, email, actif FROM assistant.promoteurs WHERE id = :i"), {"i": promoteur_id}
                      ).mappings().first()
    if avant is None:
        return None
    if avant["actif"] != actif:
        c.execute(text("UPDATE assistant.promoteurs SET actif = :a, desactive_par = :p, desactive_le = "
                       "CASE WHEN :a THEN NULL ELSE now() END WHERE id = :i"),
                  {"a": actif, "p": None if actif else compte, "i": promoteur_id})
        if not actif:
            c.execute(text("DELETE FROM assistant.promoteur_sessions WHERE promoteur_id = :i"), {"i": promoteur_id})
        journaliser(c, compte, "reactiver" if actif else "desactiver", "promoteur", promoteur_id,
                    avant={"actif": avant["actif"]}, apres={"actif": actif})
    return dict(c.execute(text("SELECT id, email, actif, desactive_par, desactive_le FROM assistant.promoteurs "
                               "WHERE id = :i"), {"i": promoteur_id}).mappings().first())


def visiteurs_admin(c: Connection, limite: int, decalage: int, jours: float) -> tuple[list[dict], int]:
    total = c.execute(text("SELECT count(*) FROM assistant.visiteurs")).scalar_one()
    lignes = [dict(r) for r in c.execute(text(
        "SELECT v.id, v.cree_le, v.vu_le, v.promoteur_id, pr.email AS promoteur_email, "
        "(SELECT count(*) FROM assistant.conversations cv WHERE cv.visiteur_id = v.id AND cv.promoteur_id IS NULL) "
        "AS conversations, (SELECT max(cv.mise_a_jour_le) FROM assistant.conversations cv WHERE cv.visiteur_id = v.id "
        "AND cv.promoteur_id IS NULL) AS derniere_activite, "
        "(SELECT max(cv.mise_a_jour_le) FROM assistant.conversations cv WHERE cv.visiteur_id = v.id "
        "AND cv.promoteur_id IS NULL) + make_interval(secs => :s) AS effacement_le "
        "FROM assistant.visiteurs v LEFT JOIN assistant.promoteurs pr ON pr.id = v.promoteur_id "
        "ORDER BY v.vu_le DESC LIMIT :n OFFSET :o"), {"n": limite, "o": decalage, "s": jours * 86400}).mappings()]
    return lignes, total


# ---------- paramètres ----------

def parametres(c: Connection) -> dict[str, dict]:
    return {r["cle"]: dict(r) for r in c.execute(text(
        "SELECT cle, valeur, modifie_par, modifie_le FROM assistant.parametres LIMIT 50")).mappings()}


def ecrire_parametres(c: Connection, compte: str, valeurs: dict[str, str]) -> None:
    avant = {k: v["valeur"] for k, v in parametres(c).items() if k in valeurs}
    for cle, valeur in valeurs.items():
        c.execute(text("INSERT INTO assistant.parametres (cle, valeur, modifie_par) VALUES (:k, :v, :p) "
                       "ON CONFLICT (cle) DO UPDATE SET valeur = EXCLUDED.valeur, modifie_par = EXCLUDED.modifie_par, "
                       "modifie_le = now()"), {"k": cle, "v": valeur, "p": compte})
    journaliser(c, compte, "modifier", "parametre", ",".join(sorted(valeurs)), avant=avant, apres=valeurs)


# ---------- tableau de bord et journal ----------

# ---------- tableau de bord métier (lectures ; calcul dans app.admin.analytique) ----------

LIMITE_APPELS = 20_000


def appels_outils(c: Connection, depuis, jusqua, outils: list[str]) -> list[dict]:
    """Appels d'outils (nom et arguments) de [depuis, jusqu'à[, du plus ancien au plus récent (les plus récents si la
    limite est atteinte). Ni texte de message ni identité."""
    rows = c.execute(text(
        "SELECT m.conversation_id::text AS conversation, m.cree_le, o.value->>'outil' AS outil, "
        "o.value->'arguments' AS arguments FROM assistant.conversation_messages m "
        "CROSS JOIN LATERAL jsonb_array_elements(m.outils) AS o "
        "WHERE m.cree_le >= :d AND m.cree_le < :f AND o.value->>'outil' = ANY(CAST(:outils AS text[])) "
        "ORDER BY m.id DESC LIMIT :n"),
        {"d": depuis, "f": jusqua, "outils": outils, "n": LIMITE_APPELS}).mappings().all()
    return [dict(r) for r in reversed(rows)]


def demandes_pour_tableau(c: Connection, depuis, jusqua) -> list[dict]:
    """Formulaires envoyés : date, service et lots visés seulement (jamais les valeurs ni le contact)."""
    return [dict(r) for r in c.execute(text(
        "SELECT d.envoyee_le, d.lot_ids, s.code AS service FROM assistant.demandes d "
        "JOIN assistant.parcours p ON p.id = d.parcours_id JOIN assistant.services s ON s.id = p.service_id "
        "WHERE d.envoyee_le >= :d AND d.envoyee_le < :f ORDER BY d.id DESC LIMIT 10000"),
        {"d": depuis, "f": jusqua}).mappings()]


def services_pour_tableau(c: Connection) -> list[dict]:
    return [dict(r) for r in c.execute(text(
        "SELECT code, nom FROM assistant.services WHERE actif ORDER BY ordre, code LIMIT 50")).mappings()]


def premiere_donnee(c: Connection):
    """Plus ancienne conversation ou demande conservée (None : aucune)."""
    return c.execute(text("SELECT least((SELECT min(cree_le) FROM assistant.conversations), "
                          "(SELECT min(envoyee_le) FROM assistant.demandes))")).scalar_one()


# Usage simulé (migration 0024) : tables à part, lues par le tableau de bord seulement.

def appels_simules(c: Connection, depuis, jusqua, outils: list[str]) -> list[dict]:
    rows = c.execute(text(
        "SELECT conversation::text AS conversation, cree_le, outil, arguments FROM assistant.simulation_appels "
        "WHERE cree_le >= :d AND cree_le < :f AND outil = ANY(CAST(:outils AS text[])) "
        "ORDER BY cree_le DESC, id DESC LIMIT :n"),
        {"d": depuis, "f": jusqua, "outils": outils, "n": LIMITE_APPELS}).mappings().all()
    return [dict(r) for r in reversed(rows)]


def formulaires_simules(c: Connection, depuis, jusqua) -> list[dict]:
    return [dict(r) for r in c.execute(text(
        "SELECT envoyee_le, lot_ids, service FROM assistant.simulation_formulaires "
        "WHERE envoyee_le >= :d AND envoyee_le < :f ORDER BY id DESC LIMIT 10000"),
        {"d": depuis, "f": jusqua}).mappings()]


def simulation_bilan(c: Connection) -> dict:
    """Ce que contient l'usage simulé : conversations, formulaires, première date (None : rien de simulé)."""
    r = c.execute(text(
        "SELECT (SELECT count(DISTINCT conversation) FROM assistant.simulation_appels) AS conversations, "
        "(SELECT count(*) FROM assistant.simulation_formulaires) AS formulaires, "
        "least((SELECT min(cree_le) FROM assistant.simulation_appels), "
        "(SELECT min(envoyee_le) FROM assistant.simulation_formulaires)) AS premiere")).mappings().one()
    return dict(r)


def journal(c: Connection, limite: int, decalage: int) -> tuple[list[dict], int]:
    total = c.execute(text("SELECT count(*) FROM assistant.journal_admin")).scalar_one()
    lignes = c.execute(text("SELECT id, compte, action, objet, objet_id, avant, apres, le FROM assistant.journal_admin "
                            "ORDER BY le DESC, id DESC LIMIT :n OFFSET :o"), {"n": limite, "o": decalage}).mappings()
    return [dict(r) for r in lignes], total


# ---------- apprentissage contrôlé (migration 0020) : supervision par l'agent AFI ----------

def apprentissage_vue(c: Connection, statut: str | None, limite: int, decalage: int) -> dict:
    cond, p = ("WHERE statut = :s", {"s": statut}) if statut else ("", {})
    total = c.execute(text(f"SELECT count(*) FROM assistant.apprentissage_candidats {cond}"), p).scalar_one()
    candidats = [dict(r) for r in c.execute(text(
        "SELECT id, type, expression, cible, preuves, controles, statut, raison, qdrant_point, cree_le, decide_le, "
        f"decide_par FROM assistant.apprentissage_candidats {cond} ORDER BY COALESCE(decide_le, cree_le) DESC, id DESC "
        "LIMIT :n OFFSET :o"), p | {"n": limite, "o": decalage}).mappings()]
    journal = [dict(r) for r in c.execute(text(
        "SELECT j.id, j.candidat_id, j.action, j.raison, j.par, j.le, k.type, k.expression, k.cible "
        "FROM assistant.apprentissage_journal j JOIN assistant.apprentissage_candidats k ON k.id = j.candidat_id "
        "ORDER BY j.id DESC LIMIT 50")).mappings()]
    comptes = {r[0]: r[1] for r in c.execute(text(
        "SELECT statut, count(*) FROM assistant.apprentissage_candidats GROUP BY statut LIMIT 10"))}
    parametres = [dict(r) for r in c.execute(text(
        "SELECT cle, valeur, description, modifie_par, modifie_le FROM assistant.apprentissage_parametres "
        "ORDER BY cle LIMIT 20")).mappings()]
    avis = [dict(r) for r in c.execute(text(
        "SELECT a.message_id, a.conversation_id, a.raison, a.commentaire, a.modifie_le, "
        "(SELECT u.texte FROM assistant.conversation_messages u WHERE u.conversation_id = a.conversation_id "
        " AND u.id < a.message_id AND u.role = 'utilisateur' ORDER BY u.id DESC LIMIT 1) AS question "
        "FROM assistant.avis_reponses a WHERE a.valeur = -1 ORDER BY a.modifie_le DESC LIMIT 20")).mappings()]
    signaux = {r[0]: r[1] for r in c.execute(text(
        "SELECT type, count(*) FROM assistant.apprentissage_signaux WHERE cree_le > now() - interval '30 days' "
        "GROUP BY type LIMIT 10"))}
    return {"candidats": candidats, "total": total, "comptes": comptes, "journal": journal, "parametres": parametres,
            "avis_negatifs": avis, "signaux_30j": signaux}


def modifier_parametre_apprentissage(c: Connection, compte: str, cle: str, valeur: float) -> dict | None:
    avant = c.execute(text("SELECT valeur FROM assistant.apprentissage_parametres WHERE cle = :k"), {"k": cle}).scalar()
    if avant is None:
        return None
    c.execute(text("UPDATE assistant.apprentissage_parametres SET valeur = :v, modifie_par = :p, modifie_le = now() "
                   "WHERE cle = :k"), {"v": valeur, "p": compte, "k": cle})
    journaliser(c, compte, "modifier", "parametre_apprentissage", cle, {"valeur": float(avant)}, {"valeur": valeur})
    return {"cle": cle, "valeur": valeur}


# ---------- relevés de la carte publique des lots (migration 0023) ----------

_COLONNES_RELEVE = ("id, source_url, statut, demande_par, debut_le, fin_le, robots_txt, zones, lots, "
                    "zones_sans_geometrie, bilan, erreur, applique_le, applique_par")


def releves_carte(c: Connection, limite: int = 20) -> list[dict]:
    return [dict(r) for r in c.execute(text(
        f"SELECT {_COLONNES_RELEVE} FROM assistant.releves_carte ORDER BY id DESC LIMIT :n"),
        {"n": min(limite, 50)}).mappings()]


def releve_carte(c: Connection, releve_id: int) -> dict | None:
    r = c.execute(text(f"SELECT {_COLONNES_RELEVE} FROM assistant.releves_carte WHERE id = :i LIMIT 1"),
                  {"i": releve_id}).mappings().first()
    return dict(r) if r else None


def carte_appliquee_id(c: Connection) -> int | None:
    return c.execute(text("SELECT id FROM assistant.carte_appliquee LIMIT 1")).scalar()


def lots_du_releve(c: Connection, releve_id: int) -> tuple[dict[int, dict], dict[int, dict]]:
    """(lots, zones) d'un relevé, au format de app.sources.carte_afi."""
    lots = {r["lot_id"]: {k: r[k] for k in ("zone_id", "numero", "etape", "surface_m2", "prix_dt_m2", "source")}
            for r in c.execute(text(
                "SELECT lot_id, zone_id, numero, etape, surface_m2, prix_dt_m2, source FROM assistant.carte_lots "
                "WHERE releve_id = :r ORDER BY lot_id LIMIT 100000"), {"r": releve_id}).mappings()}
    zones = {r["zone_id"]: {"nom": r["nom"], "prix_dt_m2": r["prix_dt_m2"], "nb_lots": r["nb_lots"]}
             for r in c.execute(text("SELECT zone_id, nom, prix_dt_m2, nb_lots FROM assistant.carte_zones "
                                     "WHERE releve_id = :r ORDER BY zone_id LIMIT 5000"), {"r": releve_id}).mappings()}
    return lots, zones


def appliquer_releve(c: Connection, compte: str, releve_id: int) -> dict:
    """Le relevé devient la référence des outils pour le statut et le prix (décision du 29/11)."""
    r = c.execute(text("SELECT statut, applique_le FROM assistant.releves_carte WHERE id = :i FOR UPDATE"),
                  {"i": releve_id}).mappings().first()
    if r is None:
        return {"refus": "releve_introuvable"}
    if r["statut"] != "termine":
        return {"refus": "releve_non_termine"}
    avant = carte_appliquee_id(c)
    if avant == releve_id:
        return {"refus": "deja_applique"}
    c.execute(text("UPDATE assistant.releves_carte SET applique_le = now(), applique_par = :p WHERE id = :i"),
              {"p": compte, "i": releve_id})
    journaliser(c, compte, "appliquer_releve_carte", "releve_carte", releve_id, avant={"applique": avant},
                apres={"applique": releve_id})
    return {"applique": releve_id, "avant": avant}


def retirer_releve(c: Connection, compte: str) -> dict:
    """Plus aucun relevé appliqué : les outils reviennent au dump (les relevés restent pour l'historique)."""
    avant = carte_appliquee_id(c)
    if avant is None:
        return {"refus": "aucun_releve_applique"}
    c.execute(text("UPDATE assistant.releves_carte SET applique_le = NULL, applique_par = NULL "
                   "WHERE applique_le IS NOT NULL"))
    journaliser(c, compte, "retirer_releve_carte", "releve_carte", avant, avant={"applique": avant},
                apres={"applique": None})
    return {"applique": None, "avant": avant}
