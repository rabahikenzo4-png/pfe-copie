"""Campagnes et exports de ciblage (P9.5) : `/mkt/*` et `GET /aud/exports`.

Chaîne d'un export : critères validés -> PDP en mode export -> aperçu agrégé par la chaîne normale
du Copilot (k-anonymat, anti-recoupement, audit) -> demande -> validation par une AUTRE personne
(SoD S2) -> fichier. Chaque étape est inscrite au journal **avant** son effet.
"""

from __future__ import annotations

import csv
import io
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from sga.auth.erreurs import ErreurApi
from sga.auth.limite import LimiteDebit
from sga.auth.routes import current_principal
from sga.auth.wiring import get_audit
from sga.pdp.acces import Demande, Principal, decider_action
from sga.pep.copilote.copilote import Copilote
from sga.pep.copilote.execution import ErreurExecution, Lecteur
from sga.pep.copilote.lecteur_pg import LecteurPg
from sga.pep.copilote.wiring import get_copilote
from sga.pep.mkt_depot import Depot, DepotPg, ExportStocke
from sga.securite.garde_ask import get_limite_requetes
from sga.semantique.contexte import calculer_contexte
from sga.semantique.export import Export, compiler_export, filtre_exportable
from sga.semantique.validation import Filtre, Rejet, filtres_valides
from sga.settings import require_dsn

FINALITE = "campagne"

mkt = APIRouter(tags=["marketing"])

Audit = Callable[[str, str, str, Mapping[str, Any]], Any]


def _indisponible() -> ErreurApi:
    return ErreurApi(503, "campagnes_indisponibles", "Les campagnes sont indisponibles.")


class DepotProtege:
    """Toute panne du stockage devient un 503 sans détail interne."""

    def __init__(self, depot: Depot) -> None:
        self._depot = depot

    def __getattr__(self, nom: str) -> Callable[..., Any]:
        methode = getattr(self._depot, nom)

        def appeler(*args: Any) -> Any:
            try:
                return methode(*args)
            except Exception as exc:  # base arrêtée, schéma absent
                raise _indisponible() from exc

        return appeler


def get_depot() -> Depot:
    try:
        return DepotPg(require_dsn("SGA_MKT_DSN"))
    except RuntimeError:
        raise _indisponible() from None


def get_lecteur_export() -> Lecteur:
    try:
        return LecteurPg(require_dsn("SGA_MKT_DSN"))
    except RuntimeError:
        raise _indisponible() from None


Moi = Annotated[Principal, Depends(current_principal)]
Ecrire = Annotated[Audit, Depends(get_audit)]
Stock = Annotated[Depot, Depends(get_depot)]
Pilote = Annotated[Copilote, Depends(get_copilote)]


def _autoriser(principal: Principal, action: str, **cibles: str) -> None:
    decision = decider_action(principal, action, datetime.now(UTC), **cibles)
    if not decision.autorisee:
        raise ErreurApi(
            403, "acces_refuse", "Action non autorisée.",
            extra={"motif": list(decision.violations)},
        )  # fmt: skip


def _tracer(audit: Audit, principal: Principal, evenement: str, charge: Mapping[str, Any]) -> Any:
    try:
        return audit(principal.sub, principal.famille, evenement, charge)
    except Exception as exc:
        raise ErreurApi(503, "audit_indisponible", "Journal d'audit indisponible.") from exc


def _criteres(principal: Principal, copilote: Copilote, requete: Mapping[str, Any]) -> Export:
    """Critères du fichier, ou 403 : chacun doit être exportable ET accordé par le PDP."""
    maintenant = datetime.now(UTC)
    contexte = calculer_contexte(copilote.modele, copilote.moteur, principal, maintenant)
    plafond = copilote.moteur.matrice.plafond_export
    try:
        filtres: tuple[Filtre, ...] = filtres_valides(requete, contexte, copilote.modele)
        if not all(filtre_exportable(f.nom) for f in filtres):
            raise Rejet("critere_interdit", "Critères permis : wilaya, tranche d'âge et scores.")
        export = compiler_export(filtres, copilote.modele, plafond + 1)
    except Rejet as exc:
        raise ErreurApi(422, exc.motif, exc.explication) from None
    except ValueError:
        raise ErreurApi(422, "critere_requis", "Indiquez au moins un critère.") from None
    decision = copilote.moteur.decider(
        Demande(
            principal, export.catalogue, agrege=False, export=True, maintenant=maintenant,
            finalite=FINALITE, limite=plafond, inference_ok=True,
        )
    )  # fmt: skip
    if not decision.accordee:
        raise ErreurApi(403, "acces_refuse", "Export non autorisé pour votre profil.")
    return export


