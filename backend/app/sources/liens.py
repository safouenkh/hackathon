"""Liens des organismes (assistant.liens_organismes, migration 0012) : seules ces URL sont lues (cahier BF14).

La liste est gérée depuis l'espace admin (ajout, modification, désactivation) ; un lien désactivé n'est plus lu.
"""
from __future__ import annotations

import psycopg


def liens_actifs(conn: psycopg.Connection) -> list[dict]:
    """Liens actifs, dans l'ordre d'ajout : organisation, sujet, titre, url, lien_seul (raison ou None)."""
    lignes = conn.execute(
        "SELECT organisation, sujet, titre, url, lien_seul FROM assistant.liens_organismes WHERE actif "
        "ORDER BY id LIMIT 1000").fetchall()
    return [dict(zip(("organisation", "sujet", "titre", "url", "lien_seul"), l)) for l in lignes]
