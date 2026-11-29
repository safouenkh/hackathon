"""API de l'espace administrateur (/api/admin).

Sécurité :
- connexion par identifiant et mot de passe (scrypt) ; session dans un cookie HttpOnly, SameSite=Strict ;
- toute requête qui modifie exige l'en-tête `X-Dalila-Admin: 1` (une autre origine ne peut pas l'envoyer sans
  autorisation CORS, jamais accordée) ;
- 5 échecs de connexion en 5 minutes (adresse ou identifiant) : refus temporaire ;
- chaque modification est écrite au journal dans la même transaction.

Pas de `from __future__ import annotations` : FastAPI lit les types réels des paramètres.
"""
import hashlib
import logging
import uuid
from datetime import date, timedelta
from typing import Annotated, Literal

import httpx
from fastapi import (APIRouter, BackgroundTasks, Cookie, Depends, Header, HTTPException, Path, Query, Request,
                     Response)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.admin import securite
from app.admin import parametres as params
from app.config import get_settings
from app.db import GestionIndisponible, get_engine_gestion
from app.repositories import admin as repo

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin"], include_in_schema=False)
COOKIE = "dalila_admin"
_limite = securite.LimiteTentatives()


def _moteur():
    try:
        return get_engine_gestion()
    except GestionIndisponible:
        raise HTTPException(status_code=503, detail={"code": "admin_non_configure"})


class Connexion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifiant: str = Field(min_length=3, max_length=40)
    mot_de_passe: str = Field(min_length=1, max_length=200)


class Compte(BaseModel):
    id: int
    identifiant: str
    nom_affiche: str


def compte_connecte(dalila_admin: Annotated[str | None, Cookie()] = None) -> Compte:
    if not dalila_admin or len(dalila_admin) > 100:
        raise HTTPException(status_code=401, detail={"code": "non_connecte"})
    with _moteur().connect() as c:
        s = repo.session_valide(c, securite.empreinte_jeton(dalila_admin))
    if s is None:
        raise HTTPException(status_code=401, detail={"code": "session_expiree"})
    return Compte(id=s["id"], identifiant=s["identifiant"], nom_affiche=s["nom_affiche"])


def modification(request: Request, x_dalila_admin: Annotated[str | None, Header()] = None) -> None:
    """Anti-CSRF : en-tête obligatoire sur toute requête qui modifie."""
    if request.method not in ("GET", "HEAD") and x_dalila_admin != "1":
        raise HTTPException(status_code=403, detail={"code": "en_tete_admin_absent"})


Connecte = Annotated[Compte, Depends(compte_connecte)]
router.dependencies.append(Depends(modification))


def _ecrire(fonction):
    """Exécute une modification dans une transaction ; erreurs de base -> message court."""
    try:
        with _moteur().begin() as c:
            return fonction(c)
    except IntegrityError:
        raise HTTPException(status_code=409, detail={"code": "conflit"})
    except SQLAlchemyError as exc:
        log.warning("admin : erreur de base %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"code": "base_indisponible"})


# ---------- connexion ----------

@router.post("/connexion")
def connexion(corps: Connexion, request: Request, response: Response) -> dict:
    s = get_settings()
    cles = (f"ip:{request.client.host if request.client else '?'}", f"id:{corps.identifiant.lower()}")
    if _limite.bloque(*cles):
        raise HTTPException(status_code=429, detail={"code": "trop_de_tentatives"})
    with _moteur().connect() as c:
        compte = repo.compte_par_identifiant(c, corps.identifiant.lower())
    ok = securite.verifier_mot_de_passe(corps.mot_de_passe, compte["mot_de_passe"] if compte else None)
    if not ok or not compte["actif"]:
        _limite.echec(*cles)
        raise HTTPException(status_code=401, detail={"code": "identifiants_invalides"})
    _limite.reussite(*cles)
    jeton = securite.nouveau_jeton()

    def ouvrir(c):
        expire = repo.ouvrir_session(c, compte["id"], securite.empreinte_jeton(jeton), s.admin_session_heures)
        repo.journaliser(c, compte["identifiant"], "connexion", "session")
        return expire
    expire = _ecrire(ouvrir)
    response.set_cookie(COOKIE, jeton, httponly=True, samesite="strict", secure=s.admin_cookie_securise,
                        path="/api/admin", max_age=int(s.admin_session_heures * 3600))
    return {"identifiant": compte["identifiant"], "nom_affiche": compte["nom_affiche"], "expire_le": expire}


@router.post("/deconnexion")
def deconnexion(response: Response, dalila_admin: Annotated[str | None, Cookie()] = None) -> dict:
    if dalila_admin:
        _ecrire(lambda c: repo.fermer_session(c, securite.empreinte_jeton(dalila_admin)))
    response.delete_cookie(COOKIE, path="/api/admin")
    return {"ok": True}


@router.get("/moi")
def moi(compte: Connecte) -> Compte:
    return compte


# ---------- tableau de bord ----------

@router.get("/tableau")
def tableau(compte: Connecte, du: date | None = None, au: date | None = None,
            filtre: Annotated[list[str] | None, Query(max_length=12)] = None, simulation: bool = True) -> dict:
    """Tableau de bord métier sur une période (jours de Tunis, 30 derniers jours par défaut), avec des filtres
    « code:valeur ». Totaux seulement (aucun nom, contact ni contenu de formulaire). `simulation` : ajoute l'usage
    simulé (migration 0024) s'il en existe ; la réponse dit toujours combien il en contient."""
    from datetime import datetime, timezone

    from app.admin import analytique
    from app.db import get_engine
    from app.processing import lots as outils_lots
    from app.processing.reference import GOUVERNORATS
    from app.processing.schemas import StatutLot
    from app.processing.statuts import etapes_pour
    from app.repositories import afi, assistant

    maintenant = datetime.now(timezone.utc)
    aujourdhui = maintenant.astimezone(analytique.FUSEAU).date()
    au = min(au or aujourdhui, aujourdhui)                  # un jour à venir est ramené à aujourd'hui
    du = du or au - timedelta(days=29)
    if du > au or (au - du).days >= analytique.DUREE_MAX_JOURS or du.year < 2020:
        raise HTTPException(status_code=422, detail={"code": "periode_invalide"})
    with get_engine().connect() as c:
        questions = assistant.questions_entretien(c)
    choisis: dict[str, str] = {}
    for f in filtre or []:
        code, _, valeur = f.partition(":")
        if code not in analytique.codes_filtres(questions) or not 0 < len(valeur) <= 200:
            raise HTTPException(status_code=422, detail={"code": "filtre_invalide"})
        choisis[code] = valeur
    debut, fin_periode, debut_avant = analytique.periode(du, au)
    with _moteur().connect() as c:
        appels = repo.appels_outils(c, debut_avant, fin_periode, list(analytique.OUTILS_LUS))
        demandes = repo.demandes_pour_tableau(c, debut_avant, fin_periode)
        services = repo.services_pour_tableau(c)
        premiere = repo.premiere_donnee(c)
        bilan = repo.simulation_bilan(c)
        tronque = len(appels) >= repo.LIMITE_APPELS
        if simulation and bilan["conversations"]:
            simules = repo.appels_simules(c, debut_avant, fin_periode, list(analytique.OUTILS_LUS))
            tronque = tronque or len(simules) >= repo.LIMITE_APPELS
            appels = sorted(appels + simules, key=lambda a: a["cree_le"])
            demandes = demandes + repo.formulaires_simules(c, debut_avant, fin_periode)
            premiere = min(x for x in (premiere, bilan["premiere"]) if x is not None)
    # Offre : lots disponibles et aux enchères par gouvernorat, avec le même statut que les outils de Dalila
    dispo, _ = etapes_pour([StatutLot.disponible])
    encheres, _ = etapes_pour([StatutLot.aux_encheres])
    comptes = afi.comptes_lots_par_zone_etape()
    offre: dict[str, dict] = {}
    gouv_de_zone: dict[int, str] = {}
    for z in afi.zones():
        nom = GOUVERNORATS.get(z["gouv_id"])
        if nom is None:
            continue
        gouv_de_zone[z["code_zone"]] = nom
        o = offre.setdefault(nom, {"disponibles": 0, "aux_encheres": 0})
        o["disponibles"] += sum(comptes.get((z["code_zone"], e), 0) for e in dispo)
        o["aux_encheres"] += sum(comptes.get((z["code_zone"], e), 0) for e in encheres)
    surfaces_offre = [(gouv_de_zone.get(z), s) for z, s in afi.surfaces_par_zone(dispo)]
    with get_engine().connect() as c:
        zones_lots = afi.zones_des_lots(c, sorted({l for d in demandes for l in d["lot_ids"] or []}))
    t = analytique.construire(
        appels=appels, demandes=demandes, services=services, questions=questions, offre=offre,
        lot_gouvernorat={l: gouv_de_zone[z] for l, z in zones_lots.items() if z in gouv_de_zone},
        du=du, au=au, filtres=choisis, maintenant=maintenant, premiere=premiere,
        conservation_jours=get_settings().conservation_visiteurs_jours, surfaces_offre=surfaces_offre)
    carte = afi.carte_appliquee()
    t["offre_source"] = ({"type": "carte_publique", "date": str(carte["date"])} if carte
                         else {"type": "dump", "date": str(outils_lots.DATE_INSTANTANE_AFI)})
    t["simulation"] = {"conversations": bilan["conversations"], "formulaires": bilan["formulaires"],
                       "incluse": bool(simulation and bilan["conversations"])}
    t["tronque"] = tronque
    return t


# ---------- catégories ----------

_OUTILS = ("avantages", "connaissances_afi", "demarches_administratives", "regles_zone")


class NouvelleCategorie(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    nom: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    outils: list[str] = Field(default_factory=list, max_length=len(_OUTILS))
    ordre: int = Field(default=0, ge=0, le=1000)
    actif: bool = True


class ModifCategorie(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nom: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    outils: list[str] | None = Field(default=None, max_length=len(_OUTILS))
    ordre: int | None = Field(default=None, ge=0, le=1000)
    actif: bool | None = None


def _outils_valides(outils):
    if outils is not None and not set(outils) <= set(_OUTILS):
        raise HTTPException(status_code=422, detail={"code": "outil_inconnu", "outils": list(_OUTILS)})


@router.get("/categories")
def lister_categories(compte: Connecte) -> dict:
    with _moteur().connect() as c:
        return {"categories": repo.categories(c), "outils": list(_OUTILS)}


@router.post("/categories", status_code=201)
def creer_categorie(corps: NouvelleCategorie, compte: Connecte) -> dict:
    _outils_valides(corps.outils)
    valeurs = corps.model_dump() | {"outils": sorted(set(corps.outils))}
    cid = _ecrire(lambda c: repo.creer_categorie(c, compte.identifiant, valeurs))
    with _moteur().connect() as c:
        return repo.categorie(c, cid)


@router.patch("/categories/{categorie_id}")
def modifier_categorie(categorie_id: int, corps: ModifCategorie, compte: Connecte) -> dict:
    _outils_valides(corps.outils)
    valeurs = corps.model_dump(exclude_unset=True)
    if "outils" in valeurs:
        valeurs["outils"] = sorted(set(valeurs["outils"]))
    r = _ecrire(lambda c: repo.modifier_categorie(c, compte.identifiant, categorie_id, valeurs))
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "categorie_introuvable"})
    return r


# ---------- documents ----------

class Classement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]] = Field(max_length=20)


