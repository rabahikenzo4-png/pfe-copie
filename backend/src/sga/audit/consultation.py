"""Lecture du journal par la famille AUD (P9.3) : lignes, filtres, refus par motif, alertes.

Pur : sans entrée-sortie ni autorisation (voir `sga.pep.conformite`). Le journal ne contient pas de
donnée client : questions, décisions et identifiants seulement.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

from sga.audit.chain import Entry

TAILLE_PAGE = 50
DIFFERENCE = "difference"


def ligne(e: Entry) -> dict[str, Any]:
    charge = json.loads(e.payload)
    return {
        "seq": e.seq, "date": e.ts, "sub": e.actor_sub, "famille": e.actor_role,
        "type": e.event_type, "verdict": verdict(e.event_type, charge), "detail": charge,
    }  # fmt: skip


def verdict(evenement: str, charge: dict[str, Any]) -> str:
    """`ok`, `refus`, `erreur`, `echec` (connexion) ou `alerte` (recoupement détecté)."""
    if evenement == "copilote_refus":
        return charge.get("statut", "refus")
    if evenement == "mkt_export_refus":
        return "refus"
    if evenement == "copilote_inference":
        return "alerte" if charge.get("raison") == DIFFERENCE else "erreur"
    if evenement in ("auth_echec", "auth_verrouillage"):
        return "echec"
    return "ok"


def journal(
    entrees: Iterable[Entry],
    *,
    sub: str | None = None,
    type_: str | None = None,
    verdict_: str | None = None,
    du: str | None = None,
    au: str | None = None,
    page: int = 1,
    taille: int = TAILLE_PAGE,
) -> dict[str, Any]:
    """Entrées les plus récentes d'abord. `du` et `au` : jours `AAAA-MM-JJ` (UTC), inclus.

    `types` liste tous les types présents, pour le menu de filtre."""
    lignes, types = [], set()
    for e in entrees:
        types.add(e.event_type)
        jour = e.ts[:10]
        if (sub and e.actor_sub != sub) or (type_ and e.event_type != type_):
            continue
        if (du and jour < du) or (au and jour > au):
            continue
        vue = ligne(e)
        if verdict_ and vue["verdict"] != verdict_:
            continue
        lignes.append(vue)
    lignes.reverse()
    debut = (page - 1) * taille
    return {
        "total": len(lignes), "page": page, "taille": taille,
        "types": sorted(types), "entrees": lignes[debut : debut + taille],
    }  # fmt: skip


def refus_par_motif(entrees: Iterable[Entry]) -> list[dict[str, Any]]:
    """Refus et erreurs du Copilot, par motif, les plus fréquents d'abord."""
    compte: Counter[tuple[str, str]] = Counter()
    for e in entrees:
        if e.event_type != "copilote_refus":
            continue
        charge = json.loads(e.payload)
        compte[(charge.get("motif", "inconnu"), charge.get("statut", "refus"))] += 1
    return [
        {"motif": motif, "statut": statut, "total": total}
        for (motif, statut), total in sorted(compte.items(), key=lambda c: (-c[1], c[0]))
    ]


def alertes(entrees: Sequence[Entry]) -> list[dict[str, Any]]:
    """Recoupements bloqués entre deux requêtes d'un utilisateur, les plus récents d'abord.

    Un contrôle indisponible n'est pas une alerte : il reste visible dans le journal."""
    questions = {
        e.seq: json.loads(e.payload).get("question", "")
        for e in entrees
        if e.event_type == "copilote_requete"
    }
    sortie = []
    for e in entrees:
        if e.event_type != "copilote_inference":
            continue
        charge = json.loads(e.payload)
        if charge.get("raison") != DIFFERENCE:
            continue
        requete, avant = charge.get("requete_audit_seq"), charge.get("avec_audit_seq")
        sortie.append(
            {
                "seq": e.seq, "date": e.ts, "sub": e.actor_sub, "famille": e.actor_role,
                "ecart": charge.get("diff"),
                "requete_seq": requete, "question": questions.get(requete, ""),
                "avec_seq": avant, "avec_question": questions.get(avant, ""),
            }
        )  # fmt: skip
    return sortie[::-1]
