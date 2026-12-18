"""Réconciliation périodique : ferme les comptes dont le CDD est expiré (Keycloak, sessions).

`python -m sga.iam.reconcile` (à planifier, ex. toutes les minutes). Le blocage UCON du PDP
s'applique de toute façon dès `valid_until` ; cette tâche désactive en plus le compte (ADR 0011).
"""

from __future__ import annotations

import sys

from sga.graph.client import get_driver
from sga.pep.wiring import build_provisioner


def main() -> int:
    results = build_provisioner(get_driver()).reconcile_expired()
    for r in results:
        print(f"{r.username} : désactivé={not r.enabled} révoqué={r.revoked}")
    print(f"{len(results)} compte(s) expiré(s) traité(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
