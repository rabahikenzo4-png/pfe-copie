"""Application FastAPI : santé, authentification interne, comptes (AUD) et Copilot (`POST /ask`).

Refonte v2 : `creer_app` assemble l'application. Les routes des profils de démonstration n'y sont
ajoutées que si `demo` est vrai, c'est-à-dire seulement quand `SGA_ENV=dev` et `SGA_DEMO_SELECTOR=1`
(`mode_demo`). Ailleurs elles n'existent pas : 404, pas seulement masquées.
`/me` et `/ask` restent sur l'ancien pipeline (rôle, direction, MLS) jusqu'à la phase P6.
"""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from sga.auth.erreurs import ErreurApi, gerer_erreur_api, gerer_validation
from sga.auth.routes import aud, auth, socle
from sga.auth.routes import demo as routes_demo
from sga.iam.models import Identity
from sga.llm.client import LlmClient
from sga.llm.wiring import get_llm
from sga.pdp.acces.modele import Principal
from sga.pep.entry import current_identity, current_principal
from sga.pep.pipeline import MAX_QUESTION, CopilotPipeline
from sga.pep.wiring import get_pipeline
from sga.securite.garde_ask import GardeAsk, get_garde_ask
from sga.settings import get_settings


def mode_demo(env: Mapping[str, str]) -> bool:
    """Sélecteur de profils : développement uniquement (mêmes règles que `Settings.mode_demo`)."""
    return env.get("SGA_ENV") == "dev" and env.get("SGA_DEMO_SELECTOR") == "1"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Refuse de démarrer si la configuration, la clé de signature ou la matrice est invalide."""
    from sga.auth.wiring import get_cles, get_matrice

    get_settings()  # SettingsError : secret manquant ou gabarit (D3), démo hors dev…
    get_cles()  # ClesError : clé absente, illisible ou trop faible
    get_matrice()  # MatriceError : invariant dur violé
    yield


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


copilot = APIRouter(tags=["copilot (ancien pipeline)"])


@copilot.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@copilot.get("/me")
def me(identity: Annotated[Identity, Depends(current_identity)]) -> dict[str, str | None]:
    return {
        "sub": identity.sub,
        "username": identity.username,
        "role": identity.role.value,
        "direction": identity.direction,
        "mls": identity.mls.value,
        "valid_until": identity.valid_until.isoformat() if identity.valid_until else None,
    }


@copilot.post("/ask")
def ask(
    body: AskRequest,
    identity: Annotated[Identity, Depends(current_identity)],
    pipeline: Annotated[CopilotPipeline, Depends(get_pipeline)],
    garde: Annotated[GardeAsk, Depends(get_garde_ask)],
) -> dict[str, Any]:
    """Seul point d'entrée du Copilot : l'identité vient du jeton, jamais du corps de requête.

    Limite par `sub` (429) puis file d'attente bornée devant le LLM (503), avant tout traitement.
    """
    with garde.entrer(identity.sub):
        reponse = pipeline.ask(identity, body.question)
    if reponse.code == "llm_indisponible":  # contrat : 503 et non 200 (station éteinte, P5)
        raise ErreurApi(503, "llm_indisponible", reponse.message)
    return reponse.to_dict()


@copilot.get("/etat-llm")
def etat_llm(
    _: Annotated[Principal, Depends(current_principal)],
    llm: Annotated[LlmClient, Depends(get_llm)],
) -> dict[str, Any]:
    """Mode du moteur de langage et sa disponibilité (borné par le délai de connexion, 5 s)."""
    return {"mode": llm.mode, "disponible": llm.disponible()}


def creer_app(*, demo: bool = False) -> FastAPI:
    app = FastAPI(title="Copilot Business SGA", lifespan=lifespan)
    app.add_exception_handler(ErreurApi, gerer_erreur_api)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, gerer_validation)  # type: ignore[arg-type]
    for routeur in (copilot, auth, socle, aud):
        app.include_router(routeur)
    if demo:
        app.include_router(routes_demo)
    return app


app = creer_app(demo=mode_demo(os.environ))
