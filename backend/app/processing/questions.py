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
    return bool(lire_reponses_carte(message, codes))


def lire_reponses_carte(message: str, codes: set[str] | None) -> dict[str, str]:
    """Réponses d'un message de carte ({code: valeur}) ; vide si une ligne n'a pas la forme « • code : valeur » ou
    (codes donnés) ne vise pas une question de la carte. codes=None : tout code de la bonne forme."""
    lignes = [l for l in (message or "").splitlines() if l.strip()]
    if not lignes or codes is not None and not codes:
        return {}
    lues = {}
    for l in lignes:
        m = _LIGNE_REPONSE.match(l)
        code = m.group(1).strip().replace(" ", "_") if m else None
        if code is None or codes is not None and code not in codes:
            return {}
        lues[code] = l.split(":", 1)[1].strip()
    return lues


_PHRASE = re.compile(r"[^.!?؟\n]*[?؟]")
_SEPARATEUR = re.compile(r",|،|;|\b(?:and|or|et|ou|und|oder|ve|veya|w|wala)\b|\sو\s", re.I)


def demande_plusieurs_infos(texte: str) -> bool:
    """Vrai si un texte demande plusieurs informations à l'investisseur (au moins 2 phrases interrogatives, ou une
    question qui énumère au moins 3 éléments) : elles devraient être posées par une carte.
    Cas réel du 29/11 : « could you please tell me … your planned activity, the estimated budget, the desired surface
    area, and the governorate …? » écrit sans carte. Une question simple (« Comment puis-je vous aider ? ») passe."""
    questions = [q for q in _PHRASE.findall(CARTE_RE.sub("", texte or "")) if len(q.strip()) > 3]
    if len(questions) >= 2:
        return True
    return any(len(_SEPARATEUR.findall(q)) >= 3 for q in questions)


def codes_de_carte(texte: str) -> list[str]:
    """Codes des questions d'une carte écrite dans un texte de Dalila (balises [[QUESTION:code|…]])."""
    return [b[len("[[QUESTION:"):].split("|", 1)[0] for b in CARTE_RE.findall(texte or "")]
