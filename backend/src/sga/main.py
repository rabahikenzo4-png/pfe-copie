"""Application FastAPI (Phase 2 : santé et identité vérifiée)."""

from typing import Annotated

from fastapi import Depends, FastAPI

from sga.iam.models import Identity
from sga.pep.entry import current_identity

app = FastAPI(title="Copilot Business SGA")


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
