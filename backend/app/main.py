"""Application FastAPI de Dalila (backend).

Lancement : .venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
Si le front est construit (frontend/dist, `npm run build`), il est servi sur /formulaire/... (même origine).
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.admin import router as admin_router
from app.api.demandes import router as demandes_router
from app.api.etude import router as etude_router
from app.api.outils import router as outils_router
from app.api.voix import router as voix_router
from app.config import get_settings



def _prechauffer_recherche() -> None:
    """Charge le modèle de recherche avant la première question ; en cas d'échec, il sera chargé à la demande."""
    try:
        from app.semantique.passages import encodeur
        encodeur().requete("terrain industriel")
        logging.getLogger("uvicorn.error").info("modèle de recherche prêt")
    except Exception as exc:
        logging.getLogger(__name__).warning("préchauffage de la recherche impossible : %s", type(exc).__name__)


@asynccontextmanager
async def cycle_de_vie(_app: FastAPI):
    """Relecture automatique des pages des organismes si RELECTURE_AUTO=true (phase 6) ; conservation des
    conversations de la bulle (visiteurs 30 jours) si la bulle est active."""
    taches = []
    if get_settings().relecture_auto:
        from app.sources.relecture import boucle_automatique
        taches.append(asyncio.create_task(boucle_automatique()))
    if _ORIGINES:
        from app.conversation.conservation import boucle
        taches.append(asyncio.create_task(boucle()))
        if get_settings().prechauffage_recherche:
            taches.append(asyncio.create_task(asyncio.to_thread(_prechauffer_recherche)))
    yield
    for t in taches:
        t.cancel()


# Bulle Dalila du site : active seulement si SITE_ORIGINES nomme le ou les sites qui l'affichent.
_ORIGINES = [o.strip().rstrip("/") for o in get_settings().site_origines.split(",") if o.strip()]


app = FastAPI(title="Dalila (AFI) — backend", version="0.1.0", lifespan=cycle_de_vie)
app.include_router(outils_router)
app.include_router(demandes_router)
app.include_router(etude_router)
app.include_router(voix_router)
app.include_router(admin_router)
if _ORIGINES:
    from app.api.dalila import creer_app as _bulle
    app.mount("/api/dalila", _bulle(_ORIGINES))

# Banc de test LLM : outil de développement, activé seulement par BANC_LLM_ACTIF=true
if get_settings().banc_llm_actif:
    from app.api.banc import router as banc_router

    app.include_router(banc_router)


@app.get("/sante")
def sante() -> dict[str, str]:
    return {"statut": "ok"}


# ---------- Front construit (pages formulaire) ----------
FRONT = Path(__file__).resolve().parents[2] / "frontend" / "dist"
# Pas de script ni de style externe ; pas de Referer vers d'autres sites (le lien porte les données du projet).
_ENTETES_PAGE = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; "
                               "form-action 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

if (FRONT / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=FRONT / "assets"), name="assets")

    @app.get("/formulaire/{parcours}", include_in_schema=False)
    def page_formulaire(parcours: str) -> FileResponse:
        return FileResponse(FRONT / "index.html", headers=_ENTETES_PAGE)

# Espace administrateur (page séparée, même origine que son API /api/admin)
_ENTETES_ADMIN = _ENTETES_PAGE | {"Cache-Control": "no-store"}
if (FRONT / "admin.html").is_file():
    if (FRONT / "afi").is_dir():
        app.mount("/afi", StaticFiles(directory=FRONT / "afi"), name="afi")

    @app.get("/admin", include_in_schema=False)
    @app.get("/admin/{page:path}", include_in_schema=False)
    def page_admin(page: str = "") -> FileResponse:
        return FileResponse(FRONT / "admin.html", headers=_ENTETES_ADMIN)
