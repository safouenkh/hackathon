"""Outil poser_questions : carte de questions (boutons de choix ou champs libres), demande du 29/11.

Quand l'agent a besoin de plusieurs informations avant de répondre, il les pose en une carte. La carte n'est pas
recopiée par le modèle : le code l'ajoute à la fin de sa réponse (balises [[QUESTION:...]], une par question),
toujours complète ; elle est enregistrée avec le texte (une conversation rouverte la montre encore).

Format d'une balise : [[QUESTION:code|type|libellé|choix1;choix2|unité]].
Aucune question sur l'identité (nom, CIN, téléphone…) : elle se saisit seulement sur la page du formulaire.
Les réponses reviennent dans un seul message (500 caractères au plus), une ligne par question : « • code : valeur ».
"""
from __future__ import annotations

import re

from app.processing.confidentialite import demande_identite
from app.processing.schemas import (
    Avertissement, CodeAvertissement as C, PoserQuestionsDonnees, PoserQuestionsEntree, QuestionCarte, SortieOutil,
)

CARTE_RE = re.compile(r"\[\[QUESTION:[^\]\n]*\]\]")
_LIGNE_REPONSE = re.compile(r"^\s*•\s*([a-z0-9 ]{2,30}?)\s*:\s*\S")


def poser_questions(entree: PoserQuestionsEntree, conn=None) -> SortieOutil[PoserQuestionsDonnees]:
    gardees, avert = [], []
    for q in entree.questions:
        if demande_identite(" ".join([q.code.replace("_", " "), q.libelle, *q.choix])):
            avert.append(Avertissement(code=C.question_refusee, detail=q.code))
        else:
            gardees.append(q)
    return SortieOutil(outil="poser_questions", donnees=PoserQuestionsDonnees(questions=gardees, affichees=len(gardees)),
                       provenance=[], avertissements=avert)


def _propre(s: str, *separateurs: str) -> str:
    s = " ".join((s or "").split()).replace("[", "(").replace("]", ")").replace("|", "/")
    for sep in separateurs:
        s = s.replace(sep, ",")
    return s.strip()


def carte_texte(questions: list[QuestionCarte]) -> str:
    """Balises de la carte, une par ligne, dans l'ordre des questions."""
    return "\n".join(
        f"[[QUESTION:{q.code}|{q.type}|{_propre(q.libelle)}|{';'.join(_propre(c, ';') for c in q.choix)}|"
        f"{_propre(q.unite or '')}]]" for q in questions)


def retirer_cartes(texte: str) -> str:
    """Une balise QUESTION écrite par le modèle lui-même est retirée (seul le code pose la carte)."""
    return re.sub(r"\n{3,}", "\n\n", CARTE_RE.sub("", texte or "")).strip()


def reponses_de_carte(message: str, codes: set[str]) -> bool:
    """Vrai si le message est la réponse à une carte : chaque ligne « • code : valeur » vise une question posée."""
    lignes = [l for l in (message or "").splitlines() if l.strip()]
    if not lignes or not codes:
        return False
    for l in lignes:
        m = _LIGNE_REPONSE.match(l)
        if not m or m.group(1).strip().replace(" ", "_") not in codes:
            return False
    return True
