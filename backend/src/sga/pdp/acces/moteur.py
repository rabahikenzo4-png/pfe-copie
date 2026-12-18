"""Moteur Python du PDP par famille : la décision exécutée à chaque requête (rapport v2, partie 4).

Une colonne est accordée quand **toutes** ces règles passent, et la demande quand aucune règle
globale n'échoue. Rien n'est jamais accordé « par défaut » : une information inconnue refuse.

Par colonne : `rbac` (la matrice ne la refuse pas), `export` (export seulement en export finalisé),
`agregat` (mode agrégé seulement en requête agrégée), `portee` (ABAC : produit du poste), `mls`
(habilitation de la famille au moins égale au rang effectif).
Globales : `ucon` (fin de contrat), `inference`, `k_anonymat` (clients distincts, modes agrégé et
généralisé), `finalite`, `plafond_export`, `export` (un export n'est pas agrégé).

`sga.pdp.acces.z3_preuves` encode les mêmes règles en logique : ses invariants sont prouvés en CI et
un test vérifie l'équivalence des deux moteurs. Ce moteur reste celui de l'exécution (ADR 0013).
"""

from __future__ import annotations

from collections.abc import Sequence

from sga.pdp.acces.matrice import PORTEE_TOUTES, Matrice
from sga.pdp.acces.modele import (
    FINALITE_EXPORT,
    MODES_AVEC_K,
    Decision,
    DecisionColonne,
    Demande,
    FaitsColonne,
    FaitsGlobaux,
    Mode,
    Verdict,
    rang_effectif,
)
from sga.policy.catalogue import Catalogue, Colonne


class Moteur:
    def __init__(self, matrice: Matrice, catalogue: Catalogue) -> None:
        self.matrice = matrice
        self.catalogue = catalogue
        self._colonnes = {c.nom: c for c in catalogue.colonnes}

    # --- règles par colonne -------------------------------------------------------------------
    def faits_colonne(self, demande: Demande, colonne: Colonne) -> FaitsColonne:
        principal = demande.principal
        famille = self.matrice.familles[principal.famille]
        regle = self.matrice.regle(famille.code, colonne.groupe)
        if demande.export:
            mode = Mode.EXPORT_FINALISE if regle.exportable else Mode.REFUSE
        else:
            mode = regle.mode
        rang = self.catalogue.groupes[colonne.groupe].rang
        dans_la_portee = colonne.produit is not None and colonne.produit == principal.produit
        return FaitsColonne(
            mode=mode,
            rbac=regle.mode is not Mode.REFUSE,
            export=regle.exportable if demande.export else regle.mode is not Mode.EXPORT_FINALISE,
            agregat=mode is not Mode.AGREGE or demande.agrege,
            portee=regle.portee == PORTEE_TOUTES or dans_la_portee,
            mls=famille.habilitation >= rang_effectif(rang, mode),
        )

    # --- règles de la demande -----------------------------------------------------------------
    def faits_globaux(self, demande: Demande, faits: Sequence[FaitsColonne]) -> FaitsGlobaux:
        famille = self.matrice.familles[demande.principal.famille]
        fin = demande.principal.valid_until
        avec_k = any(f.mode in MODES_AVEC_K for f in faits)
        taille = demande.taille_groupe
        autorisee = demande.finalite is not None and demande.finalite in famille.finalites
        # Agrégé : pas d'accès nominatif, finalité facultative mais valide si elle est donnée.
        # Nominatif : finalité obligatoire et autorisée pour la famille.
        finalite = (demande.finalite is None or autorisee) if demande.agrege else autorisee
        if demande.export:
            finalite = finalite and demande.finalite == FINALITE_EXPORT
        limite = demande.limite
        return FaitsGlobaux(
            ucon=fin is None or demande.maintenant <= fin,
            inference=demande.inference_ok,
            k_anonymat=not avec_k or (taille is not None and taille >= self.matrice.k),
            finalite=finalite,
            plafond_export=not demande.export
            or (limite is not None and 1 <= limite <= self.matrice.plafond_export),
            export=not (demande.export and demande.agrege),
        )

    # --- décision -----------------------------------------------------------------------------
    def refus_prealable(self, demande: Demande) -> Decision | None:
        """Fail-closed sur une demande mal formée : famille, colonnes absentes ou inconnues."""
        version = self.matrice.libelle_version
        refusees = tuple(DecisionColonne(c, Mode.REFUSE) for c in demande.colonnes)
        if demande.principal.famille not in self.matrice.familles:
            return Decision(Verdict.REFUSE, refusees, ("famille_inconnue",), version)
        if not demande.colonnes:
            return Decision(Verdict.REFUSE, (), ("aucune_colonne",), version)
        inconnues = {c for c in demande.colonnes if c not in self._colonnes}
        if inconnues:
            colonnes = tuple(
                DecisionColonne(c, Mode.REFUSE, ("colonne_inconnue",) if c in inconnues else ())
                for c in demande.colonnes
            )
            return Decision(Verdict.REFUSE, colonnes, ("colonne_inconnue",), version)
        return None

    def assembler(
        self, demande: Demande, faits: Sequence[FaitsColonne], globaux: FaitsGlobaux
    ) -> Decision:
        """Agrège les règles en décision (commun au moteur Python et à l'encodage Z3)."""
        violations_globales = globaux.violations()
        colonnes = []
        tout_accorde = not violations_globales
        for nom, f in zip(demande.colonnes, faits, strict=True):
            violations = tuple(regle for regle, ok in f.controles() if not ok)
            accordee = not violations and not violations_globales
            tout_accorde = tout_accorde and accordee
            colonnes.append(DecisionColonne(nom, f.mode if accordee else Mode.REFUSE, violations))
        verdict = Verdict.ACCORDE if tout_accorde else Verdict.REFUSE
        version = self.matrice.libelle_version
        return Decision(verdict, tuple(colonnes), violations_globales, version)

    def decider(self, demande: Demande) -> Decision:
        refus = self.refus_prealable(demande)
        if refus is not None:
            return refus
        faits = [self.faits_colonne(demande, self._colonnes[c]) for c in demande.colonnes]
        return self.assembler(demande, faits, self.faits_globaux(demande, faits))
