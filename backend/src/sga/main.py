"""Application FastAPI : santé, identité vérifiée et Copilot (`POST /ask`)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from sga.iam.hr_service import MAX_TEXT, HrService
from sga.iam.models import Identity
from sga.pep.entry import current_identity, hr_authority
from sga.pep.pipeline import MAX_QUESTION, CopilotPipeline
from sga.pep.wiring import get_hr_service, get_pipeline
from sga.settings import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Refuse de démarrer (SettingsError) si un secret manque ou est un gabarit (D3)."""
    get_settings()
    yield


app = FastAPI(title="Copilot Business SGA", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/me")
def me(identity: Annotated[Identity, Depends(current_identity)]) -> dict[str, str | None]:
    return {
        "sub": identity.sub,
        "username": identity.username,
        "role": identity.role.value,
        "direction": identity.direction,
        "mls": identity.mls.value,
        "valid_until": identity.valid_until.isoformat() if identity.valid_until else None,
    }


@app.post("/ask")
def ask(
    body: AskRequest,
    identity: Annotated[Identity, Depends(current_identity)],
    pipeline: Annotated[CopilotPipeline, Depends(get_pipeline)],
) -> dict[str, Any]:
    """Seul point d'entrée du Copilot : l'identité vient du jeton, jamais du corps de requête."""
    return pipeline.ask(identity, body.question).to_dict()


class HrInstruction(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


@app.post("/hr/instructions")
def hr_instruction(
    body: HrInstruction,
    authority: Annotated[str, Depends(hr_authority)],
    service: Annotated[HrService, Depends(get_hr_service)],
) -> dict[str, Any]:
    """Instruction RH en langage naturel. Réservé au compte de service `sga-hr`."""
    return service.handle(body.text).to_dict()
