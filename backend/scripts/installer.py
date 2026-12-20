"""Dernière étape d'une installation : crée les comptes et indexe les documents.

    uv run python scripts/installer.py

À lancer après `docker compose up` (PostgreSQL prêt) et `ollama pull nomic-embed-text`.
Peut être relancé sans risque : les comptes et les documents inchangés sont laissés tels quels.
"""

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[1]
ENV = BACKEND.parent / ".env"

if not ENV.exists():
    sys.exit("Fichier .env absent : lancer d'abord  uv run python -m sga.settings init")

for ligne in ENV.read_text(encoding="utf-8").splitlines():
    nom, egal, valeur = ligne.partition("=")
    if egal and not nom.lstrip().startswith("#"):
        os.environ.setdefault(nom.strip(), valeur.strip())

# Le DSN d'ingestion n'est pas dans .env (l'API n'en a pas besoin) : même serveur que le lecteur.
serveur = urlsplit(os.environ["SGA_RAG_DSN"])
os.environ.setdefault(
    "SGA_RAG_WRITER_DSN",
    f"postgresql://sga_rag_writer:{os.environ['SGA_RAG_WRITER_PASSWORD']}"
    f"@{serveur.hostname}:{serveur.port}{serveur.path}",
)

for titre, commande in (
    ("Comptes", ["-m", "sga.iam", "charger"]),
    ("Documents", ["-m", "sga.rag", "ingerer"]),
):
    print(f"\n=== {titre}", flush=True)
    code = subprocess.run([sys.executable, *commande], cwd=BACKEND).returncode
    if code:
        sys.exit(f"Échec à l'étape « {titre} » (code {code}).")
print("\nInstallation terminée.")
