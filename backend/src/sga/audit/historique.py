"""« Mes questions » : l'historique d'un utilisateur, relu dans le journal d'audit.

Seules ses propres entrées sont lues (`actor_sub`). Les requêtes des tableaux de bord
(`origine = requete`) ne sont pas des questions. Ni le SQL ni la décision ne sont rendus.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

EVENEMENTS = ("copilote_requete", "copilote_refus", "copilote_document")
LIGNES_LUES = 300
LIMITE = 50


def historique(entrees: Iterable[tuple[int, str, str, str]], limite: int = LIMITE) -> list[dict]:
    """`entrees` : (seq, ts, event_type, payload) du même utilisateur, dans n'importe quel ordre.

    Un refus qui suit une requête admise (anti-inférence, seuil) remplace son statut.
    """
    vues: dict[int, dict[str, Any]] = {}
    for seq, ts, evenement, payload in sorted(entrees):
        charge = json.loads(payload)
        if charge.get("origine") == "requete":
            continue
        origine = charge.get("requete_audit_seq")
        if evenement == "copilote_refus" and origine in vues:
            vues[origine].update(statut=charge["statut"], motif=charge["motif"])
            continue
        question = charge.get("question")
        if not question:
            continue
        vues[seq] = {
            "audit_seq": seq, "date": ts, "question": question,
            "statut": charge["statut"] if evenement == "copilote_refus" else "ok",
            "motif": charge.get("motif") if evenement == "copilote_refus" else None,
        }  # fmt: skip
    return sorted(vues.values(), key=lambda v: v["audit_seq"], reverse=True)[:limite]


def lire_pg(dsn: str, sub: str) -> list[tuple[int, str, str, str]]:
    """Rôle `sga_auditor` (lecture seule du journal), filtré sur l'utilisateur."""
    from sga.connexions import connexion

    with connexion(dsn) as conn:
        return conn.execute(
            "SELECT seq, ts, event_type, payload FROM audit_log "
            "WHERE actor_sub = %s AND event_type = ANY(%s) ORDER BY seq DESC LIMIT %s",
            (sub, list(EVENEMENTS), LIGNES_LUES),
        ).fetchall()
