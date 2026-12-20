"""Mesures de la phase P10 (`docs/MESURES.md`). Rapport : `reports/phase10_<mesure>.json`.

    lenteur     temps de l'anti-recoupement et du journal quand leur historique grossit.
                Base JETABLE créée puis supprimée (SGA_TEST_DSN, super-utilisateur) : la vraie
                base n'est pas touchée.
    revocation  délai entre une révocation par AUD et le refus de la requête suivante, sur la pile
                locale (API lancée, SGA_ENV=dev, variables de `../.env`). Le compte
                `o.djebbar` est révoqué puis réactivé à chaque essai, et le journal réel l'inscrit.
"""

from __future__ import annotations

import json
import random
import statistics
import subprocess
import sys
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg
from psycopg.conninfo import make_conninfo

RACINE = Path(__file__).resolve().parents[2]
SQL = [
    "00_extensions.sql", "03_roles.sql", "06_audit.sql", "09_schema_normalise.sql",
    "10_ref_donnees.sql", "11_client_360.sql", "12_iam.sql", "13_securite.sql",
]  # fmt: skip
CLIENTS = 50_000


def ecrire(nom: str, donnees: dict) -> None:
    donnees["genere_le"] = datetime.now(UTC).isoformat()
    chemin = RACINE / "reports" / f"phase10_{nom}.json"
    chemin.parent.mkdir(exist_ok=True)
    chemin.write_text(json.dumps(donnees, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Rapport : {chemin}")


def chrono(action, essais: int = 3) -> float:
    """Médiane, en secondes."""
    durees = []
    for _ in range(essais):
        debut = time.perf_counter()
        action()
        durees.append(time.perf_counter() - debut)
    return round(statistics.median(durees), 3)


def lenteur() -> None:
    import os

    from sga.audit.chain import verify_chain
    from sga.audit.store import PgAuditStore
    from sga.securite.groupes import make_group
    from sga.securite.historique_pg import HistoriquePg, bits_vers_octets

    admin = os.environ["SGA_TEST_DSN"]
    nom = f"sga_mesure_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nom}"')
    dsn = make_conninfo(admin, dbname=nom)
    hasard = random.Random(42)
    resultats: dict = {"clients": CLIENTS, "recoupement": [], "journal": []}
    try:
        with psycopg.connect(dsn, autocommit=True) as c:
            for fichier in SQL:
                c.execute((RACINE / "infra/postgres/init" / fichier).read_text(encoding="utf-8"))

        # anti-recoupement : lire tout l'historique d'un utilisateur puis comparer 58 groupes
        nouveaux = [make_group(range(i * 800, i * 800 + 800)) for i in range(58)]
        historique, presents = HistoriquePg(dsn), 0
        for taille in (100, 1000, 5000):
            maintenant = datetime.now(UTC)
            with psycopg.connect(dsn) as c, c.cursor() as cur:
                cur.executemany(
                    "INSERT INTO securite.groupe_publie VALUES (%s, %s, 0, %s, %s, %s)",
                    [("mesure", i, bits_vers_octets(hasard.getrandbits(CLIENTS)), CLIENTS // 2,
                      maintenant) for i in range(presents, taille)],
                )  # fmt: skip
            presents = taille

            def verifier() -> None:
                from sga.securite.groupes import find_conflict

                with historique.transaction("mesure") as tx:
                    find_conflict(tuple(nouveaux), tx.lus(datetime(2000, 1, 1, tzinfo=UTC)), 15)

            ligne = {"groupes_publies": taille, "secondes": chrono(verifier)}
            resultats["recoupement"].append(ligne)
            print(resultats["recoupement"][-1], flush=True)

        # journal : lecture complète (pages d'audit) et vérification de la chaîne
        journal, presents = PgAuditStore(dsn), 0
        for taille in (500, 2000, 8000):
            for i in range(presents, taille):
                journal.append("mesure", "DIR", "copilote_requete", {"code": "ok", "n": i})
            presents = taille
            resultats["journal"].append({
                "entrees": taille,
                "lecture_secondes": chrono(lambda: list(journal.entries())),
                "verification_secondes": chrono(lambda: verify_chain(journal.entries())),
            })  # fmt: skip
            print(resultats["journal"][-1], flush=True)
    finally:
        from sga.connexions import fermer_tout

        fermer_tout()
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nom}" WITH (FORCE)')
    ecrire("lenteur", resultats)


def revocation(essais: int = 10) -> None:
    # 127.0.0.1 et non localhost : sous Windows, l'essai IPv6 ajoute 2 s par connexion
    base, cible = "http://127.0.0.1:8000", ("u-prd-07", "o.djebbar")

    def session(sub: str) -> httpx.Client:
        client = httpx.Client(base_url=base, timeout=60)
        client.post("/auth/demo/session", json={"sub": sub}).raise_for_status()
        return client

    def reactiver() -> None:
        subprocess.run(
            [sys.executable, "-m", "sga.iam", "reactiver", cible[1], "--motif", "mesure P10"],
            check=False, capture_output=True,
        )  # fmt: skip
        time.sleep(1.5)  # un jeton émis dans la même seconde que la coupure reste refusé

    delais, codes = [], []
    reactiver()
    with closing(session("u-aud-01")) as audit:
        for _ in range(essais):
            with closing(session(cible[0])) as victime:
                victime.get("/moi").raise_for_status()
                debut = time.perf_counter()
                audit.post(
                    f"/aud/comptes/{cible[0]}/revocation", json={"motif": "mesure P10"}
                ).raise_for_status()
                suivante = victime.get("/moi")
                delais.append(time.perf_counter() - debut)
                codes.append(suivante.status_code)
            reactiver()
    ecrire("revocation", {
        "essais": essais,
        "refus_a_la_requete_suivante": sum(c == 401 for c in codes),
        "codes": codes,
        "secondes_mediane": round(statistics.median(delais), 3),
        "secondes_max": round(max(delais), 3),
    })  # fmt: skip


if __name__ == "__main__":
    {"lenteur": lenteur, "revocation": revocation}[sys.argv[1]]()