class NouvelleCampagne(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nom: str = Field(min_length=3, max_length=80)


class NouvelExport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_campagne: int
    requete_semantique: dict[str, Any]


def _vue(e: ExportStocke) -> dict[str, Any]:
    vue = asdict(e)
    vue["criteres"] = vue.pop("requete_semantique").get("filtres", [])
    return vue


@mkt.get("/mkt/campagnes")
def lister(principal: Moi, depot: Stock) -> dict[str, Any]:
    _autoriser(principal, "campagne.consulter")
    stock = DepotProtege(depot)
    exports = stock.exports()
    return {
        "campagnes": [
            asdict(c) | {"exports": [_vue(e) for e in exports if e.id_campagne == c.id_campagne]}
            for c in stock.campagnes()
        ]
    }


@mkt.post("/mkt/campagnes", status_code=201)
def creer_campagne(
    body: NouvelleCampagne, principal: Moi, audit: Ecrire, depot: Stock
) -> dict[str, Any]:
    _autoriser(principal, "campagne.creer")
    _tracer(audit, principal, "mkt_campagne", {"nom": body.nom})
    return asdict(DepotProtege(depot).creer_campagne(body.nom, principal.sub))


@mkt.post("/mkt/exports")
def demander(
    body: NouvelExport,
    principal: Moi,
    audit: Ecrire,
    depot: Stock,
    copilote: Pilote,
    limite: Annotated[LimiteDebit, Depends(get_limite_requetes)],
) -> dict[str, Any]:
    _autoriser(principal, "export.demander")
    stock = DepotProtege(depot)
    if not limite.autoriser(principal.sub, time.monotonic()):
        raise ErreurApi(429, "trop_de_requetes", "Trop de requêtes, réessayez dans une minute.")
    if body.id_campagne not in {c.id_campagne for c in stock.campagnes()}:
        raise ErreurApi(404, "campagne_inconnue", "Campagne inconnue.")
    _criteres(principal, copilote, body.requete_semantique)
    filtres = body.requete_semantique["filtres"]
    requete = {"outil": "donnees", "indicateurs": [{"nom": "nb_clients"}], "filtres": filtres}
    apercu = copilote.requete(principal, requete)
    if apercu.get("statut") != "ok":
        return apercu
    k, plafond = copilote.moteur.matrice.k, copilote.moteur.matrice.plafond_export
    nombre = int(apercu["lignes"][0][0]) if apercu["lignes"] else 0
    charge = {"id_campagne": body.id_campagne, "criteres": filtres}
    if not k <= nombre <= plafond:
        motif = "k_anonymat" if nombre < k else "plafond"
        refus = _tracer(audit, principal, "mkt_export_refus", charge | {"motif": motif})
        explication = (
            f"Moins de {k} clients : élargissez les critères."
            if nombre < k
            else f"Plus de {plafond} clients : resserrez les critères."
        )
        return {"statut": "refus", "motif": motif, "explication": explication,
                "audit_seq": refus.seq}  # fmt: skip
    trace = _tracer(audit, principal, "mkt_export_demande", charge | {"nb_lignes": nombre})
    e = stock.creer_export(
        body.id_campagne, nombre, {"outil": "donnees", "filtres": filtres}, principal.sub,
        trace.seq,
    )  # fmt: skip
    return {"statut": "ok", "id_export": e.id_export, "nb_lignes": nombre, "audit_seq": trace.seq}


def _trouver(stock: Any, id_export: int) -> ExportStocke:
    for e in stock.exports():
        if e.id_export == id_export:
            return e
    raise ErreurApi(404, "export_inconnu", "Export inconnu.")


@mkt.post("/mkt/exports/{id_export}/valider")
def valider_export(id_export: int, principal: Moi, audit: Ecrire, depot: Stock) -> dict[str, Any]:
    _autoriser(principal, "campagne.consulter")
    stock = DepotProtege(depot)
    e = _trouver(stock, id_export)
    decision = decider_action(
        principal, "export.valider", datetime.now(UTC), demandeur=e.demande_par
    )
    if not decision.autorisee:
        _tracer(audit, principal, "mkt_export_refus", {"id_export": id_export, "motif": "sod"})
        raise ErreurApi(
            403, "sod_violation", "Une autre personne doit valider votre export.",
            extra={"motif": list(decision.violations)},
        )  # fmt: skip
    _tracer(audit, principal, "mkt_export_validation", {"id_export": id_export})
    if not stock.valider(id_export, principal.sub):
        raise ErreurApi(409, "deja_valide", "Cet export est déjà validé.")
    return {"id_export": id_export, "valide_par": principal.sub}


@mkt.get("/mkt/exports/{id_export}/fichier")
def telecharger(
    id_export: int,
    principal: Moi,
    audit: Ecrire,
    depot: Stock,
    copilote: Pilote,
    lecteur: Annotated[Lecteur, Depends(get_lecteur_export)],
) -> Response:
    _autoriser(principal, "export.demander")
    e = _trouver(DepotProtege(depot), id_export)
    if e.demande_par != principal.sub:
        raise ErreurApi(403, "acces_refuse", "Seul l'auteur de la demande télécharge le fichier.")
    if e.valide_par is None:
        raise ErreurApi(409, "non_valide", "L'export attend sa validation.")
    export = _criteres(principal, copilote, e.requete_semantique)  # droits revérifiés
    try:
        ((noms, lignes),) = lecteur.lire([(export.sql, export.params)])
    except ErreurExecution:
        raise _indisponible() from None
    matrice = copilote.moteur.matrice
    if noms != export.colonnes or not matrice.k <= len(lignes) <= matrice.plafond_export:
        raise ErreurApi(409, "segment_modifie", "Le segment a changé : refaites la demande.")
    _tracer(
        audit, principal, "mkt_export_telechargement",
        {"id_export": id_export, "nb_lignes": len(lignes)},
    )  # fmt: skip
    texte = io.StringIO()
    ecrivain = csv.writer(texte, delimiter=";", lineterminator="\r\n")
    ecrivain.writerow(noms)
    ecrivain.writerows(lignes)
    return Response(
        content=texte.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="ciblage_{id_export}.csv"',
            "Cache-Control": "no-store",
        },
    )


@mkt.get("/aud/exports")
def controler_exports(principal: Moi, audit: Ecrire, depot: Stock) -> dict[str, Any]:
    _autoriser(principal, "journal.consulter")
    _tracer(audit, principal, "audit_consultation", {"vue": "exports"})
    stock = DepotProtege(depot)
    noms = {c.id_campagne: c.nom for c in stock.campagnes()}
    return {"exports": [_vue(e) | {"campagne": noms.get(e.id_campagne)} for e in stock.exports()]}