@router.get("/documents")
def lister_documents(compte: Connecte, q: Annotated[str | None, Query(max_length=100)] = None,
                     categorie: Annotated[str | None, Query(max_length=41)] = None,
                     type: Annotated[str | None, Query(max_length=40)] = None,
                     organisation: Annotated[str | None, Query(max_length=80)] = None,
                     etat: Literal["tous", "actifs", "desactives"] = "tous",
                     sans_categorie: bool = False,
                     page: Annotated[int, Query(ge=1, le=1000)] = 1,
                     par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    actif = {"tous": None, "actifs": True, "desactives": False}[etat]
    with _moteur().connect() as c:
        lignes, total = repo.documents(c, q, categorie, type, sans_categorie, par_page, (page - 1) * par_page,
                                       organisation, actif)
        return {"documents": lignes, "total": total, "page": page, "par_page": par_page,
                "types": repo.types_documents(c), "organisations": repo.organisations(c),
                "types_categorie": repo.types_documents(c, categorie) if categorie else [],
                "par_organisation": repo.par_organisation(c, categorie, sans_categorie, actif)}


@router.get("/documents/{document_id}")
def lire_document(document_id: int, compte: Connecte) -> dict:
    with _moteur().connect() as c:
        d = repo.document(c, document_id)
    if d is None:
        raise HTTPException(status_code=404, detail={"code": "document_introuvable"})
    return d


_URL = r"^https?://[^\s<>\"]+$"
_CODE = r"^[a-z][a-z0-9_]{1,40}$"


class NouveauDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    titre: str = Field(min_length=3, max_length=300)
    type: str = Field(pattern=_CODE)
    organisation: str = Field(min_length=2, max_length=80)
    url: str | None = Field(default=None, max_length=1000, pattern=_URL)
    langue: str | None = Field(default=None, pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    zone_id: int | None = Field(default=None, ge=1, le=2_000_000_000)
    categories: list[Annotated[str, Field(pattern=_CODE)]] = Field(default_factory=list, max_length=20)


class ModifDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    titre: str | None = Field(default=None, min_length=3, max_length=300)
    langue: str | None = Field(default=None, pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    zone_id: int | None = Field(default=None, ge=1, le=2_000_000_000)
    actif: bool | None = None


@router.post("/documents", status_code=201)
def creer_document(corps: NouveauDocument, compte: Connecte) -> dict:
    with _moteur().connect() as c:
        if corps.type not in repo.types_documents(c):
            raise HTTPException(status_code=422, detail={"code": "type_inconnu"})
    try:
        did = _ecrire(lambda c: repo.creer_document(c, compte.identifiant, corps.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "categorie_inconnue", "categories": str(exc)})
    with _moteur().connect() as c:
        return repo.document(c, did)


@router.patch("/documents/{document_id}")
def modifier_document(document_id: int, corps: ModifDocument, compte: Connecte) -> dict:
    valeurs = corps.model_dump(exclude_unset=True)
    if valeurs.get("titre") is None:
        valeurs.pop("titre", None)
    if "actif" in valeurs and valeurs["actif"] is None:
        valeurs.pop("actif")
    try:
        r = _ecrire(lambda c: repo.modifier_document(c, compte.identifiant, document_id, valeurs))
    except repo.DocumentLie as exc:
        raise HTTPException(status_code=409, detail={"code": "document_lie", "lie_a": str(exc).split(",")})
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "document_introuvable"})
    if "actif" in valeurs:
        from app.repositories import afi
        afi.vider_caches()                 # valeurs de zone tirées d'un document : relues sans lui
    return r


def _partie_des_passages(c, type_: str) -> str:
    """Partie donnée aux passages d'un fichier déposé : la plus fréquente pour ce type de document en base
    (ex. « reglement » pour les cahiers des charges), sinon « contenu »."""
    from sqlalchemy import text
    return c.execute(text(
        "SELECT k.partie FROM assistant.document_chunks k JOIN assistant.document_versions v ON v.id = k.version_id "
        "JOIN assistant.documents d ON d.id = v.document_id WHERE d.type = :t GROUP BY k.partie "
        "ORDER BY count(*) DESC LIMIT 1"), {"t": type_}).scalar() or "contenu"


@router.put("/documents/{document_id}/fichier")
async def deposer_fichier(document_id: int, request: Request, compte: Connecte,
                          nom: Annotated[str, Query(min_length=1, max_length=200)]) -> dict:
    """Corps de la requête = le fichier (octets bruts). Nouvelle version du document ; les anciennes restent."""
    from app.sources import televersement as tv
    from app.sources.organismes import decouper
    from app.sources.stockage import dossier_stockage

    try:
        nom = tv.nom_sur(nom)
    except tv.FichierRefuse as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)})
    longueur = request.headers.get("content-length")
    if longueur and longueur.isdigit() and int(longueur) > tv.TAILLE_MAX:
        raise HTTPException(status_code=413, detail={"code": "fichier_trop_gros"})

    def lire_document():
        with _moteur().connect() as c:
            d = repo.document(c, document_id)
            return d, (_partie_des_passages(c, d["type"]) if d else None)
    doc, partie = await run_in_threadpool(lire_document)
    if doc is None:
        raise HTTPException(status_code=404, detail={"code": "document_introuvable"})

    stockage = dossier_stockage()
    attente = stockage / "depots_en_cours"
    attente.mkdir(parents=True, exist_ok=True)
    provisoire = attente / f"{uuid.uuid4().hex}.partiel"
    h, taille, debut = hashlib.sha256(), 0, b""
    try:
        with provisoire.open("wb") as f:
            async for bloc in request.stream():
                taille += len(bloc)
                if taille > tv.TAILLE_MAX:
                    raise HTTPException(status_code=413, detail={"code": "fichier_trop_gros"})
                if len(debut) < 16:
                    debut += bloc[:16 - len(debut)]
                h.update(bloc)
                f.write(bloc)
        if taille == 0:
            raise HTTPException(status_code=422, detail={"code": "fichier_vide"})
        try:
            media = tv.format_du_fichier(nom, debut)
        except tv.FichierRefuse as exc:
            raise HTTPException(status_code=422, detail={"code": str(exc)})
        lu = await run_in_threadpool(tv.lire_texte, provisoire, media)
        passages = decouper(lu.texte) if lu.texte else []
        sha = h.hexdigest()
        place: dict = {}

        def enregistrer(c):
            from sqlalchemy import text
            rang = c.execute(text("SELECT count(*) + 1 FROM assistant.document_versions WHERE document_id = :d"),
                             {"d": document_id}).scalar_one()
            chemin = f"documents/{document_id}/v{rang}/{nom}"
            cible = stockage / chemin
            if cible.exists():
                raise repo.VersionIdentique(chemin)
            cible.parent.mkdir(parents=True, exist_ok=True)
            provisoire.replace(cible)
            place["cible"] = cible
            return repo.ajouter_version(
                c, compte.identifiant, document_id, sha=sha, media_type=media, chemin=chemin, nom=nom, taille=taille,
                texte=lu.texte, raison=lu.raison, passages=passages, partie=partie,
                a_verifier=partie not in ("contenu",))
        try:
            resume = await run_in_threadpool(_ecrire, enregistrer)
            if lu.raison == "pdf_sans_texte":        # PDF scanné : lu par OCR en arrière-plan (français par défaut)
                try:
                    resume["ocr"] = await run_in_threadpool(_demander_ocr, document_id, compte.identifiant, "fr")
                except HTTPException as exc:
                    resume["ocr"] = {"refus": exc.detail.get("code") if isinstance(exc.detail, dict) else "erreur"}
            return resume
        except BaseException as exc:
            if place.get("cible") and place["cible"].exists():      # base non écrite : le fichier ne reste pas
                place["cible"].unlink()
            if isinstance(exc, repo.VersionIdentique):
                raise HTTPException(status_code=409, detail={"code": "version_identique"})
            raise
    finally:
        provisoire.unlink(missing_ok=True)


