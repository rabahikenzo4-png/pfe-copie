"""Orchestrateur du Copilot : enchaîne les étapes, écrit l'audit, applique l'anti-inférence.

Ordre (rapport v2, P6.6) : entrée -> contexte et LLM n° 1 -> validation -> PDP -> compilation ->
contrôle du SQL -> **audit « requête »** (donne l'`audit_seq`) -> **anti-inférence** (vérifie et
enregistre dans une transaction) -> exécution -> contrôle de sortie -> audit « résultat ».
Rien n'est rendu si l'audit ou l'admission échoue. Les données ne quittent ce module que dans
la réponse de `ask`. Un refus est une réponse 200 (`statut = refus`) ; un composant arrêté lève
`ErreurApi` 503 (`llm_indisponible`, `semantique_indisponible`).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sga.audit.store import AuditStore
from sga.auth.erreurs import ErreurApi
from sga.graph.semantique import GrapheIndisponible
from sga.llm.client import LlmClient
from sga.pdp.acces import Moteur, Principal
from sga.pep.copilote.compilation import compiler_requete, controler_sql
from sga.pep.copilote.decision import decider, refus_de
from sga.pep.copilote.documents import (
    Documents,
    contexte_de,
    references,
    reponse_documents,
)
from sga.pep.copilote.entree import MAX_QUESTION, normaliser
from sga.pep.copilote.erreurs import ComposantIndisponible, Refus
from sga.pep.copilote.execution import ErreurExecution, Lecteur, SortieBloquee, executer
from sga.pep.copilote.semantique import Graphe, QuestionDocumentaire, interpreter
from sga.pep.copilote.sortie import reponse_ok, reponse_refus
from sga.rag.explication import reference_politique
from sga.rag.fusion import ExtraitNonVisible, RechercheError
from sga.securite.admission import GardeInference
from sga.securite.groupes import DIFFERENCE
from sga.semantique.contexte import calculer_contexte
from sga.semantique.modele import ModeleSemantique
from sga.semantique.validation import Rejet, RequeteValidee, valider

EVENT_REQUETE = "copilote_requete"
EVENT_REFUS = "copilote_refus"
EVENT_INFERENCE = "copilote_inference"
EVENT_RESULTAT = "copilote_resultat"
EVENT_DOCUMENT = "copilote_document"

_DETAIL_503 = {
    "llm": "Le moteur de langage est indisponible : réessayez plus tard.",
    "semantique": "La couche sémantique est indisponible : réessayez plus tard.",
    "documents": "La recherche documentaire est indisponible : réessayez plus tard.",
}


class Copilote:
    def __init__(
        self,
        *,
        modele: ModeleSemantique,
        moteur: Moteur,
        graphe: Graphe,
        llm: LlmClient,
        audit: AuditStore,
        garde: GardeInference,
        lecteur: Lecteur,
        documents: Documents | None = None,
        horloge: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.modele, self.moteur, self.graphe, self.llm = modele, moteur, graphe, llm
        self.audit, self.garde, self.lecteur, self.horloge = audit, garde, lecteur, horloge
        self.documents = documents

    @property
    def k(self) -> int:
        return self.moteur.matrice.k

    # -- audit -----------------------------------------------------------------------------
    def _ecrire(self, principal: Principal, evenement: str, charge: dict[str, Any]) -> int:
        return self.audit.append(principal.sub, principal.famille, evenement, charge).seq

    def _refuser(
        self, principal: Principal, question: str, refus: Refus, **contexte: Any
    ) -> dict[str, Any]:
        reference = None
        if self.documents is not None and not refus.erreur:
            portee = contexte_de(principal, self.moteur)
            reference = reference_politique(
                refus.motif, self.documents.corpus, portee.famille, portee.habilitation,
                portee.produit,
            )  # fmt: skip
        seq = self._ecrire(
            principal, EVENT_REFUS,
            {"question": question[:MAX_QUESTION], "motif": refus.motif, "code": refus.code,
             "statut": refus.statut,
             **({"reference": reference["document"]} if reference else {}), **contexte},
        )  # fmt: skip
        return reponse_refus(refus, mode_llm=self.llm.mode, audit_seq=seq, reference=reference)

    # -- pipeline --------------------------------------------------------------------------
    def ask(self, principal: Principal, question: str) -> dict[str, Any]:
        try:
            return self._traiter(principal, question)
        except ComposantIndisponible as exc:
            raise ErreurApi(
                503, f"{exc.composant}_indisponible", _DETAIL_503[exc.composant]
            ) from exc
        except GrapheIndisponible as exc:
            raise ErreurApi(503, "semantique_indisponible", _DETAIL_503["semantique"]) from exc

    def requete(self, principal: Principal, brute: dict[str, Any]) -> dict[str, Any]:
        """Requête sémantique déjà formée (tableaux de bord) : la même chaîne que `ask`, sans LLM.

        La requête vient du navigateur : elle est validée contre le contexte du profil comme une
        sortie du LLM, puis suit le PDP, la compilation, l'anti-inférence et l'audit.
        """
        try:
            return self._traiter_requete(principal, brute)
        except GrapheIndisponible as exc:
            raise ErreurApi(503, "semantique_indisponible", _DETAIL_503["semantique"]) from exc

    def _traiter_requete(self, principal: Principal, brute: dict[str, Any]) -> dict[str, Any]:
        maintenant = self.horloge()
        contexte = calculer_contexte(
            self.modele, self.moteur, principal, maintenant,
            candidats=self.graphe.candidats(principal.famille), synonymes=(),
        )  # fmt: skip
        try:
            if contexte.vide:
                raise Refus("rbac", "contexte_vide", "Aucune donnée n'est ouverte à votre profil.")
            try:
                validee = valider(brute, contexte, self.modele)
            except Rejet as rejet:
                raise Refus("hors_perimetre", rejet.motif, rejet.explication) from rejet
        except Refus as refus:
            return self._refuser(principal, "", refus, origine="requete")
        return self._executer_requete(
            principal, "", brute, validee, maintenant, origine="requete"
        )

    def _traiter(self, principal: Principal, question: str) -> dict[str, Any]:
        maintenant = self.horloge()
        try:
            texte = normaliser(question)
            interp = interpreter(
                texte, principal, modele=self.modele, moteur=self.moteur, graphe=self.graphe,
                llm=self.llm, maintenant=maintenant,
                corpus=self.documents.corpus if self.documents else None,
            )  # fmt: skip
        except QuestionDocumentaire as documentaire:
            return self._repondre_documents(principal, texte, documentaire)
        except Refus as refus:
            return self._refuser(principal, question, refus)
        return self._executer_requete(principal, texte, interp.brute, interp.requete, maintenant)

    def _executer_requete(
        self,
        principal: Principal,
        texte: str,
        brute: dict[str, Any],
        requete: RequeteValidee,
        maintenant: datetime,
        **origine: str,
    ) -> dict[str, Any]:
        """PDP, compilation, contrôle du SQL, audit, anti-inférence, exécution."""
        decision = decider(requete, self.modele, self.moteur, principal, maintenant)
        if not decision.accordee:
            return self._refuser(
                principal, texte, refus_de(decision), decision=decision.to_dict(),
                requete=brute, **origine,
            )  # fmt: skip

        try:
            compilation = compiler_requete(
                requete, self.modele, self.k, decision,
                lambda cible: self.graphe.chemin(self.modele.racine, cible),
            )  # fmt: skip
            controler_sql(compilation, self.modele, self.k)
        except Refus as refus:
            return self._refuser(
                principal, texte, refus, decision=decision.to_dict(), requete=brute, **origine
            )  # fmt: skip

        seq = self._ecrire(
            principal, EVENT_REQUETE,
            {"question": texte, "requete": brute, "decision": decision.to_dict(),
             "sql": compilation.sql, "relations": list(compilation.relations), **origine},
        )  # fmt: skip
        verdict = self.garde.admettre(
            principal.sub, compilation.groupes_sql, seq, maintenant, compilation.params
        )
        if not verdict.ok:
            return self._refus_inference(principal, texte, seq, verdict)

        try:
            resultat = executer(self.lecteur, compilation, self.k)
        except SortieBloquee:
            refus = Refus(
                "k_anonymat", "sortie:k_anonymat", "Résultat bloqué : un groupe a moins de "
                f"{self.k} clients.",
            )  # fmt: skip
            return self._refuser(principal, texte, refus, requete_audit_seq=seq)
        except ErreurExecution as exc:
            refus = Refus("hors_perimetre", "execution", "La requête n'a pas pu être exécutée.",
                          erreur=True)  # fmt: skip
            return self._refuser(
                principal, texte, refus, requete_audit_seq=seq, detail=str(exc)[:200]
            )  # fmt: skip

        self._ecrire(
            principal, EVENT_RESULTAT,
            {"requete_audit_seq": seq, "lignes": len(resultat.lignes), "masques": resultat.masques},
        )  # fmt: skip
        return reponse_ok(
            brute, requete, resultat, self.modele, self.k,
            mode_llm=self.llm.mode, audit_seq=seq,
        )  # fmt: skip

    def _repondre_documents(
        self, principal: Principal, texte: str, documentaire: QuestionDocumentaire
    ) -> dict[str, Any]:
        """Outil `document` : extraits cités tels quels, sans second LLM. L'audit garde les
        identifiants des extraits, jamais leur texte."""
        if self.documents is None:
            if documentaire.repli is not None:  # profil sans donnée et sans documents : refus
                return self._refuser(principal, texte, documentaire.repli)
            raise ComposantIndisponible("documents")
        contexte = contexte_de(principal, self.moteur)
        portee = {"famille": contexte.famille, "habilitation": contexte.habilitation,
                  "produit": contexte.produit}  # fmt: skip
        try:
            resultat = self.documents.rechercher(documentaire.question, contexte)
        except RechercheError as exc:
            # Un extrait non visible ou d'un autre modèle ne sort jamais : fuite à examiner.
            code = "document:fuite" if isinstance(exc, ExtraitNonVisible) else "document:modele"
            refus = Refus("hors_perimetre", code, "La recherche documentaire a échoué.",
                          erreur=True)  # fmt: skip
            return self._refuser(
                principal, texte, refus, requete=documentaire.brute, contexte=portee,
                detail=str(exc)[:200],
            )  # fmt: skip
        if not resultat.pertinent and documentaire.repli is not None:
            return self._refuser(
                principal, texte, documentaire.repli, requete=documentaire.brute, contexte=portee,
                candidats=resultat.candidats,
            )  # fmt: skip
        seq = self._ecrire(
            principal, EVENT_DOCUMENT,
            {"question": texte, "requete": documentaire.brute, "contexte": portee,
             "extraits": references(resultat.extraits), "pertinent": resultat.pertinent,
             "candidats": resultat.candidats, "seuil": self.documents.seuil},
        )  # fmt: skip
        return reponse_documents(
            resultat, self.documents.corpus, mode_llm=self.llm.mode, audit_seq=seq
        )

    def _refus_inference(self, principal: Principal, texte: str, seq: int, verdict) -> dict:
        difference = verdict.reason == DIFFERENCE
        refus = Refus(
            "inference", "inference:difference" if difference else "inference:indisponible",
            "La demande est refusée par le contrôle anti-inférence."
            if difference
            else "Le contrôle anti-inférence est indisponible : réessayez plus tard.",
        )  # fmt: skip
        conflit = verdict.conflict
        self._ecrire(
            principal, EVENT_INFERENCE,
            {"requete_audit_seq": seq, "raison": verdict.reason,
             "diff": conflit.diff if conflit else None,
             "avec_audit_seq": conflit.with_audit_seq if conflit else None},
        )  # fmt: skip
        return self._refuser(principal, texte, refus, requete_audit_seq=seq)

