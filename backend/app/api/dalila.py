"""API de la bulle Dalila affichée sur le site de l'AFI (/api/dalila).

Application FastAPI séparée, montée sur /api/dalila : elle seule accepte les appels venus du site (CORS limité
aux origines de SITE_ORIGINES) ; l'espace admin et les autres routes restent fermés aux autres origines.

Sécurité :
- visiteur sans compte : cookie anonyme HttpOnly (la base garde l'empreinte SHA-256 du jeton) ;
- promoteur : inscription et connexion par e-mail + mot de passe (empreinte scrypt), session dans un cookie HttpOnly ;
- toute requête qui modifie exige l'en-tête `X-Dalila: 1` (une autre origine ne peut pas l'envoyer sans CORS) ;
- une conversation n'est lue, écrite ou supprimée que par son propriétaire ;
- nombre de messages borné par visiteur et par adresse (coût du LLM), tentatives de connexion bornées ;
- données personnelles reconnues retirées du message avant le LLM et avant l'enregistrement.

Pas de `from __future__ import annotations` : FastAPI lit les types réels des paramètres.
"""
import json
import logging
import re
from pathlib import Path
from typing import Annotated, Literal

import psycopg
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.admin import securite
from app.config import get_settings
from app.db import EcritureIndisponible, get_engine, get_engine_ecriture
from app.processing.formulaire import DemandeRefusee, envoyer_demande
from app.processing.schemas import EnvoiDemande
from app.repositories import conversations as repo
from app.repositories.assistant import titres_parcours

log = logging.getLogger(__name__)
COOKIE_SESSION = "dalila_session"
COOKIE_VISITEUR = "dalila_visiteur"
CHEMIN_COOKIES = "/api/dalila"
_UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
_ACCORD = Path(__file__).resolve().parents[1] / "conversation" / "comptes.json"


def accord() -> dict:
    return json.loads(_ACCORD.read_text(encoding="utf-8"))


def memoire_permise(version: str | None) -> bool:
    """La mémoire du promoteur exige un accord accepté qui la mentionne (comptes.json, `memoire_versions`)."""
    return bool(version) and version in accord().get("memoire_versions", [])


# ---------- modèles ----------

class Inscription(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=6, max_length=254)
    mot_de_passe: str = Field(min_length=10, max_length=200)
    nom: str | None = Field(default=None, max_length=80)
    accord_version: str = Field(min_length=4, max_length=40)


class Connexion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=254)
    mot_de_passe: str = Field(min_length=1, max_length=200)


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=500)          # F01 : 500 caractères au plus


class Accord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    accord_version: str = Field(min_length=4, max_length=40)


class Avis(BaseModel):
    """Avis sur une réponse (migration 0019) : utile (1) ou pas utile (-1), raison et commentaire facultatifs."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    valeur: Literal[1, -1]
    raison: Literal["pas_compris", "information_fausse", "incomplete", "autre"] | None = None
    commentaire: str | None = Field(default=None, max_length=300)


def _relancer_apprentissage() -> None:
    """Chaîne d'apprentissage en arrière-plan, au plus une fois par période (jamais bloquante pour la bulle)."""
    try:
        from app.apprentissage import chaine
        chaine.lancer_si_du()
    except Exception as exc:                 # l'apprentissage ne doit jamais casser une réponse
        log.warning("apprentissage : relance impossible (%s)", type(exc).__name__)


# ---------- application ----------

