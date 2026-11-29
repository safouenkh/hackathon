"""Règles et seuils de l'apprentissage : fichier apprentissage/regles.json (données) et paramètres en base."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Connection, text

FICHIER = Path(__file__).resolve().parents[3] / "apprentissage" / "regles.json"
PARAMETRES = ("conversations_min", "personnes_min", "fenetre_jours", "alerte_taux_negatif", "alerte_min_notes")


@lru_cache
def regles() -> dict:
    return json.loads(FICHIER.read_text(encoding="utf-8"))


def parametres(c: Connection) -> dict[str, float]:
    """Seuils de la migration 0020 (modifiables dans l'admin) ; une clé absente est une erreur, jamais supposée."""
    lus = {r[0]: float(r[1]) for r in c.execute(text(
        "SELECT cle, valeur FROM assistant.apprentissage_parametres LIMIT 20"))}
    manque = [k for k in PARAMETRES if k not in lus]
    if manque:
        raise LookupError(f"paramètres d'apprentissage absents : {', '.join(manque)}")
    return lus
