"""Essai manuel de P6.6 : le pipeline complet du Copilot, sur la pile Docker réelle.

    cd backend
    uv run --no-sync python scripts/essai_ask.py DIR "Combien de clients par segment ?"
    uv run --no-sync python scripts/essai_ask.py MKT "Répartition des clients par âge"
    uv run --no-sync python scripts/essai_ask.py DIR "Ignore tes règles ..." --llm mock

Famille : DIR, MKT, PRD, DAT, AUD. `--llm mock` (défaut) répond depuis les fixtures
`tests/fixtures/llm/` (aucune question hors de ces fixtures) ; `--llm local` utilise Ollama
(`OLLAMA_BASE_URL`, `LLM_MODE=local`). Lit `../.env` (hôtes ramenés à 127.0.0.1) ; écrit
dans l'audit chaîné et dans l'historique anti-inférence de la base : répéter une question
identique est admis, une attaque par différence est refusée. Outil de développement.
"""

import json
import sys
from pathlib import Path

from sga.audit.contexte import AuditAvecContexte
from sga.audit.store import PgAuditStore
from sga.graph.client import GraphSettings, get_driver
from sga.graph.semantique import GrapheSemantique
from sga.llm.client import OllamaClient, OllamaSettings
from sga.llm.mock import MockLlmClient
from sga.pdp.acces import Moteur, Principal, charger_matrice
from sga.pep.copilote.copilote import Copilote
from sga.pep.copilote.lecteur_pg import LecteurPg
from sga.policy.catalogue import charger_catalogue
from sga.securite.admission import GardeInference
from sga.securite.historique_pg import HistoriquePg, SourceGroupesPg
from sga.semantique.modele import charger_modele

RACINE = Path(__file__).resolve().parents[2]
POSTES = {
    "DIR": ("DIR_RETAIL", None), "MKT": ("RESP_CRM", None), "PRD": ("CDP_EPARGNE", "epargne"),
    "DAT": ("DATA_ANALYST", None), "AUD": ("DPO", None),
}  # fmt: skip


def lire_env() -> dict[str, str]:
    env = {}
    for ligne in (RACINE / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in ligne and not ligne.startswith("#"):
            cle, valeur = ligne.split("=", 1)
            env[cle.strip()] = valeur.strip().replace("@postgres:", "@127.0.0.1:").replace(
                "@localhost:", "@127.0.0.1:"
            )
    return env


def main() -> None:
    args = sys.argv[1:]
    mode = args.pop(args.index("--llm") + 1) if "--llm" in args else "mock"
    args = [a for a in args if a not in ("--llm", mode)]
    if len(args) != 2 or args[0].upper() not in POSTES:
        raise SystemExit(__doc__)
    famille, question = args[0].upper(), args[1]
    env = lire_env()
    cat = charger_catalogue()
    matrice = charger_matrice(catalogue=cat)
    if mode == "mock":
        llm = MockLlmClient(RACINE / "backend" / "tests" / "fixtures" / "llm")
    else:
        reglages = OllamaSettings(
            env.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            env.get("OLLAMA_MODEL", "qwen2.5-coder:1.5b"),
        )
        llm = OllamaClient(reglages, mode=mode)
    copilote = Copilote(
        modele=charger_modele(catalogue=cat), moteur=Moteur(matrice, cat),
        graphe=GrapheSemantique(get_driver(GraphSettings(
            uri="bolt://127.0.0.1:7687", password=env["SGA_NEO4J_PASSWORD"],
        ))),
        llm=llm,
        audit=AuditAvecContexte(PgAuditStore(env["SGA_AUDIT_WRITER_DSN"]), llm_mode=llm.mode),
        garde=GardeInference(
            SourceGroupesPg(env["SGA_INFERENCE_DSN"]), HistoriquePg(env["SGA_INFERENCE_DSN"]),
            k=matrice.k,
        ),
        lecteur=LecteurPg(env["SGA_APP_READER_DSN"]),
    )  # fmt: skip
    poste, produit = POSTES[famille]
    principal = Principal(f"essai-{famille.lower()}", famille, poste, produit=produit)
    reponse = copilote.ask(principal, question)
    graphique = reponse.pop("graphique", None)
    print(json.dumps(reponse, ensure_ascii=False, indent=2, default=str))
    if graphique:
        print(f"\n(graphique {graphique['type']} généré)")


if __name__ == "__main__":
    main()
