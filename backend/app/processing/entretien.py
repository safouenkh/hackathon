"""Outil entretien : entretien guidé de 10 questions au plus, puis lien vers l'étude imprimable (demande du 29/11).

- Les questions, leurs choix, libellés (fr, ar, en) et conditions sont en base (assistant.entretien_questions,
  migration 0017, fichier entretien/questions.json) ; le code choisit seulement : dans l'ordre de priorité, les
  questions dont la condition est remplie par les réponses déjà données, sans reposer une question déjà posée.
- Une condition qui dépend d'une réponse pas encore donnée attend la carte suivante (jamais supposée).
- Les réponses peuvent arriver par leur valeur ou leur libellé (toute langue) ; une réponse non reconnue est
  écartée (`valeur_refusee`), jamais devinée.
- La carte est posée par le code (Banc, comme poser_questions) ; l'étude est construite par app.processing.etude.
"""
from __future__ import annotations

import re
from urllib.parse import urlencode

from sqlalchemy import Connection

from app.config import get_settings
from app.processing.lots import _connexion
from app.processing.reference import GOUVERNORATS, gouv_id_depuis_nom
from app.processing.schemas import (
    Avertissement, CodeAvertissement as C, EntretienDonnees, EntretienEntree, Provenance, QuestionCarte, SortieOutil,
)
from app.repositories import assistant as repo

PAR_CARTE = 6                       # questions par carte (lisible sur un téléphone)


def _gouvernorat(brute: str) -> str | None:
    gid = gouv_id_depuis_nom(brute)
    return GOUVERNORATS.get(gid) if gid is not None else None


# Réponses libres contrôlées par une liste de référence sourcée (app.processing.reference) : nom officiel, ou refus.
# Cas réel du 29/11 : « Pêche et aquaculture » accepté comme gouvernorat.
CONTROLES = {"gouvernorat": _gouvernorat}
_PASSEE = "\x00passee"               # marque interne d'une question posée restée sans réponse
_NOMBRE = re.compile(r"^\s*(\d[\d\s  .,]*)")


def condition_remplie(cond: dict, reponses: dict) -> bool | None:
    """True / False, ou None si une réponse nécessaire manque encore."""
    if not cond:
        return True
    if "tous" in cond:
        etats = [condition_remplie(c, reponses) for c in cond["tous"]]
        return False if False in etats else (None if None in etats else True)
    if "un_de" in cond:
        etats = [condition_remplie(c, reponses) for c in cond["un_de"]]
        return True if True in etats else (None if None in etats else False)
    if cond.get("code") not in reponses:
        return None
    v = reponses[cond["code"]]
    if v == _PASSEE:                     # question posée sans réponse : condition jamais remplie
        return False
    valeurs = set(v) if isinstance(v, list) else {v}
    if "parmi" in cond:
        return bool(valeurs & set(cond["parmi"]))
    return not (valeurs <= set(cond.get("sauf", [])))


def prochaines(questions: list[dict], reponses: dict, passees: list[str], max_total: int = 10,
               par_carte: int = PAR_CARTE) -> list[dict]:
    """Questions de la prochaine carte (liste vide : l'entretien est fini)."""
    deja = set(reponses) | set(passees)
    reste = max_total - len(deja & {q["code"] for q in questions})
    if reste <= 0:
        return []
    # Une question « passée » (sans réponse) compte comme une condition non remplie.
    connues = dict(reponses) | {p: _PASSEE for p in passees if p not in reponses}
    retenues = []
    for q in sorted(questions, key=lambda q: q["priorite"]):
        if q["code"] in deja:
            continue
        etat = condition_remplie(q["condition"], connues)
        if etat is None:
            break           # question plus prioritaire en attente d'une réponse : elle passe avant les suivantes
        if etat:
            retenues.append(q)
    return retenues[:min(reste, par_carte)]


def _choix_de(q: dict, brute: str) -> str | None:
    x = brute.strip().casefold()
    for c in q["choix"]:
        if x == c["valeur"].casefold() or any(x == (l or "").strip().casefold() for l in c["libelles"].values()):
            return c["valeur"]
    return None


def normaliser(questions: list[dict], brutes: dict[str, str]) -> tuple[dict, list[str]]:
    """Réponses -> valeurs (choix multiple : liste ; nombre : chiffres seuls) ; codes refusés."""
    par_code = {q["code"]: q for q in questions}
    reponses, refusees = {}, []
    for code, brute in brutes.items():
        q = par_code.get(code)
        brute = (brute or "").strip()
        if q is None or not brute:
            refusees.append(code)
            continue
        if q["type"] == "choix":
            v = _choix_de(q, brute)
        elif q["type"] == "choix_multiple":
            vals = [_choix_de(q, x) for x in brute.split(",") if x.strip()]
            v = vals if vals and None not in vals else None
        elif q["type"] == "nombre":
            m = _NOMBRE.match(brute)
            chiffres = re.sub(r"[\s  .,]", "", m.group(1)) if m else ""
            v = chiffres if chiffres.isdigit() and len(chiffres) <= 15 else None
        else:
            v = " ".join(brute.split())[:200]
            if code in CONTROLES:
                v = CONTROLES[code](v)
        if v is None:
            refusees.append(code)
        else:
            reponses[code] = v
    return reponses, refusees


def _carte(q: dict, langue: str) -> QuestionCarte:
    lib = lambda d: d.get(langue) or d["fr"]  # noqa: E731
    return QuestionCarte(code=q["code"], libelle=lib(q["libelles"]), type=q["type"],
                         choix=[lib(c["libelles"]) for c in q["choix"]], unite=q.get("unite"))


def url_etude(reponses: dict, langue: str) -> str:
    """Lien de l'étude : seulement les réponses de l'entretien (aucune donnée d'identité n'y est demandée)."""
    params = [("langue", langue)] + [(f"r.{k}", ",".join(v) if isinstance(v, list) else v) for k, v in reponses.items()]
    return f"{get_settings().frontend_base_url.rstrip('/')}/etude?{urlencode(params)}"


def entretien(entree: EntretienEntree, conn: Connection | None = None) -> SortieOutil[EntretienDonnees]:
    with _connexion(conn) as c:
        questions = repo.questions_entretien(c)
    maximum = repo.MAX_QUESTIONS_ENTRETIEN
    reponses, refusees = normaliser(questions, entree.reponses)
    # Une réponse refusée compte comme posée (pas reposée en boucle) ; l'investisseur la précisera dans l'étude.
    passees = list(dict.fromkeys(entree.passees + [r for r in refusees if r in {q["code"] for q in questions}]))
    suite = prochaines(questions, reponses, passees, max_total=maximum)
    posees = len((set(reponses) | set(passees)) & {q["code"] for q in questions})
    termine = not suite
    return SortieOutil(
        outil="entretien",
        donnees=EntretienDonnees(questions=[_carte(q, entree.langue) for q in suite], reponses=reponses,
                                 posees=posees, maximum=maximum, termine=termine,
                                 url_etude=url_etude(reponses, entree.langue) if termine else None),
        provenance=[Provenance(type="sql", table="assistant.entretien_questions", ids=[q["code"] for q in suite])],
        avertissements=[Avertissement(code=C.valeur_refusee, detail=r) for r in refusees])
