"""Routes d'authentification et de gestion des comptes (contrat : docs/contrats/api.md, 2, 3 et 6).

- publiques : connexion, rafraîchissement, déconnexion, clés publiques (JWKS) ;
- profils de démonstration : enregistrées **seulement** si `SGA_ENV=dev` et `SGA_DEMO_SELECTOR=1`
  (hors développement la route n'existe pas : 404) ;
- socle : `/moi` ; AUD : comptes, révocation, revue des accès.
Les jetons voyagent dans des cookies `HttpOnly`, `SameSite=Strict`, `Secure` hors développement.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi import Path as ParametreChemin
from pydantic import BaseModel, Field

from sga.auth.cles import Cles
from sga.auth.comptes import GestionComptes
from sga.auth.controle import Controleur
from sga.auth.cookies import COOKIE_ACCES, COOKIE_SESSION
from sga.auth.erreurs import ErreurApi
from sga.auth.modele import Jetons
from sga.auth.service import AuthService
from sga.auth.stockage import Stockage
from sga.auth.wiring import (
    cookies_securises,
    get_cles,
    get_controleur,
    get_gestion,
    get_service,
    get_stockage,
)
from sga.pdp.acces.modele import Principal
from sga.pep.entry import current_principal, jeton_de

CAMPAGNE = r"^\d{4}-T[1-4]$"  # ex. 2027-T1


def _poser_cookies(reponse: Response, jetons: Jetons, secure: bool, maintenant) -> None:
    commun = {"httponly": True, "secure": secure, "samesite": "strict"}
    reponse.set_cookie(
        COOKIE_ACCES, jetons.acces, path="/",
        max_age=int((jetons.acces_expire_le - maintenant).total_seconds()), **commun,
    )  # fmt: skip
    reponse.set_cookie(
        COOKIE_SESSION, jetons.refresh, path="/auth",
        max_age=int((jetons.refresh_expire_le - maintenant).total_seconds()), **commun,
    )  # fmt: skip


def _effacer_cookies(reponse: Response) -> None:
    reponse.delete_cookie(COOKIE_ACCES, path="/")
    reponse.delete_cookie(COOKIE_SESSION, path="/auth")


def _ip(request: Request) -> str:
    return request.client.host if request.client else "inconnue"


class Connexion(BaseModel):
    login: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=1, max_length=256)


class ProfilDemo(BaseModel):
    sub: str = Field(min_length=1, max_length=64)


class Revocation(BaseModel):
    motif: str = Field(min_length=3, max_length=200)


class DecisionRevue(BaseModel):
    decision: str = Field(max_length=20)
    commentaire: str | None = Field(default=None, max_length=500)


# --- Authentification ------------------------------------------------------------
auth = APIRouter(tags=["authentification"])


@auth.post("/auth/connexion", status_code=204)
def connexion(
    corps: Connexion,
    request: Request,
    service: Annotated[AuthService, Depends(get_service)],
    secure: Annotated[bool, Depends(cookies_securises)],
) -> Response:
    jetons = service.connexion(corps.login, corps.mot_de_passe, _ip(request))
    reponse = Response(status_code=204)
    _poser_cookies(reponse, jetons, secure, service.horloge())
    return reponse


@auth.post("/auth/rafraichir", status_code=204)
def rafraichir(
    request: Request,
    service: Annotated[AuthService, Depends(get_service)],
    secure: Annotated[bool, Depends(cookies_securises)],
) -> Response:
    refresh = request.cookies.get(COOKIE_SESSION)
    if not refresh:
        raise ErreurApi(401, "session_invalide", "Session expirée ou invalide.")
    jetons = service.rafraichir(refresh)
    reponse = Response(status_code=204)
    _poser_cookies(reponse, jetons, secure, service.horloge())
    return reponse


@auth.post("/auth/deconnexion", status_code=204)
def deconnexion(
    request: Request,
    service: Annotated[AuthService, Depends(get_service)],
    controleur: Annotated[Controleur, Depends(get_controleur)],
) -> Response:
    try:  # un jeton d'accès expiré ne doit pas empêcher de se déconnecter
        sub = controleur.authentifier(jeton_de(request)).sub
    except ErreurApi:
        sub = None
    service.deconnexion(request.cookies.get(COOKIE_SESSION), sub)
    reponse = Response(status_code=204)
    _effacer_cookies(reponse)
    return reponse


@auth.get("/.well-known/jwks.json")
def jwks(cles: Annotated[Cles, Depends(get_cles)], reponse: Response) -> dict:
    reponse.headers["Cache-Control"] = "public, max-age=300"
    return cles.jwks()


# --- Profils de démonstration (SGA_ENV=dev) --------------------------------------------------
demo = APIRouter(tags=["démonstration (dev)"])


@demo.get("/auth/demo/profils")
def profils_demo(service: Annotated[AuthService, Depends(get_service)]) -> list[dict]:
    return [
        {"sub": c.sub, "nom": c.nom, "prenom": c.prenom, "famille": c.famille, "poste": c.poste,
         "produit": c.produit}
        for c in service.profils_demo()
    ]  # fmt: skip


@demo.post("/auth/demo/session", status_code=204)
def session_demo(
    corps: ProfilDemo,
    service: Annotated[AuthService, Depends(get_service)],
    secure: Annotated[bool, Depends(cookies_securises)],
) -> Response:
    jetons = service.session_demo(corps.sub)
    reponse = Response(status_code=204)
    _poser_cookies(reponse, jetons, secure, service.horloge())
    return reponse


# --- Socle commun ------------------------------------------------------------
socle = APIRouter(tags=["socle"])


@socle.get("/moi")
def moi(
    principal: Annotated[Principal, Depends(current_principal)],
    stockage: Annotated[Stockage, Depends(get_stockage)],
) -> dict:
    compte = stockage.compte(principal.sub)
    if compte is None:  # supprimé entre le contrôle et la lecture
        raise ErreurApi(401, "compte_inactif", "Compte inactif.")
    return {
        "sub": compte.sub, "login": compte.login, "nom": compte.nom, "prenom": compte.prenom,
        "famille": compte.famille, "poste": compte.poste, "produit": compte.produit,
        "valid_until": compte.valid_until.isoformat() if compte.valid_until else None,
    }  # fmt: skip


# --- Conformité et audit : comptes et revue des accès ----------------------------------------
aud = APIRouter(prefix="/aud", tags=["audit : comptes"])


@aud.get("/comptes")
def comptes(
    principal: Annotated[Principal, Depends(current_principal)],
    gestion: Annotated[GestionComptes, Depends(get_gestion)],
) -> list[dict]:
    return gestion.lister(principal)


@aud.post("/comptes/{sub}/revocation")
def revoquer(
    sub: str,
    corps: Revocation,
    principal: Annotated[Principal, Depends(current_principal)],
    gestion: Annotated[GestionComptes, Depends(get_gestion)],
) -> dict:
    return gestion.revoquer(principal, sub, corps.motif)


@aud.get("/revues/{campagne}")
def revue(
    campagne: Annotated[str, ParametreChemin(pattern=CAMPAGNE)],
    principal: Annotated[Principal, Depends(current_principal)],
    gestion: Annotated[GestionComptes, Depends(get_gestion)],
) -> list[dict]:
    return gestion.revue(principal, campagne)


@aud.post("/revues/{campagne}/{sub}")
def decider_revue(
    campagne: Annotated[str, ParametreChemin(pattern=CAMPAGNE)],
    sub: str,
    corps: DecisionRevue,
    principal: Annotated[Principal, Depends(current_principal)],
    gestion: Annotated[GestionComptes, Depends(get_gestion)],
) -> dict:
    return gestion.decider_revue(principal, campagne, sub, corps.decision, corps.commentaire)
