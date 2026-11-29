"""Comptes promoteurs, visiteurs et conversations de la bulle Dalila (compte `assistant_ecriture`).

SQL paramétré, LIMIT partout. Un jeton (session ou visiteur) n'est jamais en base : seulement son empreinte SHA-256.
Une conversation n'est lue, écrite ou supprimée que par son propriétaire (promoteur connecté ou visiteur).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Connection, text

TITRE_MAX = 120


class EmailDejaPris(Exception):
    pass


# ---------- promoteurs et sessions ----------

def promoteur_par_email(c: Connection, email: str) -> dict | None:
    r = c.execute(text("SELECT id, email, nom_affiche, mot_de_passe, actif, accord_version FROM assistant.promoteurs "
                       "WHERE email = :e LIMIT 1"), {"e": email}).mappings().first()
    return dict(r) if r else None


def accepter_accord(c: Connection, promoteur_id: int, version: str) -> None:
    """Nouvel accord accepté dans la bulle par un compte existant (migration 0021)."""
    c.execute(text("UPDATE assistant.promoteurs SET accord_version = :v, accord_le = now() WHERE id = :p AND actif"),
              {"v": version, "p": promoteur_id})


def creer_promoteur(c: Connection, email: str, nom: str | None, empreinte: str, accord_version: str) -> int:
    if c.execute(text("SELECT 1 FROM assistant.promoteurs WHERE email = :e LIMIT 1"), {"e": email}).first():
        raise EmailDejaPris(email)
    return c.execute(text(
        "INSERT INTO assistant.promoteurs (email, nom_affiche, mot_de_passe, accord_version) "
        "VALUES (:e, :n, :m, :a) RETURNING id"), {"e": email, "n": nom, "m": empreinte, "a": accord_version}).scalar_one()


def ouvrir_session(c: Connection, promoteur_id: int, jeton_sha256: str, jours: float) -> datetime:
    expire = datetime.now(timezone.utc) + timedelta(days=jours)
    c.execute(text("INSERT INTO assistant.promoteur_sessions (jeton_sha256, promoteur_id, expire_le) "
                   "VALUES (:j, :p, :x)"), {"j": jeton_sha256, "p": promoteur_id, "x": expire})
    c.execute(text("UPDATE assistant.promoteurs SET derniere_connexion = now() WHERE id = :p"), {"p": promoteur_id})
    c.execute(text("DELETE FROM assistant.promoteur_sessions WHERE promoteur_id = :p AND expire_le < now()"),
              {"p": promoteur_id})
    return expire


def session_valide(c: Connection, jeton_sha256: str) -> dict | None:
    r = c.execute(text(
        "SELECT p.id, p.email, p.nom_affiche, p.accord_version FROM assistant.promoteur_sessions s "
        "JOIN assistant.promoteurs p ON p.id = s.promoteur_id "
        "WHERE s.jeton_sha256 = :j AND s.expire_le > now() AND p.actif LIMIT 1"), {"j": jeton_sha256}).mappings().first()
    return dict(r) if r else None


def fermer_session(c: Connection, jeton_sha256: str) -> None:
    c.execute(text("DELETE FROM assistant.promoteur_sessions WHERE jeton_sha256 = :j"), {"j": jeton_sha256})


# ---------- visiteurs ----------

def visiteur(c: Connection, jeton_sha256: str, creer: bool) -> int | None:
    """Identifiant du visiteur de ce cookie (créé si demandé) ; sa date de passage est mise à jour."""
    vid = c.execute(text("UPDATE assistant.visiteurs SET vu_le = now() WHERE jeton_sha256 = :j RETURNING id"),
                    {"j": jeton_sha256}).scalar()
    if vid is None and creer:
        vid = c.execute(text("INSERT INTO assistant.visiteurs (jeton_sha256) VALUES (:j) RETURNING id"),
                        {"j": jeton_sha256}).scalar_one()
    return vid


def rattacher(c: Connection, visiteur_id: int, promoteur_id: int) -> int:
    """Après connexion sur ce navigateur : les conversations du visiteur passent à son compte (gardées
    jusqu'à ce qu'il les supprime). Renvoie leur nombre."""
    c.execute(text("UPDATE assistant.visiteurs SET promoteur_id = :p WHERE id = :v"), {"p": promoteur_id, "v": visiteur_id})
    return c.execute(text("UPDATE assistant.conversations SET promoteur_id = :p WHERE visiteur_id = :v "
                          "AND promoteur_id IS NULL"), {"p": promoteur_id, "v": visiteur_id}).rowcount


# ---------- conversations ----------

def _proprietaire(promoteur_id: int | None, visiteur_id: int | None) -> tuple[str, dict]:
    """Condition SQL : la conversation appartient au promoteur connecté, sinon au visiteur (jamais d'un autre)."""
    if promoteur_id is not None:
        return "c.promoteur_id = :p", {"p": promoteur_id}
    if visiteur_id is not None:
        return "c.visiteur_id = :v AND c.promoteur_id IS NULL", {"v": visiteur_id}
    return "false", {}


def conversations(c: Connection, promoteur_id: int | None, visiteur_id: int | None, limite: int = 50) -> list[dict]:
    cond, p = _proprietaire(promoteur_id, visiteur_id)
    return [dict(r) for r in c.execute(text(
        "SELECT c.id, c.titre, c.langue, c.cree_le, c.mise_a_jour_le, "
        "(SELECT count(*) FROM assistant.conversation_messages m WHERE m.conversation_id = c.id) AS messages "
        f"FROM assistant.conversations c WHERE {cond} ORDER BY c.mise_a_jour_le DESC LIMIT :n"),
        p | {"n": limite}).mappings()]


def conversation(c: Connection, conversation_id: str, promoteur_id: int | None, visiteur_id: int | None) -> dict | None:
    cond, p = _proprietaire(promoteur_id, visiteur_id)
    r = c.execute(text(f"SELECT c.id, c.titre, c.langue, c.cree_le, c.mise_a_jour_le FROM assistant.conversations c "
                       f"WHERE c.id = CAST(:i AS uuid) AND {cond} LIMIT 1"), p | {"i": conversation_id}).mappings().first()
    return dict(r) if r else None


def messages(c: Connection, conversation_id: str, limite: int = 200) -> list[dict]:
    """Les `limite` DERNIERS messages, dans l'ordre (avant le 29/11 : les premiers, la fin d'une longue conversation
    manquait à l'affichage et à la reprise)."""
    return [dict(r) for r in c.execute(text(
        "SELECT * FROM (SELECT m.id, m.role, m.texte, m.langue, m.donnees_masquees, m.sources, m.a_confirmer, "
        "m.controle_ok, m.cree_le, a.valeur AS avis, a.raison AS avis_raison, a.commentaire AS avis_commentaire "
        "FROM assistant.conversation_messages m LEFT JOIN assistant.avis_reponses a ON a.message_id = m.id "
        "WHERE m.conversation_id = CAST(:i AS uuid) ORDER BY m.id DESC LIMIT :n) d ORDER BY id"),
        {"i": conversation_id, "n": limite}).mappings()]


# ---------- mémoire du promoteur (cahier F03, cas 10) ----------

def conversations_recentes(c: Connection, promoteur_id: int, exclue: str | None, limite: int = 3) -> list[dict]:
    """Dernières conversations du promoteur qui ont des messages, sauf `exclue` (la conversation en cours)."""
    return [dict(r) for r in c.execute(text(
        "SELECT c.id::text AS id, c.titre, c.mise_a_jour_le FROM assistant.conversations c "
        "WHERE c.promoteur_id = :p AND (CAST(:x AS uuid) IS NULL OR c.id <> CAST(:x AS uuid)) "
        "AND EXISTS (SELECT 1 FROM assistant.conversation_messages m WHERE m.conversation_id = c.id) "
        "ORDER BY c.mise_a_jour_le DESC LIMIT :n"), {"p": promoteur_id, "x": exclue, "n": limite}).mappings()]


def messages_de_l_investisseur(c: Connection, conversation_ids: list[str], limite: int = 300) -> list[dict]:
    """Messages de l'investisseur (texte déjà masqué) et outils appelés pour eux, dans l'ordre ; jamais une réponse
    de Dalila (elle peut contenir des prix et des statuts datés)."""
    if not conversation_ids:
        return []
    return [dict(r) for r in c.execute(text(
        "SELECT m.conversation_id::text AS conversation_id, m.texte, m.outils FROM assistant.conversation_messages m "
        "WHERE m.conversation_id = ANY(CAST(:i AS uuid[])) AND m.role = 'utilisateur' ORDER BY m.id LIMIT :n"),
        {"i": conversation_ids, "n": limite}).mappings()]


def creer_conversation(c: Connection, promoteur_id: int | None, visiteur_id: int | None) -> str:
    return str(c.execute(text("INSERT INTO assistant.conversations (promoteur_id, visiteur_id) VALUES (:p, :v) "
                              "RETURNING id"), {"p": promoteur_id, "v": visiteur_id}).scalar_one())


def ajouter_echange(c: Connection, conversation_id: str, question: dict[str, Any], reponse: dict[str, Any]) -> tuple[int, int]:
    """La question (déjà masquée) et la réponse de Dalila, dans la même transaction ; leurs identifiants."""
    ids = []
    for m in (question, reponse):
        ids.append(c.execute(text(
            "INSERT INTO assistant.conversation_messages (conversation_id, role, texte, langue, donnees_masquees, "
            "outils, sources, a_confirmer, controle_ok, duree_ms, modele) VALUES (CAST(:i AS uuid), :r, :t, :l, "
            "CAST(:dm AS text[]), CAST(:o AS jsonb), CAST(:s AS jsonb), CAST(:a AS jsonb), :ok, :d, :mo) RETURNING id"),
            {"i": conversation_id, "r": m["role"], "t": m["texte"][:20000], "l": m.get("langue"),
             "dm": list(m.get("donnees_masquees") or []),
             "o": json.dumps(m.get("outils") or [], ensure_ascii=False, default=str),
             "s": json.dumps(m.get("sources") or [], ensure_ascii=False, default=str),
             "a": json.dumps(m.get("a_confirmer") or [], ensure_ascii=False, default=str),
             "ok": m.get("controle_ok"), "d": m.get("duree_ms"), "mo": m.get("modele")}).scalar_one())
    c.execute(text("UPDATE assistant.conversations SET mise_a_jour_le = now(), "
                   "titre = COALESCE(titre, left(:t, :n)), langue = COALESCE(:l, langue) WHERE id = CAST(:i AS uuid)"),
              {"i": conversation_id, "t": " ".join(question["texte"].split()), "n": TITRE_MAX,
               "l": question.get("langue")})
    return ids[0], ids[1]


# ---------- avis et signaux d'apprentissage (migrations 0019, 0020) ----------

def personne(promoteur_id: int | None, visiteur_id: int | None) -> str:
    """Clé de la personne pour compter les personnes distinctes (« p:12 » ou « v:34 »)."""
    return f"p:{promoteur_id}" if promoteur_id is not None else f"v:{visiteur_id}"


def ajouter_signaux(c: Connection, conversation_id: str, message_id: int, qui: str, signaux: list[dict]) -> None:
    for s in signaux[:10]:
        c.execute(text(
            "INSERT INTO assistant.apprentissage_signaux (message_id, conversation_id, personne, type, expression, detail) "
            "VALUES (:m, CAST(:i AS uuid), :p, :t, :e, CAST(:d AS jsonb))"),
            {"m": message_id, "i": conversation_id, "p": qui, "t": s["type"], "e": s["expression"],
             "d": json.dumps(s.get("detail") or {}, ensure_ascii=False)})


def question_avant(c: Connection, conversation_id: str, message_id: int) -> str | None:
    """Message de l'investisseur juste avant une réponse de Dalila (ce qu'il avait demandé)."""
    return c.execute(text(
        "SELECT texte FROM assistant.conversation_messages WHERE conversation_id = CAST(:i AS uuid) AND id < :m "
        "AND role = 'utilisateur' ORDER BY id DESC LIMIT 1"), {"i": conversation_id, "m": message_id}).scalar()


def est_reponse(c: Connection, conversation_id: str, message_id: int) -> bool:
    return c.execute(text("SELECT 1 FROM assistant.conversation_messages WHERE id = :m AND role = 'dalila' "
                          "AND conversation_id = CAST(:i AS uuid) LIMIT 1"), {"m": message_id, "i": conversation_id}).first() is not None


def donner_avis(c: Connection, conversation_id: str, message_id: int, valeur: int, raison: str | None,
                commentaire: str | None, masquees: list[str]) -> None:
    """Un avis par réponse : créé ou remplacé (la base refuse un message qui n'est pas une réponse de Dalila)."""
    c.execute(text(
        "INSERT INTO assistant.avis_reponses (message_id, conversation_id, valeur, raison, commentaire, donnees_masquees) "
        "VALUES (:m, CAST(:i AS uuid), :v, :r, :co, CAST(:dm AS text[])) ON CONFLICT (message_id) DO UPDATE SET "
        "valeur = EXCLUDED.valeur, raison = EXCLUDED.raison, commentaire = EXCLUDED.commentaire, "
        "donnees_masquees = EXCLUDED.donnees_masquees, modifie_le = now()"),
        {"m": message_id, "i": conversation_id, "v": valeur, "r": raison, "co": commentaire, "dm": masquees})


def retirer_avis(c: Connection, conversation_id: str, message_id: int) -> int:
    return c.execute(text("DELETE FROM assistant.avis_reponses WHERE message_id = :m AND conversation_id = CAST(:i AS uuid)"),
                     {"m": message_id, "i": conversation_id}).rowcount


def supprimer_conversation(c: Connection, conversation_id: str, promoteur_id: int | None,
                           visiteur_id: int | None) -> bool:
    cond, p = _proprietaire(promoteur_id, visiteur_id)
    return c.execute(text(f"DELETE FROM assistant.conversations c WHERE c.id = CAST(:i AS uuid) AND {cond}"),
                     p | {"i": conversation_id}).rowcount == 1


def mes_demandes(c: Connection, promoteur_id: int, limite: int = 50) -> list[dict]:
    """Demandes envoyées par ce promoteur (migration 0016) : liste sans contenu ni contact."""
    return [dict(r) for r in c.execute(text(
        "SELECT reference, parcours_id, langue, cardinality(lot_ids) AS lots, envoyee_le, consultee_le "
        "FROM assistant.demandes WHERE promoteur_id = :p ORDER BY envoyee_le DESC, id DESC LIMIT :n"),
        {"p": promoteur_id, "n": limite}).mappings()]


def purger(c: Connection, jours_visiteurs: float) -> dict[str, int]:
    """Conservation décidée le 28/11 : conversations de visiteurs (sans compte) supprimées après `jours_visiteurs`
    jours sans message ; visiteurs sans conversation et inactifs depuis aussi longtemps, supprimés.
    Les conversations des promoteurs restent jusqu'à ce qu'ils les suppriment."""
    limite = datetime.now(timezone.utc) - timedelta(days=jours_visiteurs)
    conv = c.execute(text("DELETE FROM assistant.conversations WHERE promoteur_id IS NULL AND mise_a_jour_le < :l"),
                     {"l": limite}).rowcount
    vis = c.execute(text("DELETE FROM assistant.visiteurs v WHERE v.vu_le < :l AND NOT EXISTS (SELECT 1 FROM "
                         "assistant.conversations c WHERE c.visiteur_id = v.id)"), {"l": limite}).rowcount
    ses = c.execute(text("DELETE FROM assistant.promoteur_sessions WHERE expire_le < now()")).rowcount
    return {"conversations": conv, "visiteurs": vis, "sessions": ses}
