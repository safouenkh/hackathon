"""Chaîne d'apprentissage : détecter -> proposer -> contrôler -> publier ou rejeter, tout journalisé.

Lancée en arrière-plan après un message ou un avis de la bulle, au plus une fois par `apprentissage_periode_s`
(une seule à la fois), ou à la demande depuis l'admin. Aucun appel à un modèle de langage : le coût est celui des
requêtes SQL, de l'encodeur BGE-M3 déjà chargé pour la recherche, et de Qdrant. Rôle de base : assistant_gestion.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict

log = logging.getLogger(__name__)
_verrou = threading.Lock()
_etat = {"dernier": 0.0, "en_cours": False, "rapport": None}


def _qdrant():
    from app.config import get_settings
    from app.semantique import passages
    return passages.client_qdrant(), passages.encodeur(), get_settings().qdrant_collection_passages


def chercheur_de_passage(qdrant, documents: list[int]):
    """question -> (passage_id, document_id, cosinus) du passage officiel le plus proche, ou None sous le seuil."""
    from app.apprentissage.regles import regles
    from app.semantique import passages

    client, enc, collection = qdrant
    minimum = float(regles()["connaissance_similarite_min"])

    def chercher(question: str):
        trouves = passages.plus_proches_dense(client, enc, question, collection=collection, document_ids=documents,
                                              limite=1)
        if not trouves or trouves[0].score < minimum:
            return None
        pid = trouves[0].passage_id
        point = client.retrieve(collection, ids=[pid], with_payload=["document_id"])
        return pid, int(point[0].payload["document_id"]) if point else None, trouves[0].score
    return chercher


def executer(moteur=None, qdrant=None, encodeur=None, connaissances: bool = True) -> dict:
    """Une passe complète. Renvoie un rapport (comptes) ; tout est écrit dans une transaction.
    connaissances=False : vocabulaire seulement (ni encodeur ni Qdrant)."""
    from app.apprentissage import detecteur, generateur, publication, validateur
    from app.apprentissage.regles import parametres, regles
    from app.db import get_engine_gestion
    from app.repositories import documents as repo_docs

    moteur = moteur or get_engine_gestion()
    rapport = {"debut": time.time(), "publies": 0, "rejetes": 0, "proposes": 0, "erreurs": []}
    with moteur.begin() as c:
        p = parametres(c)
        q, enc = None, None
        if connaissances:
            try:
                q = qdrant or _qdrant()
                enc = encodeur or q[1]
            except Exception as exc:               # sans Qdrant : seuls les synonymes avancent
                q, enc = None, encodeur
                rapport["erreurs"].append(f"qdrant : {type(exc).__name__}")
        d = detecteur.detecter(c, p, encoder=enc, seuil_groupe=float(regles()["groupement_similarite_min"]))
        chercher = chercheur_de_passage(q, repo_docs.documents_des_outils(c, ["avantages", "connaissances_afi"])) \
            if q is not None else None
        rapport["proposes"] = len(generateur.generer(c, d, p, chercher))
        rapport |= {"signaux": d.signaux, "groupes_vocabulaire": len(d.vocabulaire), "groupes_besoins": len(d.besoins),
                    "alertes": [asdict(a) | {"taux": round(a.taux, 3)} for a in d.alertes]}
        for cand in validateur.candidats_proposes(c):
            r = validateur.valider(c, cand, p)
            if not r.ok:
                publication.rejeter(c, cand, r.raison, r.controles)
                rapport["rejetes"] += 1
                continue
            try:
                with c.begin_nested():
                    publication.publier(c, cand, r.controles, qdrant=q)
                rapport["publies"] += 1
            except Exception as exc:               # ex. libellé déjà actif, Qdrant indisponible : rejet motivé
                publication.rejeter(c, cand, f"publication impossible : {type(exc).__name__}", r.controles)
                rapport["rejetes"] += 1
    rapport["duree_s"] = round(time.time() - rapport.pop("debut"), 2)
    return rapport


def etat() -> dict:
    return {"en_cours": _etat["en_cours"], "dernier": _etat["dernier"], "rapport": _etat["rapport"]}


def lancer_si_du(force: bool = False) -> bool:
    """Lance une passe en arrière-plan si la période est écoulée (ou `force`) et si aucune ne tourne."""
    from app.config import get_settings

    s = get_settings()
    if not s.apprentissage_auto and not force:
        return False
    with _verrou:
        if _etat["en_cours"] or (not force and time.time() - _etat["dernier"] < s.apprentissage_periode_s):
            return False
        _etat["en_cours"], _etat["dernier"] = True, time.time()

    def tourner():
        try:
            _etat["rapport"] = executer()
            log.info("apprentissage : %s", _etat["rapport"])
        except Exception as exc:
            _etat["rapport"] = {"erreurs": [type(exc).__name__]}
            log.warning("apprentissage : passe échouée (%s)", type(exc).__name__)
        finally:
            _etat["en_cours"] = False
    threading.Thread(target=tourner, name="apprentissage", daemon=True).start()
    return True
