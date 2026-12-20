"""Lance l'API en développement avec les variables de `../.env` (déjà définies : prioritaires).

`uv run --env-file` lit mal les chemins Windows (barres obliques inverses) de ce fichier.
"""

import os
import sys
from pathlib import Path

import uvicorn

BACKEND = Path(__file__).resolve().parents[1]

# --mock : réponses enregistrées, instantanées, pour les seules questions des fixtures
if "--mock" in sys.argv:
    os.environ["LLM_MODE"] = "mock"

for ligne in (BACKEND.parent / ".env").read_text(encoding="utf-8").splitlines():
    nom, egal, valeur = ligne.partition("=")
    if egal and not nom.lstrip().startswith("#"):
        os.environ.setdefault(nom.strip(), valeur.strip())

os.chdir(BACKEND)  # chemins relatifs des réglages (fixtures du mode mock)
uvicorn.run("sga.main:app", host="127.0.0.1", port=8000)
