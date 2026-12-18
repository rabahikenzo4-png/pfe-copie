"""Essai manuel de P6.3 + P6.4 : requête sémantique -> validation -> SQL -> résultat réel.

    cd backend
    uv run --no-sync python scripts/essai_compilateur.py DIR '<requete JSON>'

Sans 2e argument, une requête d'exemple est utilisée. Lit `../.env` (SGA_APP_READER_DSN), hôte
forcé à 127.0.0.1. Lecture seule. Outil de développement : ne fait pas partie de l'application.
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from sga.pdp.acces import Moteur, Principal, charger_matrice
from sga.policy.catalogue import charger_catalogue
from sga.semantique.compilateur import ErreurCompilation, compiler
from sga.semantique.contexte import calculer_contexte
from sga.semantique.modele import charger_modele
from sga.semantique.validation import Rejet, valider

POSTES = {
    "DIR": ("DIR_RETAIL", None), "MKT": ("RESP_CRM", None), "PRD": ("CDP_EPARGNE", "epargne"),
    "DAT": ("DATA_ANALYST", None), "AUD": ("DPO", None),
}  # fmt: skip
EXEMPLE = {
    "outil": "donnees",
    "indicateurs": [{"nom": "taux_detention", "produit": "epargne"}],
    "dimensions": ["segment"],
    "filtres": [{"champ": "score_attrition", "op": ">", "valeur": 0.5}],
    "tri": {"champ": "taux_detention_epargne", "sens": "desc"},
}


def dsn_lecteur() -> str:
    for ligne in (
        (Path(__file__).resolve().parents[2] / ".env").read_text(encoding="utf-8").splitlines()
    ):
        if ligne.startswith("SGA_APP_READER_DSN="):
            dsn = ligne.split("=", 1)[1].strip()
            return dsn.replace("@postgres:", "@127.0.0.1:").replace("@localhost:", "@127.0.0.1:")
    raise SystemExit("SGA_APP_READER_DSN absent de .env")


def main() -> None:
    famille = (sys.argv[1] if len(sys.argv) > 1 else "DIR").upper()
    requete = json.loads(sys.argv[2]) if len(sys.argv) > 2 else EXEMPLE
    poste, produit = POSTES[famille]
    cat = charger_catalogue()
    moteur = Moteur(charger_matrice(catalogue=cat), cat)
    modele = charger_modele(catalogue=cat)
    contexte = calculer_contexte(
        modele, moteur, Principal(f"u-{famille.lower()}", famille, poste, produit=produit),
        datetime.now(UTC),
    )  # fmt: skip
    print(f"Famille {famille} : {len(contexte.indicateurs)} indicateurs, "
          f"{len(contexte.dimensions)} axes, {len(contexte.filtres)} filtres visibles")  # fmt: skip
    try:
        validee = valider(requete, contexte, modele)
        compilation = compiler(validee, modele, moteur.matrice.k)
    except (Rejet, ErreurCompilation) as exc:
        print(f"REFUSÉ : {exc}")
        return
    if validee.equivalences:
        print("Équivalences appliquées :", [(e.de, e.vers) for e in validee.equivalences])
    print("\nSQL :\n", compilation.sql, "\n\nParamètres :", dict(compilation.params))
    with psycopg.connect(dsn_lecteur()) as conn:
        conn.read_only = True
        lignes = conn.execute(compilation.sql, compilation.params).fetchall()
        masques = conn.execute(compilation.masques_sql, compilation.params).fetchone()[0]
    print(f"\n{' | '.join(compilation.colonnes)}")
    for ligne in lignes:
        print(" | ".join(str(v) for v in ligne))
    k = moteur.matrice.k
    print(
        f"\n{len(lignes)} groupes affichés, {masques} groupe(s) masqué(s) (moins de {k} clients)."
    )


if __name__ == "__main__":
    main()
