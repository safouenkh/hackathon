"""Paramètres choisis par l'admin (assistant.parametres), appliqués par-dessus le .env.

Le moteur du LLM (ollama local ou gemini) et les modèles se changent depuis la page admin, sans modifier le
code ni redémarrer. Base indisponible ou table absente : le .env s'applique tel quel (jamais bloquant).
"""
from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

log = logging.getLogger(__name__)
CLES = ("llm_moteur", "ollama_model", "gemini_model")


def lire(conn=None) -> dict[str, str]:
    from app.db import get_engine

    try:
        if conn is not None:
            lignes = conn.execute(text("SELECT cle, valeur FROM assistant.parametres LIMIT 50")).all()
        else:
            with get_engine().connect() as c:
                lignes = c.execute(text("SELECT cle, valeur FROM assistant.parametres LIMIT 50")).all()
    except SQLAlchemyError as exc:
        log.warning("paramètres admin illisibles (%s) : .env appliqué", type(exc).__name__)
        return {}
    return {k: v for k, v in lignes if k in CLES}


def effectifs(settings, conn=None):
    """Réglages du .env, remplacés par ceux que l'admin a enregistrés."""
    valeurs = lire(conn)
    return settings.model_copy(update=valeurs) if valeurs else settings
