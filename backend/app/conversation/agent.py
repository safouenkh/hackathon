"""Agent de la bulle Dalila : l'agent du banc (outils, masquage des données personnelles, contrôle des chiffres et
des balises, délai de 35 s) appliqué à une conversation enregistrée.

Une conversation active garde son agent en mémoire (historique complet avec les résultats des outils) ; au-delà
de `MAX_EN_MEMOIRE` conversations, la plus ancienne est retirée et sera reprise depuis la base (textes des échanges
seulement). Une question à la fois par conversation.
"""
from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

from app.admin import parametres as params
from app.banc.gemini import Banc, creer_banc, moteur_pret
from app.banc.sources import points_a_confirmer, sources_du_tour
from app.config import get_settings

MAX_EN_MEMOIRE = 100
_agents: "OrderedDict[str, Banc]" = OrderedDict()
_verrou = Lock()
# Réponses techniques du banc (modèle injoignable, délai dépassé) : jamais enregistrées comme réponse de Dalila.
_TECHNIQUES = ("[modèle indisponible", "[aucune réponse", "[arrêt")


class MoteurIndisponible(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class Tour:
    reponse: str
    question_masquee: str
    donnees_masquees: tuple[str, ...]
    langue: str | None
    appels: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    a_confirmer: list[dict] = field(default_factory=list)
    controle_ok: bool | None = None
    duree_ms: int = 0
    modele: str | None = None
    technique: bool = False         # pas une réponse rédigée (erreur du modèle) : rien n'est enregistré


def vider() -> None:
    """Après un changement de moteur par l'admin : les conversations repartent avec le nouveau moteur."""
    with _verrou:
        _agents.clear()


def _reprendre(b: Banc, historique: list[dict]) -> None:
    """Historique d'une conversation reprise depuis la base : questions (masquées) et réponses, sans les outils."""
    t = b.types
    for m in historique[-40:]:
        role = "user" if m["role"] == "utilisateur" else "model"
        b.historique.append(t.Content(role=role, parts=[t.Part.from_text(text=m["texte"])]))
        b.noter(m["role"], m["texte"])          # réponses de carte réellement données (outil entretien)


def agent(conversation_id: str, historique: list[dict]) -> Banc:
    s = params.effectifs(get_settings())        # choix de l'admin (moteur, modèle) par-dessus le .env
    manque = moteur_pret(s)
    if manque:
        raise MoteurIndisponible(manque)
    with _verrou:
        if conversation_id in _agents:
            _agents.move_to_end(conversation_id)
            return _agents[conversation_id]
        b = creer_banc(s, journal=lambda _ligne: None)
        b.verrou = Lock()
        _reprendre(b, historique)
        _agents[conversation_id] = b
        while len(_agents) > MAX_EN_MEMOIRE:
            _agents.popitem(last=False)
        return b


def oublier(conversation_id: str) -> None:
    with _verrou:
        _agents.pop(conversation_id, None)


def resume_appels(appels: list[dict]) -> list[dict]:
    """Ce qui est gardé des appels d'outils : le nom et les arguments (le besoin exprimé), pas les résultats."""
    return [{"outil": a["outil"], "arguments": a.get("arguments") or {}} for a in appels][:20]


def poser(conversation_id: str, historique: list[dict], message: str) -> Tour:
    b = agent(conversation_id, historique)
    with b.verrou:
        debut = time.perf_counter()
        reponse = b.poser(message)
        duree = int((time.perf_counter() - debut) * 1000)
        appels = list(b.dernier_tour)
        technique = reponse.startswith(_TECHNIQUES)
        controle = None if technique else b.controler(b.question_masquee, reponse)
        return Tour(reponse=reponse, question_masquee=b.question_masquee, donnees_masquees=tuple(b.donnees_masquees),
                    langue=b.code_langue, appels=appels, sources=sources_du_tour(appels),
                    a_confirmer=points_a_confirmer(appels), controle_ok=None if controle is None else controle["ok"],
                    duree_ms=duree, modele=b.modele_utilise or b.modele, technique=technique)