def creer_app(origines: list[str]) -> FastAPI:
    s = get_settings()
    limite_messages = securite.LimiteTentatives(maximum=s.bulle_messages_max, fenetre_s=s.bulle_fenetre_minutes * 60)
    limite_connexion = securite.LimiteTentatives()
    limite_avis = securite.LimiteTentatives(maximum=60, fenetre_s=3600)     # avis par personne et par heure
    sous = FastAPI(title="Dalila — bulle du site", docs_url=None, redoc_url=None, openapi_url=None)
    sous.add_middleware(CORSMiddleware, allow_origins=origines, allow_credentials=True,
                        allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type", "X-Dalila"],
                        max_age=600)
    sous.state.limite_messages, sous.state.limite_connexion = limite_messages, limite_connexion

    def moteur():
        try:
            return get_engine_ecriture()
        except EcritureIndisponible:
            raise HTTPException(status_code=503, detail={"code": "bulle_non_configuree"})

    def ecrire(fonction):
        try:
            with moteur().begin() as c:
                return fonction(c)
        except SQLAlchemyError as exc:
            log.warning("bulle : erreur de base %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail={"code": "base_indisponible"})

    def anti_csrf(request: Request, x_dalila: Annotated[str | None, Header()] = None) -> None:
        if request.method not in ("GET", "HEAD", "OPTIONS") and x_dalila != "1":
            raise HTTPException(status_code=403, detail={"code": "en_tete_absent"})

    sous.router.dependencies.append(Depends(anti_csrf))

    def poser_cookie(response: Response, nom: str, valeur: str, jours: float) -> None:
        response.set_cookie(nom, valeur, httponly=True, samesite="lax", secure=get_settings().dalila_cookie_securise,
                            path=CHEMIN_COOKIES, max_age=int(jours * 86400))

    class Qui:
        def __init__(self, promoteur: dict | None, visiteur_id: int | None, jeton_visiteur: str | None):
            self.promoteur, self.visiteur_id, self.jeton_visiteur = promoteur, visiteur_id, jeton_visiteur

        @property
        def promoteur_id(self) -> int | None:
            return self.promoteur["id"] if self.promoteur else None

    def qui(response: Response, creer: bool, dalila_session: str | None, dalila_visiteur: str | None) -> Qui:
        """Promoteur connecté (cookie de session) et visiteur de ce navigateur (créé si `creer`)."""
        s = get_settings()

        def lire(c):
            promoteur = None
            if dalila_session and len(dalila_session) <= 100:
                promoteur = repo.session_valide(c, securite.empreinte_jeton(dalila_session))
            jeton = dalila_visiteur if dalila_visiteur and len(dalila_visiteur) <= 100 else None
            vid = repo.visiteur(c, securite.empreinte_jeton(jeton), creer=False) if jeton else None
            if vid is None and creer and promoteur is None:
                jeton = securite.nouveau_jeton()
                vid = repo.visiteur(c, securite.empreinte_jeton(jeton), creer=True)
                poser_cookie(response, COOKIE_VISITEUR, jeton, s.conservation_visiteurs_jours)
            return Qui(promoteur, vid, jeton)
        return ecrire(lire)

    def compte_public(p: dict | None) -> dict | None:
        if not p:
            return None
        return {"email": p["email"], "nom": p.get("nom_affiche"), "memoire": memoire_permise(p.get("accord_version")),
                "accord_a_jour": p.get("accord_version") == accord()["version"]}

    def memoire_de(promoteur: dict | None, exclue: str | None):
        """Fonction qui construit la mémoire de ce promoteur (None : pas de compte, ou accord sans mémoire)."""
        if not promoteur or not memoire_permise(promoteur.get("accord_version")):
            return None

        def construire() -> str:
            from app.conversation import memoire
            with moteur().connect() as c, get_engine().connect() as lecture:
                return memoire.construire(c, lecture, promoteur["id"], exclue)
        return construire

    # ---------- état, comptes ----------

    @sous.get("/etat")
    def etat(response: Response, dalila_session: Annotated[str | None, Cookie()] = None,
             dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        from app.admin import parametres as params
        from app.banc.gemini import moteur_pret
        q = qui(response, False, dalila_session, dalila_visiteur)
        a = accord()
        return {"pret": moteur_pret(params.effectifs(get_settings())) is None, "compte": compte_public(q.promoteur),
                "accord": {"version": a["version"], "textes": a["textes"]},
                "conservation_visiteurs_jours": get_settings().conservation_visiteurs_jours}

    def connecter(response: Response, promoteur: dict, visiteur_id: int | None) -> dict:
        jeton = securite.nouveau_jeton()
        jours = get_settings().promoteur_session_jours

        def ouvrir(c):
            repo.ouvrir_session(c, promoteur["id"], securite.empreinte_jeton(jeton), jours)
            return repo.rattacher(c, visiteur_id, promoteur["id"]) if visiteur_id else 0
        rattachees = ecrire(ouvrir)
        poser_cookie(response, COOKIE_SESSION, jeton, jours)
        return {"compte": compte_public(promoteur), "conversations_rattachees": rattachees}

    @sous.post("/inscription", status_code=201)
    def inscription(corps: Inscription, request: Request, response: Response,
                    dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        email = corps.email.lower()
        if not _EMAIL.match(email):
            raise HTTPException(status_code=422, detail={"code": "email_invalide"})
        if corps.accord_version != accord()["version"]:
            raise HTTPException(status_code=422, detail={"code": "accord_requis"})
        cle = f"ip:{request.client.host if request.client else '?'}"
        if limite_connexion.bloque(cle):
            raise HTTPException(status_code=429, detail={"code": "trop_de_tentatives"})
        limite_connexion.echec(cle)          # inscriptions comptées comme des tentatives (anti-création en masse)
        empreinte = securite.hacher_mot_de_passe(corps.mot_de_passe)
        try:
            pid = ecrire(lambda c: repo.creer_promoteur(c, email, corps.nom or None, empreinte, corps.accord_version))
        except repo.EmailDejaPris:
            raise HTTPException(status_code=409, detail={"code": "email_deja_inscrit"})
        q = qui(response, False, None, dalila_visiteur)
        return connecter(response, {"id": pid, "email": email, "nom_affiche": corps.nom or None,
                                    "accord_version": corps.accord_version}, q.visiteur_id)

    @sous.post("/connexion")
    def connexion(corps: Connexion, request: Request, response: Response,
                  dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        email = corps.email.lower()
        cles = (f"ip:{request.client.host if request.client else '?'}", f"email:{email}")
        if limite_connexion.bloque(*cles):
            raise HTTPException(status_code=429, detail={"code": "trop_de_tentatives"})
        with moteur().connect() as c:
            p = repo.promoteur_par_email(c, email)
        ok = securite.verifier_mot_de_passe(corps.mot_de_passe, p["mot_de_passe"] if p else None)
        if not ok or not p["actif"]:
            limite_connexion.echec(*cles)
            raise HTTPException(status_code=401, detail={"code": "identifiants_invalides"})
        limite_connexion.reussite(*cles)
        q = qui(response, False, None, dalila_visiteur)
        return connecter(response, p, q.visiteur_id)

    @sous.post("/deconnexion")
    def deconnexion(response: Response, dalila_session: Annotated[str | None, Cookie()] = None) -> dict:
        if dalila_session and len(dalila_session) <= 100:
            ecrire(lambda c: repo.fermer_session(c, securite.empreinte_jeton(dalila_session)))
        response.delete_cookie(COOKIE_SESSION, path=CHEMIN_COOKIES)
        return {"ok": True}

    # ---------- mémoire du promoteur (cahier F03, cas 10 ; migration 0021) ----------

    def promoteur_requis(response: Response, dalila_session: str | None) -> dict:
        q = qui(response, False, dalila_session, None)
        if q.promoteur is None:
            raise HTTPException(status_code=401, detail={"code": "compte_requis"})
        return q.promoteur

    @sous.post("/accord")
    def accepter_accord(corps: Accord, response: Response, dalila_session: Annotated[str | None, Cookie()] = None) -> dict:
        """Un compte existant accepte le texte actuel (par exemple celui qui ajoute la mémoire)."""
        p = promoteur_requis(response, dalila_session)
        if corps.accord_version != accord()["version"]:
            raise HTTPException(status_code=422, detail={"code": "accord_requis"})
        ecrire(lambda c: repo.accepter_accord(c, p["id"], corps.accord_version))
        return {"compte": compte_public(p | {"accord_version": corps.accord_version})}

    @sous.get("/memoire")
    def lire_memoire(response: Response, dalila_session: Annotated[str | None, Cookie()] = None) -> dict:
        """« Ce que Dalila retient de moi » : le texte exact joint au modèle au début d'une nouvelle conversation."""
        p = promoteur_requis(response, dalila_session)
        construire = memoire_de(p, None)
        if construire is None:
            return {"active": False, "memoire": None}
        try:
            texte = construire()
        except SQLAlchemyError as exc:
            log.warning("bulle : mémoire, erreur de base %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail={"code": "base_indisponible"})
        return {"active": True, "memoire": texte or None}

    # ---------- conversations ----------

    @sous.get("/conversations")
    def lister(response: Response, dalila_session: Annotated[str | None, Cookie()] = None,
               dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        q = qui(response, False, dalila_session, dalila_visiteur)
        if q.promoteur is None and q.visiteur_id is None:
            return {"conversations": [], "compte": None}
        with moteur().connect() as c:
            return {"conversations": repo.conversations(c, q.promoteur_id, q.visiteur_id),
                    "compte": compte_public(q.promoteur)}

    @sous.post("/conversations", status_code=201)
    def nouvelle(response: Response, dalila_session: Annotated[str | None, Cookie()] = None,
                 dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        q = qui(response, True, dalila_session, dalila_visiteur)
        cid = ecrire(lambda c: repo.creer_conversation(c, q.promoteur_id, None if q.promoteur else q.visiteur_id))
        return {"id": cid}

    def charger(cid: str, q) -> tuple[dict, list[dict]]:
        with moteur().connect() as c:
            conv = repo.conversation(c, cid, q.promoteur_id, q.visiteur_id)
            if conv is None:
                raise HTTPException(status_code=404, detail={"code": "conversation_introuvable"})
            return conv, repo.messages(c, cid)

    @sous.get("/conversations/{cid}")
    def lire(cid: str, response: Response,
             dalila_session: Annotated[str | None, Cookie()] = None,
             dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        if not re.match(_UUID, cid):
            raise HTTPException(status_code=404, detail={"code": "conversation_introuvable"})
        from app.banc.sources import sources_affichables
        conv, msgs = charger(cid, qui(response, False, dalila_session, dalila_visiteur))
        return {"conversation": conv, "messages": [{k: v for k, v in m.items() if k != "controle_ok"}
                                                   | {"sources": sources_affichables(m.get("sources"))} for m in msgs]}

    @sous.post("/conversations/{cid}/messages")
    def envoyer(cid: str, corps: Message, request: Request, response: Response,
                dalila_session: Annotated[str | None, Cookie()] = None,
                dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        from app.conversation import agent
        if not re.match(_UUID, cid):
            raise HTTPException(status_code=404, detail={"code": "conversation_introuvable"})
        q = qui(response, False, dalila_session, dalila_visiteur)
        conv, historique = charger(cid, q)
        cles = (f"ip:{request.client.host if request.client else '?'}",
                f"promoteur:{q.promoteur_id}" if q.promoteur else f"visiteur:{q.visiteur_id}")
        if limite_messages.bloque(*cles):
            raise HTTPException(status_code=429, detail={"code": "trop_de_messages"})
        limite_messages.echec(*cles)
        try:
            tour = agent.poser(cid, historique, corps.message, memoire=memoire_de(q.promoteur, cid))
        except agent.MoteurIndisponible as exc:
            raise HTTPException(status_code=503, detail={"code": exc.code})
        if tour.technique:
            code = "delai_depasse" if tour.reponse.startswith("[arrêt") else "modele_indisponible"
            raise HTTPException(status_code=503, detail={"code": code})
        from app.apprentissage.signaux import signaux_du_tour

        def enregistrer(c):
            _q, rid = repo.ajouter_echange(c, cid, {
                "role": "utilisateur", "texte": tour.question_masquee, "langue": tour.langue,
                "donnees_masquees": tour.donnees_masquees, "outils": agent.resume_appels(tour.appels)}, {
                "role": "dalila", "texte": tour.reponse, "langue": tour.langue, "sources": tour.sources,
                "a_confirmer": tour.a_confirmer, "controle_ok": tour.controle_ok, "duree_ms": tour.duree_ms,
                "modele": tour.modele})
            # Signaux d'apprentissage du tour (migration 0020) : comptés plus tard, n'apprennent rien seuls.
            repo.ajouter_signaux(c, cid, rid, repo.personne(q.promoteur_id, q.visiteur_id), signaux_du_tour(tour.appels))
            return rid
        rid = ecrire(enregistrer)
        _relancer_apprentissage()
        from app.conversation.carte import action_carte
        try:
            carte = action_carte(tour.appels)
        except SQLAlchemyError:          # la carte est un plus : jamais une panne de la réponse
            carte = None
        return {"reponse": tour.reponse, "message_id": rid, "carte": carte, "sources": tour.sources, "a_confirmer": tour.a_confirmer,
                "donnees_masquees": list(tour.donnees_masquees), "duree_s": round(tour.duree_ms / 1000, 1),
                "conversation": {"id": cid, "titre": conv["titre"] or " ".join(tour.question_masquee.split())[:120]}}

    # ---------- avis sur une réponse (migration 0019, cas d'utilisation 8) ----------

    def avis_cible(cid: str, mid: int, response: Response, dalila_session, dalila_visiteur):
        if not re.match(_UUID, cid) or not 1 <= mid <= 2**62:
            raise HTTPException(status_code=404, detail={"code": "message_introuvable"})
        q = qui(response, False, dalila_session, dalila_visiteur)
        cle = f"promoteur:{q.promoteur_id}" if q.promoteur else f"visiteur:{q.visiteur_id}"
        if limite_avis.bloque(cle):
            raise HTTPException(status_code=429, detail={"code": "trop_d_avis"})
        limite_avis.echec(cle)
        charger(cid, q)                                  # 404 si la conversation n'est pas à cette personne
        return q

    @sous.put("/conversations/{cid}/messages/{mid}/avis")
    def donner_avis(cid: str, mid: int, corps: Avis, response: Response,
                    dalila_session: Annotated[str | None, Cookie()] = None,
                    dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        """Pouce levé ou baissé, raison et commentaire facultatifs (données personnelles retirées du commentaire).
        Un avis négatif devient un signal d'apprentissage ; il ne change rien à lui seul."""
        from app.apprentissage.signaux import propre
        from app.processing.confidentialite import masquer
        q = avis_cible(cid, mid, response, dalila_session, dalila_visiteur)
        m = masquer(corps.commentaire) if corps.commentaire else None
        commentaire = " ".join(m.texte.split())[:300] if m and m.texte.strip() else None
        raison = corps.raison if corps.valeur == -1 else None

        def ecrire_avis(c):
            if not repo.est_reponse(c, cid, mid):
                raise HTTPException(status_code=404, detail={"code": "message_introuvable"})
            repo.donner_avis(c, cid, mid, corps.valeur, raison, commentaire, list(m.types) if m else [])
            if corps.valeur == -1:
                question = propre(repo.question_avant(c, cid, mid))
                if question:
                    repo.ajouter_signaux(c, cid, mid, repo.personne(q.promoteur_id, q.visiteur_id), [{
                        "type": "avis_negatif", "expression": question,
                        "detail": {k: v for k, v in {"raison": raison, "commentaire": bool(commentaire)}.items() if v}}])
        ecrire(ecrire_avis)
        _relancer_apprentissage()
        return {"valeur": corps.valeur, "raison": raison, "commentaire": commentaire,
                "donnees_masquees": list(m.types) if m else []}

    @sous.delete("/conversations/{cid}/messages/{mid}/avis")
    def retirer_avis(cid: str, mid: int, response: Response,
                     dalila_session: Annotated[str | None, Cookie()] = None,
                     dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        avis_cible(cid, mid, response, dalila_session, dalila_visiteur)
        ecrire(lambda c: repo.retirer_avis(c, cid, mid))
        return {"ok": True}

    # ---------- formulaires déposés par un promoteur connecté (migration 0016) ----------

    @sous.post("/demandes", status_code=201)
    def deposer(demande: EnvoiDemande, response: Response,
                dalila_session: Annotated[str | None, Cookie()] = None) -> dict:
        """Même envoi que la page formulaire (POST /api/demandes), rattaché au compte de la session. Ce n'est pas le
        dépôt officiel ; rien n'est envoyé sans le clic de l'investisseur (BF11)."""
        q = qui(response, False, dalila_session, None)
        if q.promoteur is None:
            raise HTTPException(status_code=401, detail={"code": "compte_requis"})
        cle = f"depot:{q.promoteur_id}"                  # même borne que les messages (envois en masse)
        if limite_messages.bloque(cle):
            raise HTTPException(status_code=429, detail={"code": "trop_de_messages"})
        limite_messages.echec(cle)
        try:
            envoyee = envoyer_demande(demande, promoteur_id=q.promoteur_id)
        except DemandeRefusee as exc:
            raise HTTPException(status_code=422, detail={"code": exc.code, "champ": exc.champ})
        except EcritureIndisponible:
            raise HTTPException(status_code=503, detail={"code": "envoi_indisponible"})
        except DBAPIError as exc:
            if isinstance(exc.orig, psycopg.errors.RaiseException):      # refus du déclencheur de contrôle
                raise HTTPException(status_code=422, detail={"code": "champ_refuse", "champ": None})
            log.warning("bulle : dépôt d'une demande, erreur de base %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail={"code": "base_indisponible"})
        return envoyee.model_dump(mode="json") | {"compte": compte_public(q.promoteur)}

    @sous.get("/demandes")
    def lister_demandes(response: Response, dalila_session: Annotated[str | None, Cookie()] = None) -> dict:
        """« Mes demandes » : référence, démarche, date, consultée ou non par l'AFI ; jamais le contenu."""
        q = qui(response, False, dalila_session, None)
        if q.promoteur is None:
            raise HTTPException(status_code=401, detail={"code": "compte_requis"})
        with moteur().connect() as c:
            lignes = repo.mes_demandes(c, q.promoteur_id)
        try:
            with get_engine().connect() as c:
                titres = titres_parcours(c, list({l["parcours_id"] for l in lignes}))
        except SQLAlchemyError:
            titres = {}
        return {"demandes": [{"reference": l["reference"], "langue": l["langue"], "lots": l["lots"],
                              "envoyee_le": l["envoyee_le"], "consultee": l["consultee_le"] is not None,
                              **titres.get(l["parcours_id"], {"parcours": None, "service": None})} for l in lignes]}

    @sous.delete("/conversations/{cid}")
    def supprimer(cid: str, response: Response, dalila_session: Annotated[str | None, Cookie()] = None,
                  dalila_visiteur: Annotated[str | None, Cookie()] = None) -> dict:
        from app.conversation import agent
        if not re.match(_UUID, cid):
            raise HTTPException(status_code=404, detail={"code": "conversation_introuvable"})
        q = qui(response, False, dalila_session, dalila_visiteur)
        if not ecrire(lambda c: repo.supprimer_conversation(c, cid, q.promoteur_id, q.visiteur_id)):
            raise HTTPException(status_code=404, detail={"code": "conversation_introuvable"})
        agent.oublier(cid)
        return {"ok": True}

    # ---------- voix (BF7-BF9) : relais vers le service « langues et voix » ----------
    # Le texte reconnu est rendu à la bulle, qui l'affiche dans le champ : il n'est envoyé qu'au clic (BF7).
    # L'audio n'est jamais enregistré. Coût : calcul local (Whisper, Piper), borné par adresse.
    limite_voix = securite.LimiteTentatives(maximum=120, fenetre_s=3600)

    def borne_voix(request: Request) -> None:
        cle = f"ip:{request.client.host if request.client else '?'}"
        if limite_voix.bloque(cle):
            raise HTTPException(status_code=429, detail={"code": "trop_de_messages"})
        limite_voix.echec(cle)

    @sous.get("/voix/etat")
    def voix_etat() -> dict:
        from app.langue import client as langue
        e = langue.etat()
        return {"disponible": bool(e.get("disponible"))}

    @sous.post("/voix/transcrire")
    async def voix_transcrire(request: Request) -> dict:
        from app.langue import client as langue
        if int(request.headers.get("content-length") or 0) > langue.TAILLE_AUDIO_MAX:
            raise HTTPException(status_code=413, detail={"code": "audio_trop_long"})
        borne_voix(request)
        audio = await request.body()
        if len(audio) > langue.TAILLE_AUDIO_MAX:
            raise HTTPException(status_code=413, detail={"code": "audio_trop_long"})
        try:
            r = langue.transcrire(audio, request.headers.get("content-type", ""), "auto")
        except langue.AucuneParole:
            return {"texte": "", "langue": None}                    # la bulle affiche « rien entendu »
        except ValueError:
            raise HTTPException(status_code=422, detail={"code": "audio_invalide"})
        except langue.ServiceLangueIndisponible:
            raise HTTPException(status_code=503, detail={"code": "voix_indisponible"})
        return {"texte": r.get("texte", ""), "langue": r.get("langue")}

    class Lecture(BaseModel):
        model_config = ConfigDict(extra="forbid")
        texte: str = Field(min_length=1, max_length=4000)

    @sous.post("/voix/lire")
    def voix_lire(corps: Lecture, request: Request) -> dict:
        from app.langue import client as langue
        borne_voix(request)
        try:
            return langue.lire(corps.texte, None)
        except ValueError:
            raise HTTPException(status_code=422, detail={"code": "texte_vide"})
        except langue.ServiceLangueIndisponible:
            raise HTTPException(status_code=503, detail={"code": "voix_indisponible"})

    return sous
