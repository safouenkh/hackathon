"""Fiche promoteur d'une conversation, estimée par l'IA (demande du 29/11, migration 0018).

- Générée seulement quand l'admin la demande (bouton), jamais automatiquement : un appel au modèle par clic, gardé
  en base ; la fiche dit combien de messages elle a lus (elle n'est plus à jour quand la conversation a grandi).
- Le modèle lit les textes déjà enregistrés (données personnelles déjà masquées) et rend un JSON contrôlé.
- Tout est une ESTIMATION, affichée comme telle. Une « question sans réponse » n'est gardée que si elle figure
  vraiment dans un message de la personne (le modèle ne peut pas en inventer).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

MAX_MESSAGES = 60
MAX_CARACTERES = 1500          # par message envoyé au modèle (borne le coût)
DELAI_S = 30.0

CONSIGNE = """Tu prépares pour un agent de l'Agence Foncière Industrielle (AFI, Tunisie) une fiche de synthèse d'une
conversation entre un investisseur et l'assistante Dalila. Réponds en français, uniquement d'après la conversation ;
si une information n'y est pas, mets « inconnu » (ou une liste vide). N'invente rien, ne devine aucun chiffre.
- resume : 2 à 4 phrases neutres sur ce que la personne cherche et ce que Dalila lui a donné.
- besoin : son besoin principal, en une phrase.
- secteur : le secteur d'activité dit par la personne (ou « inconnu »).
- stade : stade du projet d'après ses mots (idee, etude, financement, pret, extension, inconnu).
- sentiment : impression générale de la personne (satisfait, neutre, hesitant, mecontent, inconnu).
- questions_sans_reponse : questions de la personne auxquelles Dalila n'a pas pu répondre ; recopie chaque question
  EXACTEMENT comme la personne l'a écrite (5 au plus).
- prochaine_action : ce qu'un agent de l'AFI pourrait faire ensuite, en une phrase.
Les marques comme [téléphone masqué] sont des données retirées : ne les commente pas."""


class FicheIA(BaseModel):
    resume: str = Field(max_length=900)
    besoin: str = Field(max_length=300)
    secteur: str = Field(max_length=100)
    stade: Literal["idee", "etude", "financement", "pret", "extension", "inconnu"]
    sentiment: Literal["satisfait", "neutre", "hesitant", "mecontent", "inconnu"]
    questions_sans_reponse: list[str] = Field(default_factory=list, max_length=5)
    prochaine_action: str = Field(max_length=300)


class FicheIndisponible(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _norme(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold()
    return re.sub(r"[\s\W_]+", " ", s).strip()


def questions_attestees(questions: list[str], messages: list[dict]) -> list[str]:
    """Garde seulement les questions qui figurent dans un message de la personne (texte normalisé)."""
    textes = [_norme(m["texte"]) for m in messages if m["role"] == "utilisateur"]
    return [q for q in questions if len(_norme(q)) >= 8 and any(_norme(q) in t for t in textes)]


def transcription(messages: list[dict]) -> str:
    lignes = []
    for m in messages[-MAX_MESSAGES:]:
        qui = "Investisseur" if m["role"] == "utilisateur" else "Dalila"
        lignes.append(f"{qui} : {m['texte'][:MAX_CARACTERES]}")
    return "\n\n".join(lignes)


def generer(messages: list[dict], client, modeles: list[str]) -> tuple[dict, str]:
    """(fiche, modèle utilisé). `client` : google.genai.Client (ou un faux pour les tests)."""
    from google.genai import types

    if not any(m["role"] == "utilisateur" for m in messages):
        raise FicheIndisponible("conversation_vide")
    config = types.GenerateContentConfig(
        system_instruction=CONSIGNE, temperature=0.1, response_mime_type="application/json",
        response_json_schema=FicheIA.model_json_schema(),
        http_options=types.HttpOptions(timeout=int(DELAI_S * 1000)))
    derniere = None
    for modele in modeles:
        try:
            rep = client.models.generate_content(model=modele, contents=transcription(messages), config=config)
        except Exception as exc:              # surcharge, quota, délai : modèle suivant
            derniere = exc
            continue
        try:
            fiche = FicheIA.model_validate_json(rep.text or "")
        except ValidationError:
            raise FicheIndisponible("reponse_invalide") from None
        d = fiche.model_dump()
        d["questions_sans_reponse"] = questions_attestees(d["questions_sans_reponse"], messages)
        return d, modele
    code = getattr(derniere, "code", None) or getattr(derniere, "status_code", None)
    raise FicheIndisponible("quota_depasse" if code == 429 else "modele_indisponible")
