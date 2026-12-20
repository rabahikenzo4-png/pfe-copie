"""Application FastAPI : santé, authentification interne, comptes (AUD) et Copilot (`POST /ask`).

Refonte v2 : `creer_app` assemble l'application. Les routes des profils de démonstration n'y sont
ajoutées que si `demo` est vrai, c'est-à-dire seulement quand `SGA_ENV=dev` et `SGA_DEMO_SELECTOR=1`
(`mode_demo`). Ailleurs elles n'existent pas : 404, pas seulement masquées.
`/ask` passe par le pipeline du Copilot (`sga.pep.copilote`, P6.6) ; `/moi` est dans `sga.auth`.
"""

import os
import time
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from psycopg import Error as ErreurPg
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, Field

from sga.audit.historique import historique, lire_pg
from sga.auth.erreurs import ErreurApi, gerer_erreur_api, gerer_validation
from sga.auth.limite import LimiteDebit
from sga.auth.routes import aud, auth, socle
from sga.auth.routes import demo as routes_demo
from sga.llm.client import LlmClient
from sga.llm.wiring import get_llm
from sga.pdp.acces.modele import Principal
from sga.pep.conformite import conformite
from sga.pep.copilote import mes_acces as acces
from sga.pep.copilote.copilote import Copilote
from sga.pep.copilote.entree import MAX_QUESTION
from sga.pep.copilote.wiring import get_copilote
from sga.pep.entry import current_principal
from sga.pep.mkt import mkt
from sga.securite.garde_ask import GardeAsk, get_garde_ask, get_limite_requetes
from sga.settings import SettingsError, get_settings, require_dsn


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


copilot = APIRouter(tags=["copilot"])


@copilot.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@copilot.post("/ask")
def ask(
    body: AskRequest,
    principal: Annotated[Principal, Depends(current_principal)],
    copilote: Annotated[Copilote, Depends(get_copilote)],
    garde: Annotated[GardeAsk, Depends(get_garde_ask)],
) -> dict[str, Any]:
    """Seul point d'entrée du Copilot : l'identité vient du jeton, jamais du corps de requête.

    Limite par `sub` (429) puis file d'attente bornée devant le LLM (503), avant tout traitement.
    Un composant arrêté donne `503 llm_indisponible` ou `503 semantique_indisponible`.
    """
    with garde.entrer(principal.sub):
        return copilote.ask(principal, body.question)


@copilot.post("/requete")
def requete(
    body: dict[str, Any],
    principal: Annotated[Principal, Depends(current_principal)],
    copilote: Annotated[Copilote, Depends(get_copilote)],
    limite: Annotated[LimiteDebit, Depends(get_limite_requetes)],
) -> dict[str, Any]:
    """Requête sémantique d'un tableau de bord : même chaîne que `/ask`, sans LLM."""
    if not limite.autoriser(principal.sub, time.monotonic()):
        raise ErreurApi(
            429, "trop_de_requetes", "Trop de requêtes, réessayez dans une minute.",
            entetes={"Retry-After": str(int(limite.fenetre))},
        )  # fmt: skip
    return copilote.requete(principal, body)


@copilot.get("/mes-acces")
def mes_acces(
    principal: Annotated[Principal, Depends(current_principal)],
    copilote: Annotated[Copilote, Depends(get_copilote)],
) -> dict[str, Any]:
    return acces.mes_acces(principal, copilote.moteur, copilote.modele, datetime.now(UTC))


def lecteur_historique() -> Callable[[str], list]:
    def lire(sub: str) -> list:
        try:
            return lire_pg(require_dsn("SGA_AUDITOR_DSN"), sub)
        except (SettingsError, ErreurPg, PoolTimeout):
            raise ErreurApi(
                503, "historique_indisponible", "L'historique est indisponible."
            ) from None

    return lire


@copilot.get("/mes-questions")
def mes_questions(
    principal: Annotated[Principal, Depends(current_principal)],
    lire: Annotated[Callable[[str], list], Depends(lecteur_historique)],
) -> dict[str, Any]:
    return {"questions": historique(lire(principal.sub))}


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
    for routeur in (copilot, auth, socle, aud, conformite, mkt):
        app.include_router(routeur)
    if demo:
        app.include_router(routes_demo)
    return app


app = creer_app(demo=mode_demo(os.environ))