def _indexer_en_fond(document_id: int, run: dict) -> None:
    from app.repositories.documents import passages_d_une_version
    ok, erreur, n = False, None, 0
    try:
        from app.semantique import passages as sem
        with _moteur().connect() as c:
            lignes = passages_d_une_version(c, run["version_id"])
        n = sem.indexer_document(sem.client_qdrant(), sem.encodeur(), lignes, get_settings().qdrant_collection_passages,
                                 document_id, run["version_id"])
        ok = True
    except ImportError:
        erreur = "vecteurs_non_installes"
    except Exception as exc:                 # noqa: BLE001 - l'échec est noté, jamais silencieux
        erreur = str(exc)[:200] if isinstance(exc, RuntimeError) else type(exc).__name__
        log.warning("indexation du document %s : %s", document_id, erreur)
    try:
        _ecrire(lambda c: repo.fermer_indexation(c, run["run_id"], ok, {"passages": n}, erreur))
    except HTTPException:
        log.warning("indexation du document %s : état non enregistré", document_id)


@router.post("/documents/{document_id}/indexer", status_code=202)
def indexer_document(document_id: int, compte: Connecte, taches: BackgroundTasks) -> dict:
    """Met la dernière version du document dans l'index de recherche (en arrière-plan)."""
    with _moteur().connect() as c:
        d = repo.document(c, document_id)
    if d is None:
        raise HTTPException(status_code=404, detail={"code": "document_introuvable"})
    if not d["lu_par"]:
        raise HTTPException(status_code=409, detail={"code": "document_non_lu_par_dalila"})

    def ouvrir(c):
        run = repo.ouvrir_indexation(c, document_id)
        if run and run["passages"]:
            repo.journaliser(c, compte.identifiant, "indexer", "document", document_id,
                             apres={"version_id": run["version_id"], "passages": run["passages"]})
        return run
    try:
        run = _ecrire(ouvrir)
    except repo.IndexationEnCours:
        raise HTTPException(status_code=409, detail={"code": "indexation_en_cours"})
    if not run or not run["passages"]:
        if run:
            _ecrire(lambda c: repo.fermer_indexation(c, run["run_id"], False, {"passages": 0}, "aucun_passage"))
        raise HTTPException(status_code=409, detail={"code": "aucun_passage"})
    taches.add_task(_indexer_en_fond, document_id, run)
    return {"run_id": run["run_id"], "version_id": run["version_id"], "passages": run["passages"]}


# ---------- lecture OCR des PDF scannés (migration 0022) ----------

class DemandeOcr(BaseModel):
    model_config = ConfigDict(extra="forbid")
    langue: Literal["fr", "ar"] = "fr"


def _demander_ocr(document_id: int, compte: str, langue: str) -> dict:
    """Met la dernière version (PDF sans texte) dans la file OCR et lance le travail en arrière-plan."""
    from app.sources import ocr
    try:
        demande = _ecrire(lambda c: repo.demander_ocr(c, compte, document_id, langue))
    except HTTPException as exc:
        if exc.status_code == 409:
            raise HTTPException(status_code=409, detail={"code": "ocr_deja_demande"})
        raise
    if demande.get("refus"):
        raise HTTPException(status_code=409 if demande["refus"] != "document_introuvable" else 404,
                            detail={"code": demande["refus"]})
    ocr.lancer(par=compte)
    return demande


