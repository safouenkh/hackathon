"""Module 3 — Automatic Validator : contrôles avant toute publication, sans modèle de langage.

Chaque contrôle est gardé (colonne `controles`) ; le premier qui échoue donne la raison du rejet.
Synonyme : seuils (conversations, personnes) · expression valable (longueur, mots, pas seulement des mots vides, pas
de chiffre) · rien sur un prix, une disponibilité ou une règle (mots interdits) · aucune donnée personnelle ·
ontologie (concept existant, mot pas déjà rattaché à un autre concept de la famille, pas déjà connu) ·
non-régression : phrases de regles.json rejouées avec et sans le synonyme, résultat inchangé ; l'expression
mène bien au concept visé.
Connaissance : seuils · question sans prix, disponibilité ni règle · aucune donnée personnelle · source officielle
(passage relu en base, organisme et lien connus, pas « à vérifier », document actif et lu par un outil) ·
similarité ≥ seuil.
"""
from __future__ import annotations

import re

from sqlalchemy import Connection, text

from app.apprentissage.regles import regles
from app.processing.confidentialite import masquer
from app.processing.reference import normaliser


class Resultat:
    def __init__(self) -> None:
        self.controles: dict[str, dict] = {}
        self.raison: str | None = None

    def noter(self, nom: str, ok: bool, detail: str) -> bool:
        self.controles[nom] = {"ok": ok, "detail": detail}
        if not ok and self.raison is None:
            self.raison = f"{nom} : {detail}"
        return ok

    @property
    def ok(self) -> bool:
        return self.raison is None


def _seuils(r: Resultat, preuves: dict, p: dict) -> None:
    conv, pers = int(preuves.get("conversations", 0)), int(preuves.get("personnes", 0))
    r.noter("seuils", conv >= p["conversations_min"] and pers >= p["personnes_min"],
            f"{conv} conversation(s), {pers} personne(s) ; minimum {int(p['conversations_min'])} et "
            f"{int(p['personnes_min'])}")


def _mots(texte: str) -> list[str]:
    return normaliser(texte).split()


def _interdits_et_personnel(r: Resultat, texte: str) -> None:
    mots = set(_mots(texte))
    interdits = sorted(mots & {normaliser(m) for m in regles()["mots_interdits"]})
    r.noter("prix_disponibilite_regle", not interdits,
            "aucun mot sur un prix, une disponibilité ou une règle" if not interdits
            else f"mots interdits : {', '.join(interdits)} (jamais appris d'un visiteur)")
    types = masquer(texte).types
    r.noter("donnees_personnelles", not types, "aucune" if not types else f"retirées : {', '.join(types)}")


def _resultats(phrases: list[str], famille: str) -> dict[str, object]:
    from app.apprentissage.detecteur import secteur_reconnu
    from app.processing.schemas import ServicesAfiEntree
    from app.processing.services import services_afi
    from app.semantique.ontologie import ontologie

    if famille == "service":
        return {ph: [x.service.id for x in services_afi(ServicesAfiEntree(besoin=ph)).donnees.candidats][:1]
                for ph in phrases}
    return {ph: ontologie().secteurs_du_texte(ph) for ph in phrases}


def valider_synonyme(cand: dict, p: dict) -> Resultat:
    from app.semantique.ontologie import avec_appris, essai, ontologie

    r, regl = Resultat(), regles()
    famille, code = cand["cible"].get("famille"), cand["cible"].get("code")
    expr, lib = cand["expression"], normaliser(cand["expression"])
    _seuils(r, cand["preuves"], p)
    mots = lib.split()
    vides = {normaliser(m) for m in regl["mots_vides"]}
    lo, hi = regl["synonyme_caracteres"]
    forme = (lo <= len(lib) <= hi and len(mots) <= regl["synonyme_mots_max"] and not re.search(r"\d", lib)
             and any(m not in vides and len(m) >= 4 for m in mots))
    r.noter("expression", forme, f"« {lib} » : {len(mots)} mot(s), {len(lib)} caractères"
            + ("" if forme else " — trop courte, trop longue, chiffrée ou faite de mots vides"))
    _interdits_et_personnel(r, expr)
    onto = ontologie()
    if famille == "service":
        existants = {c: s.synonymes for c, s in onto.services.items()}
    elif famille == "secteur":
        existants = dict(onto.secteurs)
    else:
        existants = {}
    if code not in existants:
        r.noter("ontologie", False, f"concept inconnu {famille}:{code} (on n'apprend jamais un nouveau concept)")
        return r
    ailleurs = sorted(c for c, syns in existants.items() if c != code and lib in syns)
    r.noter("ontologie", not ailleurs and lib not in existants[code],
            "mot nouveau pour ce concept" if not ailleurs and lib not in existants[code]
            else (f"déjà rattaché à {', '.join(ailleurs)}" if ailleurs else "déjà connu pour ce concept"))
    if not r.ok:
        return r
    phrases = regl["non_regression"]["services" if famille == "service" else "secteurs"]
    avant = _resultats(phrases, famille)
    with essai(avec_appris(onto, ((famille, code, lib),))):
        apres = _resultats(phrases, famille)
        cible = _resultats([expr], famille)[expr]
    changes = [ph for ph in phrases if avant[ph] != apres[ph]]
    r.noter("non_regression", not changes, f"{len(phrases)} phrases rejouées, aucune ne change" if not changes
            else f"{len(changes)} phrase(s) changent : {' | '.join(changes[:3])}")
    r.noter("expression_reconnue", cible == [code], f"l'expression mène à {cible or 'rien'} ; attendu {code}")
    return r


def valider_connaissance(c: Connection, cand: dict, p: dict) -> Resultat:
    from app.repositories import documents as repo_docs

    r = Resultat()
    _seuils(r, cand["preuves"], p)
    _interdits_et_personnel(r, cand["expression"])
    pid = cand["cible"].get("passage_id")
    passage = repo_docs.passages_par_ids(c, [pid]).get(pid) if pid else None
    lus = set(repo_docs.documents_des_outils(c, ["avantages", "connaissances_afi"]))
    officielle = bool(passage and passage.get("organisation") and passage.get("source_url")
                      and not passage.get("a_verifier") and passage["document_id"] in lus)
    r.noter("source_officielle", officielle,
            f"{passage['organisation']} — {passage['titre']} ({passage['source_url']})" if officielle
            else "passage introuvable, sans organisme ni lien, à vérifier, ou document plus lu par un outil")
    sim, minimum = float(cand["preuves"].get("similarite", 0)), float(regles()["connaissance_similarite_min"])
    r.noter("similarite", sim >= minimum, f"cosinus {sim:.3f} ; minimum {minimum}")
    vides = {normaliser(m) for m in regles()["mots_vides"]}
    communs = sorted({m for m in _mots(cand["expression"]) if len(m) >= 5 and m not in vides}
                     & set(_mots(passage["texte"] if passage else "")))
    r.noter("mots_communs", bool(communs), f"mots communs : {', '.join(communs[:6])}" if communs
            else "aucun mot significatif commun entre la question et le passage")
    return r


def valider(c: Connection, cand: dict, p: dict) -> Resultat:
    return valider_synonyme(cand, p) if cand["type"] == "synonyme" else valider_connaissance(c, cand, p)


def candidats_proposes(c: Connection, limite: int = 50) -> list[dict]:
    return [dict(x) for x in c.execute(text(
        "SELECT id, type, cle, expression, cible, preuves FROM assistant.apprentissage_candidats "
        "WHERE statut = 'propose' ORDER BY id LIMIT :n"), {"n": limite}).mappings()]
