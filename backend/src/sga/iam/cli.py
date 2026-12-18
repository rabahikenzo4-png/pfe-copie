"""Commandes d'administration des comptes (`python -m sga.iam ...`).

    charger [--fichier F] [--a-blanc]   projette policy/utilisateurs.yaml dans iam.*
    mot-de-passe LOGIN [--depuis-stdin] définit le mot de passe d'un compte (argon2id)
    reactiver LOGIN --motif TEXTE       rouvre un compte révoqué par un auditeur

Aucun mot de passe n'est jamais lu depuis un fichier ni passé en argument (il resterait dans
l'historique du shell). Chaque opération est inscrite dans le journal d'audit chaîné.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sga.auth.modele import SYSTEME
from sga.auth.motdepasse import MotDePasseFaible, hacher, valider_robustesse
from sga.auth.stockage import Stockage
from sga.iam.chargeur import (
    UTILISATEURS_PATH,
    ChargementError,
    appliquer,
    lire_utilisateurs,
    planifier,
)
from sga.pdp.acces.matrice import Matrice, MatriceError, charger_matrice

Audit = Callable[[str, str, str, Mapping[str, Any]], Any]


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m sga.iam", description=__doc__.split("\n")[0])
    sous = p.add_subparsers(dest="commande", required=True)
    c = sous.add_parser("charger", help="projette policy/utilisateurs.yaml dans iam.*")
    c.add_argument("--fichier", type=Path, default=UTILISATEURS_PATH)
    c.add_argument("--a-blanc", action="store_true", help="affiche le plan sans rien écrire")
    m = sous.add_parser("mot-de-passe", help="définit le mot de passe d'un compte")
    m.add_argument("login")
    m.add_argument("--depuis-stdin", action="store_true", help="lit le mot de passe sur l'entrée")
    r = sous.add_parser("reactiver", help="rouvre un compte révoqué par un auditeur")
    r.add_argument("login")
    r.add_argument("--motif", required=True)
    return p


def _depuis_stdin(_: str) -> str:
    return sys.stdin.readline().rstrip("\r\n")


def _charger(args, stockage: Stockage, audit: Audit, matrice: Matrice, maintenant: datetime) -> int:
    souhaits, version = lire_utilisateurs(args.fichier)
    plan = planifier(souhaits, stockage.comptes(), matrice, version, maintenant)
    genres = ("creer", "modifier", "desactiver", "reactiver", "garder_bloque")
    resume = {g: plan.genres(g) for g in genres}
    print(f"Plan ({version[:12]}) : " + ", ".join(f"{len(v)} {g}" for g, v in resume.items()))
    for sub in resume["garder_bloque"]:
        print(f"  {sub} reste bloqué (révoqué par un auditeur) : commande `reactiver`.")
    if args.a_blanc:
        return 0
    appliquer(plan, stockage, maintenant)
    audit(SYSTEME, SYSTEME, "iam_chargement", {"version_source": version, **resume})
    print("Chargement terminé.")
    return 0


def _mot_de_passe(args, stockage, audit, maintenant, saisie) -> int:
    compte = stockage.compte_par_login(args.login.strip().lower())
    if compte is None:
        print(f"Aucun compte avec le login {args.login}.", file=sys.stderr)
        return 1
    mot_de_passe = saisie("Mot de passe : ")
    if not args.depuis_stdin and saisie("Confirmation : ") != mot_de_passe:
        print("Les deux saisies diffèrent.", file=sys.stderr)
        return 1
    valider_robustesse(mot_de_passe, compte.login)
    stockage.definir_mot_de_passe(compte.sub, hacher(mot_de_passe), maintenant)
    audit(SYSTEME, SYSTEME, "iam_mot_de_passe", {"sub": compte.sub})
    print(f"Mot de passe défini pour {compte.login} ; ses sessions en cours sont fermées.")
    return 0


def _reactiver(args, stockage, audit, maintenant) -> int:
    compte = stockage.compte_par_login(args.login.strip().lower())
    if compte is None or compte.actif:
        print("Compte introuvable ou déjà actif.", file=sys.stderr)
        return 1
    stockage.reactiver(compte.sub)
    audit(SYSTEME, SYSTEME, "iam_reactivation", {"sub": compte.sub, "motif": args.motif})
    print(f"Compte {compte.login} réactivé (ses anciens jetons restent révoqués).")
    return 0


def main(
    argv: list[str] | None = None,
    *,
    stockage: Stockage | None = None,
    audit: Audit | None = None,
    matrice: Matrice | None = None,
    maintenant: datetime | None = None,
    saisie: Callable[[str], str] | None = None,
) -> int:
    args = _parser().parse_args(argv)
    if stockage is None or audit is None:
        from sga.audit.store import PgAuditStore
        from sga.auth.stockage_pg import StockagePg
        from sga.settings import SettingsError, require_dsn

        try:
            stockage = stockage or StockagePg(require_dsn("SGA_AUTH_DSN"))
            audit = audit or PgAuditStore(require_dsn("SGA_AUDIT_WRITER_DSN")).append
        except SettingsError as exc:
            print(exc, file=sys.stderr)
            return 1
    moment = maintenant or datetime.now(UTC)
    try:
        if args.commande == "charger":
            return _charger(args, stockage, audit, matrice or charger_matrice(), moment)
        if args.commande == "mot-de-passe":
            lire = saisie or (_depuis_stdin if args.depuis_stdin else getpass.getpass)
            return _mot_de_passe(args, stockage, audit, moment, lire)
        return _reactiver(args, stockage, audit, moment)
    except (ChargementError, MatriceError, MotDePasseFaible) as exc:
        print(exc, file=sys.stderr)
        return 1