@router.post("/documents/{document_id}/ocr", status_code=202)
def demander_ocr(document_id: int, corps: DemandeOcr, compte: Connecte) -> dict:
    """Lit par OCR le PDF scanné de la dernière version (texte non relu, pages mal lues « à vérifier »)."""
    return _demander_ocr(document_id, compte.identifiant, corps.langue)


@router.get("/documents/{document_id}/ocr")
def lire_ocr(document_id: int, compte: Connecte) -> dict:
    from app.sources import ocr
    with _moteur().connect() as c:
        return {"lectures": repo.lectures_ocr(c, document_id), "travail_en_cours": ocr.en_cours()}


@router.get("/fichiers/{fichier_id}")
def telecharger_fichier(fichier_id: int, compte: Connecte) -> FileResponse:
    from app.sources.stockage import dossier_stockage
    with _moteur().connect() as c:
        f = repo.fichier(c, fichier_id)
    if f is None:
        raise HTTPException(status_code=404, detail={"code": "fichier_introuvable"})
    racine = dossier_stockage().resolve()
    chemin = (racine / f["chemin"]).resolve()
    if not chemin.is_relative_to(racine) or not chemin.is_file():
        raise HTTPException(status_code=404, detail={"code": "fichier_absent_du_stockage"})
    return FileResponse(chemin, media_type=f["media_type"], filename=f["nom_origine"],
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                                 "Content-Security-Policy": "sandbox"})


@router.put("/documents/{document_id}/categories")
def classer_document(document_id: int, corps: Classement, compte: Connecte) -> dict:
    try:
        r = _ecrire(lambda c: repo.classer_document(c, compte.identifiant, document_id, corps.categories))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "categorie_inconnue", "categories": str(exc)})
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "document_introuvable"})
    return {"document_id": document_id, "categories": r}


# ---------- onglets en lecture : démarches SICAD, fiches AFI, lots ----------

_ETATS = {"tous": None, "actifs": True, "desactives": False}


