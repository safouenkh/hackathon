"""Conservation des conversations de la bulle (décision du 28/11/2026) : visiteurs sans compte, 30 jours après
leur dernier message (CONSERVATION_VISITEURS_JOURS) ; promoteurs, jusqu'à ce qu'ils les suppriment.
La purge tourne au démarrage de l'API puis toutes les heures (et peut se lancer à la main :
`python -m scripts.purger_conversations`)."""
from __future__ import annotations

import asyncio
import logging

from app.config import get_settings

log = logging.getLogger(__name__)


def purger_maintenant() -> dict[str, int]:
    from app.db import get_engine_ecriture
    from app.repositories import conversations as repo
    with get_engine_ecriture().begin() as c:
        return repo.purger(c, get_settings().conservation_visiteurs_jours)


async def boucle(pause_s: float = 3600) -> None:
    while True:
        try:
            bilan = await asyncio.to_thread(purger_maintenant)
            if any(bilan.values()):
                log.info("conservation de la bulle : %s", bilan)
        except Exception:                     # noqa: BLE001 - la boucle ne s'arrête jamais sur une erreur
            log.exception("conservation de la bulle")
        await asyncio.sleep(pause_s)
