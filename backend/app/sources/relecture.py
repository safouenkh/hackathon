"""Relecture des pages des organismes (phase 6) : état, verrou, lancement en processus séparé, relecture automatique.

Le travail lui-même (lecture, extraction, import, indexation) est fait par `scripts.relire_sources`, lancé dans un
PROCESSUS SÉPARÉ : il utilise le compte propriétaire de la base (comme les autres imports), jamais l'API ; une page
lente ou un plantage ne bloque pas le serveur. Relecture automatique : `RELECTURE_AUTO=true` relance une relecture
complète quand la dernière date de plus de `RELECTURE_JOURS` jours (vérifié toutes les heures).
"""
from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import get_settings
from app.sources.stockage import RACINE, dossier_stockage

log = logging.getLogger(__name__)
VERROU_PERIME_S = 3 * 3600          # un verrou plus vieux vient d'un passage interrompu


def chemin_etat() -> Path:
    return dossier_stockage() / "relecture.json"


def chemin_verrou() -> Path:
    return dossier_stockage() / "relecture.verrou"


def lire_etat() -> dict:
    try:
        return json.loads(chemin_etat().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def en_cours() -> bool:
    v = chemin_verrou()
    return v.exists() and time.time() - v.stat().st_mtime < VERROU_PERIME_S


def lancer(tout: bool = False, urls: list[str] | None = None, par: str = "espace admin",
           demarches: list[str] | None = None) -> bool:
    """Lance `scripts.relire_sources` en arrière-plan ; False si une relecture tourne déjà.
    `demarches` : fiches SICAD de ces démarches (au lieu des pages des organismes)."""
    if en_cours():
        return False
    args = [sys.executable, "-m", "scripts.relire_sources", "--par", par]
    if demarches:
        for u in demarches:
            args += ["--demarche", u]
    else:
        if tout:
            args.append("--tout")
        for u in urls or []:
            args += ["--url", u]
    journal = dossier_stockage() / "relecture.log"
    journal.parent.mkdir(parents=True, exist_ok=True)
    options: dict = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
    with journal.open("ab") as sortie:
        subprocess.Popen(args, cwd=RACINE, stdout=sortie, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **options)
    return True


def prochaine_automatique() -> datetime | None:
    """Date de la prochaine relecture automatique (None si elle est désactivée)."""
    s = get_settings()
    if not s.relecture_auto:
        return None
    derniere = lire_etat().get("derniere_complete")
    if not derniere:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(derniere) + timedelta(days=s.relecture_jours)


async def boucle_automatique(pause_s: float = 3600) -> None:
    while True:
        try:
            due = prochaine_automatique()
            if due is not None and due <= datetime.now(timezone.utc) and not en_cours():
                log.info("relecture automatique des pages des organismes lancée")
                lancer(tout=True, par="relecture automatique")
        except Exception:                     # noqa: BLE001 - la boucle ne s'arrête jamais sur une erreur
            log.exception("relecture automatique")
        await asyncio.sleep(pause_s)