@router.get("/sicad")
def lister_sicad(compte: Connecte, q: Annotated[str | None, Query(max_length=100)] = None,
                 secteur: Annotated[str | None, Query(max_length=120)] = None,
                 type_fiche: Annotated[str | None, Query(max_length=40)] = None,
                 organisme: Annotated[str | None, Query(max_length=200)] = None,
                 etat: Literal["tous", "actifs", "desactives"] = "tous",
                 page: Annotated[int, Query(ge=1, le=1000)] = 1,
                 par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    with _moteur().connect() as c:
        return repo.sicad(c, q, secteur, type_fiche, organisme, _ETATS[etat], par_page, (page - 1) * par_page)             | {"page": page, "par_page": par_page}


class NouvelleDemarche(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    url: str = Field(max_length=1000, pattern=_URL)
    titre: str = Field(min_length=3, max_length=300)


@router.post("/sicad", status_code=201)
def ajouter_demarche(corps: NouvelleDemarche, compte: Connecte) -> dict:
    """Ajoute une démarche par le lien de sa fiche SICAD, puis lance la lecture de la page (suivie par GET /relecture)."""
    from app.sources import relecture
    try:
        did = _ecrire(lambda c: repo.creer_demarche(c, compte.identifiant, corps.url, corps.titre))
    except repo.AdresseRefusee:
        raise HTTPException(status_code=422, detail={"code": "adresse_hors_sicad"})
    except repo.DemarcheExistante:
        raise HTTPException(status_code=409, detail={"code": "demarche_existante"})
    lancee = relecture.lancer(demarches=[corps.url], par=compte.identifiant)
    return {"document_id": did, "lecture_lancee": lancee}


@router.get("/fiches-afi")
def lister_fiches_afi(compte: Connecte, q: Annotated[str | None, Query(max_length=100)] = None,
                      etat: Literal["tous", "actifs", "desactives"] = "tous",
                      page: Annotated[int, Query(ge=1, le=1000)] = 1,
                      par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    with _moteur().connect() as c:
        return repo.fiches_afi(c, q, _ETATS[etat], par_page, (page - 1) * par_page) | {"page": page, "par_page": par_page}


@router.get("/lots")
def lister_lots(compte: Connecte, zone: Annotated[int | None, Query(ge=1, le=2_000_000_000)] = None,
                orphelins: bool = False,
                gouvernorat: Annotated[int | None, Query(ge=1, le=100)] = None,
                statut: Literal["disponible", "non_disponible", "aux_encheres", "inconnu"] | None = None,
                numero: Annotated[str | None, Query(max_length=40)] = None,
                page: Annotated[int, Query(ge=1, le=1000)] = 1,
                par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    """Lots de l'AFI en LECTURE SEULE (décision du 28/11) : même lecture que les outils de Dalila (statut d'après
    LOT_ETAPE, prix indicatif, avertissements), compte de lecture seule ; aucun champ interdit."""
    from app.db import get_engine
    from app.processing import lots as outils_lots
    from app.processing.reference import GOUVERNORATS
    from app.processing.schemas import StatutLot
    from app.processing.statuts import ETAPES_CONNUES, etapes_pour, statut_depuis_etape
    from app.repositories import afi

    etapes, inconnues = etapes_pour([StatutLot(statut)]) if statut else (None, False)
    with get_engine().connect() as c:
        lignes, total, par_etape = afi.liste_lots(
            c, zone_id=zone, orphelins=orphelins, gouv_id=gouvernorat, etapes=etapes,
            inclure_etapes_inconnues=inconnues, etapes_connues=list(ETAPES_CONNUES), numero=numero,
            prix_exclus=list(outils_lots._PRIX_EXCLUS), limite=par_page, decalage=(page - 1) * par_page)
    par_statut: dict[str, int] = {}
    for etape, n in par_etape.items():
        cle = statut_depuis_etape(etape).statut.value
        par_statut[cle] = par_statut.get(cle, 0) + n
    zones = sorted(({"code": z["code_zone"], "nom": (z["zone_libelle_francais"] or "").strip() or str(z["code_zone"]),
                     "gouv_id": z["gouv_id"]} for z in afi.zones()), key=lambda z: z["nom"])
    return {"lots": [outils_lots.construire_lot(l).model_dump(mode="json") for l in lignes], "total": total,
            "page": page, "par_page": par_page, "par_statut": par_statut, "zones": zones,
            "gouvernorats": [{"id": k, "nom": v} for k, v in sorted(GOUVERNORATS.items(), key=lambda x: x[1])],
            "date_donnees": str(outils_lots.DATE_INSTANTANE_AFI)}


# ---------- relevés de la carte publique des lots (migration 0023) ----------

class DemandeReleve(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    # Vide : la carte officielle (CARTE_AFI_URL). Une autre adresse sert aux essais (copie locale de la carte).
    url: str | None = Field(default=None, max_length=300, pattern=r"^https?://[A-Za-z0-9.:\[\]-]+(/[A-Za-z0-9._~/-]*)?$")


TYPES_ECARTS = Literal["statut", "prix", "surface", "numero", "absent_de_la_carte", "hors_dump"]


@router.get("/carte/releves")
def lister_releves(compte: Connecte) -> dict:
    """Relevés de la carte publique : état, bilan des écarts avec le dump, celui qui est appliqué."""
    with _moteur().connect() as c:
        return {"releves": repo.releves_carte(c), "applique": repo.carte_appliquee_id(c),
                "source_par_defaut": get_settings().carte_afi_url}


@router.post("/carte/releves", status_code=202)
def lancer_releve(corps: DemandeReleve, compte: Connecte) -> dict:
    """Relit la carte publique (processus séparé, environ une minute) ; rien n'est appliqué sans clic."""
    from app.sources import carte_afi
    with _moteur().connect() as c:
        if any(r["statut"] == "en_cours" for r in repo.releves_carte(c, 5)):
            raise HTTPException(status_code=409, detail={"code": "releve_en_cours"})
    url = corps.url or get_settings().carte_afi_url
    _ecrire(lambda c: repo.journaliser(c, compte.identifiant, "lancer_releve_carte", "releve_carte", None,
                                       apres={"url": url}))
    carte_afi.lancer(url, compte.identifiant)
    return {"lance": True, "url": url}


@router.get("/carte/releves/{releve_id}/ecarts")
def ecarts_releve(releve_id: Annotated[int, Path(ge=1)], compte: Connecte,
                  type: TYPES_ECARTS | None = None, zone: Annotated[int | None, Query(ge=1, le=2_000_000_000)] = None,
                  page: Annotated[int, Query(ge=1, le=1000)] = 1,
                  par_page: Annotated[int, Query(ge=10, le=200)] = 50) -> dict:
    """Écarts lot par lot entre ce relevé et le dump AFI (lecture seule) ; même calcul que le bilan du relevé."""
    from app.db import get_engine
    from app.processing.statuts import statut_depuis_etape
    from app.repositories import afi
    from app.sources import carte_afi
    with _moteur().connect() as c:
        r = repo.releve_carte(c, releve_id)
        if r is None:
            raise HTTPException(status_code=404, detail={"code": "releve_introuvable"})
        lots, zones = repo.lots_du_releve(c, releve_id)
    with get_engine().connect() as c:
        dump = afi.lots_pour_comparaison(c)
    tous = carte_afi.ecarts(dump, lots, zones, set(afi.etapes_proposables()))
    choisis = [e for e in tous if (type is None or type in e["types"]) and (zone is None or e["zone_id"] == zone)]
    noms = {z["code_zone"]: (z["zone_libelle_francais"] or "").strip() for z in afi.zones()}

    def vue(cote: dict | None, prix: object) -> dict | None:
        if cote is None:
            return None
        return {"numero": (cote.get("numero") or "").strip() or None, "etape": cote.get("etape"),
                "statut": statut_depuis_etape(cote.get("etape")).statut.value, "surface_m2": cote.get("surface_m2"),
                "prix_dt_m2": prix}

    debut = (page - 1) * par_page
    return {"releve": r["id"], "total": len(choisis), "page": page, "par_page": par_page,
            "ecarts": [{"lot_id": e["lot_id"], "zone_id": e["zone_id"], "zone": noms.get(e["zone_id"]),
                        "types": e["types"],
                        "carte": vue(e["carte"], carte_afi.prix_carte(e["carte"], zones) if e["carte"] else None),
                        "dump": vue(e["dump"], e["dump"]["prix_dt_m2"] if e["dump"] else None)}
                       for e in choisis[debut:debut + par_page]]}


def _apres_application(resultat: dict) -> dict:
    from app.repositories import afi
    if resultat.get("refus"):
        raise HTTPException(status_code=404 if resultat["refus"] == "releve_introuvable" else 409,
                            detail={"code": resultat["refus"]})
    afi.vider_caches()           # les outils lisent tout de suite le nouveau statut et le nouveau prix
    return resultat


@router.post("/carte/releves/{releve_id}/appliquer")
def appliquer_releve(releve_id: Annotated[int, Path(ge=1)], compte: Connecte) -> dict:
    """Ce relevé devient la référence de Dalila pour le statut et le prix des lots (décision du 29/11)."""
    return _apres_application(_ecrire(lambda c: repo.appliquer_releve(c, compte.identifiant, releve_id)))


@router.post("/carte/retirer")
def retirer_releve(compte: Connecte) -> dict:
    """Plus aucun relevé appliqué : Dalila revient au dump AFI."""
    return _apres_application(_ecrire(lambda c: repo.retirer_releve(c, compte.identifiant)))


# ---------- liens des organismes ----------

class NouveauLien(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    organisation: str = Field(min_length=2, max_length=80)
    sujet: str = Field(pattern=_CODE)
    titre: str = Field(min_length=2, max_length=300)
    url: str = Field(max_length=1000, pattern=_URL)
    lien_seul: str | None = Field(default=None, min_length=5, max_length=500)   # raison : contenu jamais lu
    note: str | None = Field(default=None, max_length=500)


class ModifLien(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    organisation: str | None = Field(default=None, min_length=2, max_length=80)
    sujet: str | None = Field(default=None, pattern=_CODE)
    titre: str | None = Field(default=None, min_length=2, max_length=300)
    actif: bool | None = None
    note: str | None = Field(default=None, max_length=500)


@router.get("/liens")
def lister_liens(compte: Connecte) -> dict:
    import json as _json

    from app.sources.stockage import RACINE
    with _moteur().connect() as c:
        lignes = repo.liens(c)
    try:          # liens encore à trouver (notés dans liens.json, sans URL) : affichés, jamais lus
        a_trouver = _json.loads((RACINE / "sources-organismes" / "liens.json").read_text(encoding="utf-8")).get("a_trouver", [])
    except (OSError, ValueError):
        a_trouver = []
    return {"liens": lignes, "a_trouver": [{"organisation": str(x.get("organisation", "")), "sujet": str(x.get("sujet", "")),
                                            "note": str(x.get("note", ""))} for x in a_trouver][:50]}


@router.post("/liens", status_code=201)
def creer_lien(corps: NouveauLien, compte: Connecte) -> dict:
    lid = _ecrire(lambda c: repo.creer_lien(c, compte.identifiant, corps.model_dump()))
    with _moteur().connect() as c:
        return repo.lien(c, lid)


@router.patch("/liens/{lien_id}")
def modifier_lien(lien_id: int, corps: ModifLien, compte: Connecte) -> dict:
    valeurs = {k: v for k, v in corps.model_dump(exclude_unset=True).items() if v is not None or k == "note"}
    r = _ecrire(lambda c: repo.modifier_lien(c, compte.identifiant, lien_id, valeurs))
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "lien_introuvable"})
    return r


# ---------- relecture des pages des organismes (phase 6) ----------

class Relecture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tout: bool = False
    urls: list[Annotated[str, Field(max_length=1000, pattern=_URL)]] = Field(default_factory=list, max_length=50)
    demarches: list[Annotated[str, Field(max_length=1000, pattern=_URL)]] = Field(default_factory=list, max_length=50)


def _etat_relecture() -> dict:
    from app.sources import relecture
    prochaine = relecture.prochaine_automatique()
    return relecture.lire_etat() | {"en_cours": relecture.en_cours(), "automatique": prochaine is not None,
                                     "prochaine": prochaine.isoformat(timespec="minutes") if prochaine else None}


@router.get("/relecture")
def lire_relecture(compte: Connecte) -> dict:
    return _etat_relecture()


@router.post("/relecture", status_code=202)
def lancer_relecture(corps: Relecture, compte: Connecte) -> dict:
    """Lit tout de suite des pages (ou toutes) ; travail en arrière-plan, suivi par GET /relecture."""
    from app.sources import relecture
    if corps.demarches and (corps.urls or corps.tout):
        raise HTTPException(status_code=422, detail={"code": "demarches_ou_liens"})
    if corps.urls:
        with _moteur().connect() as c:
            actifs = {l["url"] for l in repo.liens(c) if l["actif"] and not l["lien_seul"]}
        if not set(corps.urls) <= actifs:
            raise HTTPException(status_code=422, detail={"code": "lien_inconnu_ou_inactif"})
    if corps.demarches:
        with _moteur().connect() as c:
            if not set(corps.demarches) <= repo.demarches_a_relire(c, corps.demarches):
                raise HTTPException(status_code=422, detail={"code": "demarche_inconnue_ou_inactive"})
    tout = corps.tout and not corps.urls and not corps.demarches
    if not relecture.lancer(tout=tout, urls=corps.urls or None, par=compte.identifiant, demarches=corps.demarches or None):
        raise HTTPException(status_code=409, detail={"code": "relecture_en_cours"})
    _ecrire(lambda c: repo.journaliser(c, compte.identifiant, "lancer_relecture",
                                       "demarches" if corps.demarches else "liens",
                                       apres={"tout": tout, "urls": corps.urls, "demarches": corps.demarches}))
    from datetime import datetime, timezone
    # Le processus n'a pas encore écrit son état : on renvoie celui de CE lancement, pas celui du précédent.
    return _etat_relecture() | {"en_cours": True, "par": compte.identifiant, "tout": tout, "urls": corps.urls or None,
                                "demarches": corps.demarches or None,
                                "debut": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "fin": None, "ok": None, "erreur": None, "etapes": {}}


# ---------- ancien et nouveau régime ----------

def _motif_valide(motif: str | None) -> None:
    import re as _re
    if motif is None:
        return
    try:
        _re.compile(motif, _re.I)
    except _re.error:
        raise HTTPException(status_code=422, detail={"code": "motif_invalide"})


class Regime(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    intitule: str = Field(min_length=3, max_length=300)
    motif: str = Field(min_length=2, max_length=500)
    en_vigueur: bool
    remplace_par: str | None = Field(default=None, pattern=_CODE)
    source_cle: str | None = Field(default=None, min_length=3, max_length=200)
    citation: str | None = Field(default=None, min_length=20, max_length=1000)


class NouveauRegime(Regime):
    code: str = Field(pattern=_CODE)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    document_id: int = Field(ge=1)
    empreinte: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["regime_actuel", "ancien_regime"]
    regime: str | None = Field(default=None, pattern=_CODE)
    remplace_par_document: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=1000)


class RetraitDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: int = Field(ge=1)
    empreinte: str = Field(pattern=r"^[0-9a-f]{64}$")


def _regime_erreurs(fonction):
    try:
        return _ecrire(fonction)
    except repo.CitationAbsente:
        raise HTTPException(status_code=422, detail={"code": "citation_absente"})
    except repo.PassageIntrouvable:
        raise HTTPException(status_code=409, detail={"code": "passage_introuvable"})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": f"{exc}_inconnu"})


@router.get("/regimes")
def lire_regimes(compte: Connecte) -> dict:
    with _moteur().connect() as c:
        return repo.revue_regimes(c)


@router.post("/regimes", status_code=201)
def creer_regime(corps: NouveauRegime, compte: Connecte) -> dict:
    _motif_valide(corps.motif)
    if (corps.source_cle is None) != (corps.citation is None) or (corps.remplace_par and not corps.citation) \
            or (corps.remplace_par and corps.en_vigueur):
        raise HTTPException(status_code=422, detail={"code": "remplacement_sans_source"})
    v = corps.model_dump(exclude={"code"})
    return _regime_erreurs(lambda c: repo.enregistrer_regime(c, compte.identifiant, corps.code, v, nouveau=True))


@router.put("/regimes/{code}")
def modifier_regime(code: Annotated[str, Path(pattern=_CODE)], corps: Regime, compte: Connecte) -> dict:
    _motif_valide(corps.motif)
    if (corps.source_cle is None) != (corps.citation is None) or (corps.remplace_par and not corps.citation) \
            or (corps.remplace_par and corps.en_vigueur):
        raise HTTPException(status_code=422, detail={"code": "remplacement_sans_source"})
    with _moteur().connect() as c:
        if repo._regime_brut(c, code) is None:
            raise HTTPException(status_code=404, detail={"code": "regime_introuvable"})
    return _regime_erreurs(lambda c: repo.enregistrer_regime(c, compte.identifiant, code, corps.model_dump(), nouveau=False))


@router.post("/regimes/decisions")
def decider(corps: Decision, compte: Connecte) -> dict:
    return _regime_erreurs(lambda c: repo.decider_passage(c, compte.identifiant, corps.model_dump()))


@router.post("/regimes/decisions/retirer")
def retirer(corps: RetraitDecision, compte: Connecte) -> dict:
    if not _ecrire(lambda c: repo.retirer_decision(c, compte.identifiant, corps.document_id, corps.empreinte)):
        raise HTTPException(status_code=404, detail={"code": "decision_introuvable"})
    return {"ok": True}


# ---------- formulaires : services qui en ont besoin, lieu de dépôt ----------

@router.get("/formulaires")
def formulaires(compte: Connecte) -> dict:
    from sqlalchemy import text

    from app.processing.registre import executer

    with _moteur().connect() as c:
        lignes = c.execute(text("""
            SELECT f.id, f.code, f.titre, f.actif, s.code AS service, s.nom AS service_nom, s.ordre AS service_ordre,
                   p.code AS parcours, p.titre AS parcours_titre, pf.a_verifier, pf.note_verification
            FROM assistant.formulaires f
            LEFT JOIN assistant.parcours_formulaires pf ON pf.formulaire_id = f.id
            LEFT JOIN assistant.parcours p ON p.id = pf.parcours_id AND p.actif
            LEFT JOIN assistant.services s ON s.id = p.service_id
            ORDER BY f.id, s.ordre, p.ordre LIMIT 500""")).mappings().all()
        variantes = c.execute(text("""
            SELECT v.formulaire_id, v.langue, v.titre_officiel, v.url_page, v.url_fichier, v.document_version_id
            FROM assistant.formulaire_variantes v ORDER BY v.formulaire_id, v.langue LIMIT 200""")).mappings().all()
        sans_formulaire = c.execute(text("""
            SELECT s.code AS service, s.nom AS service_nom, p.code AS parcours, p.titre AS parcours_titre
            FROM assistant.parcours p JOIN assistant.services s ON s.id = p.service_id
            WHERE p.actif AND NOT EXISTS (SELECT 1 FROM assistant.parcours_formulaires pf WHERE pf.parcours_id = p.id)
            ORDER BY s.ordre, p.ordre LIMIT 50""")).mappings().all()
        brouillons = repo.brouillons_par_parcours(c)
    lieux: dict[str, list[str]] = {}
    for service in {l["service"] for l in lignes if l["service"]} | {l["service"] for l in sans_formulaire}:
        d = executer("demarche", {"service": service}).donnees
        for p in (d.parcours if d else []):
            lieux[p.code] = list(p.lieu_depot)
    par_formulaire: dict[int, dict] = {}
    for l in lignes:
        f = par_formulaire.setdefault(l["id"], {"id": l["id"], "code": l["code"], "titre": l["titre"],
                                                "actif": l["actif"], "variantes": [], "services": []})
        if l["parcours"]:
            f["services"].append({"service": l["service"], "service_nom": l["service_nom"], "parcours": l["parcours"],
                                  "parcours_titre": l["parcours_titre"], "a_verifier": l["a_verifier"],
                                  "note_verification": l["note_verification"],
                                  "lieux_depot": lieux.get(l["parcours"], []),
                                  "brouillon": brouillons.get(l["parcours"])})
    for v in variantes:
        if v["formulaire_id"] in par_formulaire:
            par_formulaire[v["formulaire_id"]]["variantes"].append(dict(v))
    return {"formulaires": list(par_formulaire.values()),
            "parcours_sans_formulaire": [dict(p) | {"lieux_depot": lieux.get(p["parcours"], []),
                                                     "brouillon": brouillons.get(p["parcours"])}
                                         for p in sans_formulaire]}


# ---------- formulaires reçus (demandes envoyées depuis la page formulaire) ----------

@router.get("/demandes")
def lister_demandes(compte: Connecte, formulaire: Annotated[str | None, Query(max_length=60, pattern=_CODE)] = None,
                    page: Annotated[int, Query(ge=1, le=1000)] = 1,
                    par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    with _moteur().connect() as c:
        return repo.demandes(c, formulaire, par_page, (page - 1) * par_page) | {"page": page, "par_page": par_page}


@router.get("/demandes/{demande_id}")
def lire_demande(demande_id: int, compte: Connecte) -> dict:
    """Une demande champ par champ, avec le contact consenti ; l'ouverture est écrite au journal."""
    from app.processing.registre import executer
    d = _ecrire(lambda c: repo.demande(c, compte.identifiant, demande_id))
    if d is None:
        raise HTTPException(status_code=404, detail={"code": "demande_introuvable"})
    lots = []
    for lot_id in d["lot_ids"][:10]:        # fiche du lot par l'outil (champs autorisés seulement), jamais le dump brut
        r = executer("details_lot", {"lot_id": lot_id})
        lot = r.donnees.lot if r.donnees else None
        lots.append({"lot_id": lot_id, "numero": lot.numero if lot else None, "zone_nom": lot.zone_nom if lot else None,
                     "surface_m2": lot.surface_m2 if lot else None, "statut": lot.statut if lot else None})
    return d | {"lots": lots}


# ---------- bulle du site : conversations, promoteurs, visiteurs ----------

_UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"


@router.get("/conversations")
def lister_conversations(compte: Connecte, qui: Literal["tous", "promoteurs", "visiteurs"] = "tous",
                         promoteur: Annotated[int | None, Query(ge=1)] = None,
                         visiteur: Annotated[int | None, Query(ge=1)] = None,
                         q: Annotated[str | None, Query(max_length=100)] = None,
                         avis: Literal["negatifs", "commentaires"] | None = None,
                         page: Annotated[int, Query(ge=1, le=1000)] = 1,
                         par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    with _moteur().connect() as c:
        lignes, total = repo.conversations_admin(c, None if qui == "tous" else qui, promoteur, visiteur, q,
                                                 par_page, (page - 1) * par_page, avis)
    return {"conversations": lignes, "total": total, "page": page, "par_page": par_page,
            "conservation_visiteurs_jours": get_settings().conservation_visiteurs_jours}


@router.get("/conversations/{cid}")
def lire_conversation(cid: Annotated[str, Path(pattern=_UUID)], compte: Connecte) -> dict:
    with _moteur().connect() as c:
        d = repo.conversation_admin(c, cid)
    if d is None:
        raise HTTPException(status_code=404, detail={"code": "conversation_introuvable"})
    return d


@router.post("/conversations/{cid}/fiche")
def generer_fiche(cid: Annotated[str, Path(pattern=_UUID)], compte: Connecte) -> dict:
    """Fiche promoteur estimée par l'IA (migration 0018) : un appel au modèle à chaque clic, résultat gardé."""
    from app.admin import parametres as params
    from app.conversation import fiche
    with _moteur().connect() as c:
        d = repo.conversation_admin(c, cid)
    if d is None:
        raise HTTPException(status_code=404, detail={"code": "conversation_introuvable"})
    s = params.effectifs(get_settings())
    cle = s.gemini_api_key.get_secret_value()
    if not cle:          # la fiche utilise l'API Gemini (moteur retenu le 28/11) ; le modèle local n'est pas branché ici
        raise HTTPException(status_code=503, detail={"code": "cle_gemini_absente"})
    from google import genai
    client = genai.Client(api_key=cle)
    modeles = list(dict.fromkeys([s.gemini_model, *[m.strip() for m in s.gemini_fallback_models.split(",") if m.strip()]]))
    try:
        f, modele = fiche.generer(d["messages"], client, modeles)
    except fiche.FicheIndisponible as exc:
        raise HTTPException(status_code=422 if exc.code == "conversation_vide" else 503, detail={"code": exc.code})
    _ecrire(lambda c: repo.enregistrer_fiche(c, compte.identifiant, cid, f, len(d["messages"]), modele))
    return {"fiche": f, "messages_lus": len(d["messages"]), "modele": modele, "a_jour": True}


# ---------- apprentissage contrôlé (migration 0020, cas d'utilisation 12) ----------

class Annulation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    raison: str = Field(min_length=3, max_length=500)
    bloquer: bool = False


class ParametreApprentissage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    valeur: float = Field(gt=0, le=1000)


@router.get("/apprentissage")
def lire_apprentissage(compte: Connecte,
                       statut: Literal["propose", "publie", "rejete", "annule", "bloque"] | None = None,
                       page: Annotated[int, Query(ge=1, le=1000)] = 1,
                       par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    """Journal de ce qui est appris, rejeté ou annulé, avec preuves et contrôles ; seuils ; alertes de la dernière
    passe ; avis négatifs récents."""
    from app.apprentissage import chaine
    with _moteur().connect() as c:
        vue = repo.apprentissage_vue(c, statut, par_page, (page - 1) * par_page)
    return vue | {"page": page, "par_page": par_page, "chaine": chaine.etat()}


@router.post("/apprentissage/lancer", status_code=202)
def lancer_apprentissage(compte: Connecte) -> dict:
    from app.apprentissage import chaine
    lance = chaine.lancer_si_du(force=True)
    return {"lance": lance, "chaine": chaine.etat()}


@router.post("/apprentissage/{candidat_id}/annuler")
def annuler_apprentissage(candidat_id: Annotated[int, Path(ge=1)], corps: Annulation, compte: Connecte) -> dict:
    """Annuler un apprentissage publié (synonyme désactivé, point Qdrant retiré), ou bloquer une proposition."""
    from app.apprentissage import chaine, publication

    def faire(c):
        qdrant = None
        from sqlalchemy import text
        typ = c.execute(text("SELECT type, statut FROM assistant.apprentissage_candidats WHERE id = :i"),
                        {"i": candidat_id}).first()
        if typ and typ[0] == "connaissance" and typ[1] == "publie":
            qdrant = chaine._qdrant()
        r = publication.annuler(c, candidat_id, compte.identifiant, corps.raison, corps.bloquer, qdrant)
        repo.journaliser(c, compte.identifiant, "bloquer" if corps.bloquer else "annuler", "apprentissage",
                         candidat_id, None, {"raison": corps.raison})
        return r
    try:
        return _ecrire(faire)
    except publication.AnnulationImpossible as exc:
        raise HTTPException(status_code=404 if exc.code == "candidat_introuvable" else 409, detail={"code": exc.code})


@router.put("/apprentissage/parametres/{cle}")
def modifier_parametre_apprentissage(cle: Annotated[str, Path(pattern=r"^[a-z_]{3,40}$")], corps: ParametreApprentissage,
                                     compte: Connecte) -> dict:
    try:
        r = _ecrire(lambda c: repo.modifier_parametre_apprentissage(c, compte.identifiant, cle, corps.valeur))
    except HTTPException as exc:
        if exc.status_code == 409:          # contrainte de la base (bornes du paramètre)
            raise HTTPException(status_code=422, detail={"code": "valeur_refusee"})
        raise
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "parametre_inconnu"})
    return r


@router.get("/promoteurs")
def lister_promoteurs(compte: Connecte, q: Annotated[str | None, Query(max_length=100)] = None,
                      page: Annotated[int, Query(ge=1, le=1000)] = 1,
                      par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    with _moteur().connect() as c:
        lignes, total = repo.promoteurs_admin(c, q, par_page, (page - 1) * par_page)
    return {"promoteurs": lignes, "total": total, "page": page, "par_page": par_page}


class EtatPromoteur(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actif: bool


@router.patch("/promoteurs/{promoteur_id}")
def modifier_promoteur(promoteur_id: int, corps: EtatPromoteur, compte: Connecte) -> dict:
    r = _ecrire(lambda c: repo.activer_promoteur(c, compte.identifiant, promoteur_id, corps.actif))
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "promoteur_introuvable"})
    return r


@router.get("/visiteurs")
def lister_visiteurs(compte: Connecte, page: Annotated[int, Query(ge=1, le=1000)] = 1,
                     par_page: Annotated[int, Query(ge=5, le=100)] = 25) -> dict:
    jours = get_settings().conservation_visiteurs_jours
    with _moteur().connect() as c:
        lignes, total = repo.visiteurs_admin(c, par_page, (page - 1) * par_page, jours)
    return {"visiteurs": lignes, "total": total, "page": page, "par_page": par_page, "conservation_visiteurs_jours": jours}


# ---------- lieux de dépôt : brouillon, puis publication ----------

_CODE_PARCOURS = r"^[a-z][a-z0-9_-]{1,60}$"


class Lieu(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    texte: str = Field(min_length=3, max_length=500)
    url: str | None = Field(default=None, max_length=500, pattern=r"^https?://[^\s<>\"]+$")


class Lieux(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lieux: list[Lieu] = Field(max_length=10)


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: str = Field(min_length=3, max_length=300)


def _lieux_dits_par_dalila(service: str, parcours: str) -> list[str]:
    """Ce que l'outil `demarche` donne aujourd'hui (version publiée : lieux saisis puis phrases de la fiche)."""
    from app.processing.registre import executer
    d = executer("demarche", {"service": service}).donnees
    return next((list(p.lieu_depot) for p in (d.parcours if d else []) if p.code == parcours), [])


def _depot(fonction, code: str):
    try:
        r = _ecrire(fonction)
    except repo.BrouillonImport:
        raise HTTPException(status_code=409, detail={"code": "brouillon_import_en_attente"})
    except repo.SansVersionPubliee:
        raise HTTPException(status_code=409, detail={"code": "aucune_version_publiee"})
    except repo.AucunBrouillon:
        raise HTTPException(status_code=409, detail={"code": "aucun_brouillon"})
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "demarche_introuvable"})
    return r | {"dalila_dit": _lieux_dits_par_dalila(r["service"], code)}


@router.get("/parcours/{code}/depot")
def lire_depot(code: Annotated[str, Path(pattern=_CODE_PARCOURS)], compte: Connecte) -> dict:
    with _moteur().connect() as c:
        r = repo.depot(c, code)
    if r is None:
        raise HTTPException(status_code=404, detail={"code": "demarche_introuvable"})
    return r | {"dalila_dit": _lieux_dits_par_dalila(r["service"], code)}


@router.put("/parcours/{code}/depot")
def ecrire_depot(code: Annotated[str, Path(pattern=_CODE_PARCOURS)], corps: Lieux, compte: Connecte) -> dict:
    lieux = [l.model_dump() for l in corps.lieux]
    if len({l["texte"].casefold() for l in lieux}) != len(lieux):
        raise HTTPException(status_code=422, detail={"code": "lieu_en_double"})
    return _depot(lambda c: repo.enregistrer_lieux(c, compte.identifiant, code, lieux), code)


@router.post("/parcours/{code}/publier")
def publier_depot(code: Annotated[str, Path(pattern=_CODE_PARCOURS)], corps: Publication, compte: Connecte) -> dict:
    return _depot(lambda c: repo.publier_brouillon(c, compte.identifiant, code, corps.source), code)


@router.delete("/parcours/{code}/brouillon")
def abandonner_depot(code: Annotated[str, Path(pattern=_CODE_PARCOURS)], compte: Connecte) -> dict:
    return _depot(lambda c: repo.abandonner_brouillon(c, compte.identifiant, code), code)


# ---------- moteur du LLM ----------

class Moteur(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llm_moteur: str = Field(pattern=r"^(ollama|gemini)$")
    ollama_model: str | None = Field(default=None, max_length=120, pattern=r"^[A-Za-z0-9._:/-]+$")
    gemini_model: str | None = Field(default=None, max_length=120, pattern=r"^[A-Za-z0-9._-]+$")


def _modeles_locaux(url: str) -> list[dict] | None:
    """Modèles installés dans Ollama (serveur local) ; None s'il ne répond pas."""
    try:
        r = httpx.get(f"{url.rstrip('/')}/api/tags", timeout=2.0)
        r.raise_for_status()
        return [{"nom": m.get("name"), "taille": m.get("size"), "modifie_le": m.get("modified_at")}
                for m in r.json().get("models", [])][:50]
    except (httpx.HTTPError, ValueError):
        return None


@router.get("/moteur")
def lire_moteur(compte: Connecte) -> dict:
    s = get_settings()
    e = params.effectifs(s)
    with _moteur().connect() as c:
        enregistres = repo.parametres(c)
    locaux = _modeles_locaux(s.ollama_url)
    return {"llm_moteur": e.llm_moteur, "ollama_model": e.ollama_model, "gemini_model": e.gemini_model,
            "cle_gemini_presente": bool(s.gemini_api_key.get_secret_value()),
            "ollama_joignable": locaux is not None, "modeles_locaux": locaux or [],
            "enregistre": enregistres}


@router.put("/moteur")
def ecrire_moteur(corps: Moteur, compte: Connecte) -> dict:
    valeurs = {k: v for k, v in corps.model_dump().items() if v}
    if corps.llm_moteur == "ollama" and not (corps.ollama_model or params.effectifs(get_settings()).ollama_model):
        raise HTTPException(status_code=422, detail={"code": "ollama_model_absent"})
    _ecrire(lambda c: repo.ecrire_parametres(c, compte.identifiant, valeurs))
    try:                      # les conversations du banc repartent avec le nouveau moteur
        from app.api import banc
        banc.vider_sessions()
    except ImportError:
        pass
    from app.conversation import agent          # celles de la bulle aussi (reprises depuis la base)
    agent.vider()
    return lire_moteur(compte)


# ---------- journal ----------

@router.get("/journal")
def lire_journal(compte: Connecte, page: Annotated[int, Query(ge=1, le=10000)] = 1,
                 par_page: Annotated[int, Query(ge=5, le=100)] = 30) -> dict:
    with _moteur().connect() as c:
        lignes, total = repo.journal(c, par_page, (page - 1) * par_page)
    return {"journal": lignes, "total": total, "page": page, "par_page": par_page}
