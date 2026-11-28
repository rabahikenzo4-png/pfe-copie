"""20 questions annotées (vérité de référence de la Phase 5, ADR 0008).

`needs` = ce que le LLM devra extraire de la question (Phase 6) ; `expected` = sélection minimale
attendue ; `unmet` = besoins qu'aucune colonne autorisée ne peut satisfaire. Les annotations sont
vérifiées indépendamment par un oracle d'énumération exhaustive (oracle.py).
"""

from dataclasses import dataclass

from sga.iam.models import Role
from sga.optimizer import Need

AM, DS, PO = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST, Role.PRODUCT_OWNER
DE, AI = Role.DATA_ENGINEER, Role.AUDITEUR_INTERNE


@dataclass(frozen=True)
class Question:
    id: str
    role: Role
    text: str
    aggregated: bool
    needs: tuple[Need, ...]
    expected: frozenset[str]
    unmet: tuple[str, ...] = ()
    cohort: int | None = 100
    violations: tuple[str, ...] = ()


def need(name, importance=1.0, **alternatives):
    return Need(name, importance, dict(alternatives))


QUESTIONS = [
    # ---------------- Analyste_Marketing (7) ----------------
    Question(
        "A1", AM, "Combien de clients par segment et par wilaya ?", True,
        (need("segment", libelle_segment=1.0), need("geographie", wilaya=1.0, code_agence=0.7)),
        frozenset({"libelle_segment", "wilaya"}),
    ),
    Question(
        "A2", AM, "Quel est le score d'attrition moyen par profil SGA ?", True,
        (need("attrition", score_attrition=1.0),
         need("profil", libelle_profil_sga=1.0, libelle_segment=0.6)),
        frozenset({"libelle_profil_sga", "score_attrition"}),
    ),
    Question(
        "A3", AM, "Quel est le taux d'équipement en carte par wilaya ?", True,
        (need("carte", top_carte=1.0, score_appetence_carte=0.4), need("geographie", wilaya=1.0)),
        frozenset({"top_carte", "wilaya"}),
    ),
    Question(
        "A4", AM, "Quelle est l'appétence pour l'application mobile par segment ?", True,
        (need("appetence_appli", score_appetence_appli=1.0, appli=0.5),
         need("segment", libelle_segment=1.0)),
        frozenset({"libelle_segment", "score_appetence_appli"}),
    ),
    Question(
        "A5", AM, "Combien de clients actifs par agence ?", True,
        (need("activite", top_client_actif=1.0, top_csm=0.6),
         need("agence", code_agence=1.0, wilaya=0.5)),
        frozenset({"code_agence", "top_client_actif"}),
    ),
    Question(
        "A6", AM, "Quel est le montant moyen des débits de janvier par segment ?", True,
        (need("flux", debit_janv=1.0, freq_debit_janv=0.3), need("segment", libelle_segment=1.0)),
        frozenset({"debit_janv", "libelle_segment"}),
    ),
    Question(  # flux en agrégat seul : refusés hors agrégat -> besoin non satisfait
        "A7", AM, "Quel est le montant des débits de janvier de chaque client ?", False,
        (need("identifiant", radical=1.0), need("flux", debit_janv=1.0, freq_debit_janv=0.3)),
        frozenset({"radical"}), unmet=("flux",),
    ),
    # ---------------- Data_Scientist (6) ----------------
    Question(
        "D1", DS, "Constituer un jeu d'entraînement churn (attrition, âge, wilaya, carte).",
        False,
        (need("cible", 1.0, score_attrition=1.0), need("age", 0.8, age=1.0),
         need("geographie", 0.5, wilaya=1.0, code_agence=0.7),
         need("carte", 0.7, top_carte=1.0, score_appetence_carte=0.4),
         need("activite", 0.8, top_client_actif=1.0, top_csm=0.6),
         need("identifiant_pseudonymise", 0.6, radical=1.0)),
        frozenset({"radical", "age", "wilaya", "top_client_actif", "score_attrition", "top_carte"}),
    ),
    Question(
        "D2", DS, "Étudier le comportement des flux : débits et crédits de janvier.", False,
        (need("debit", debit_janv=1.0, freq_debit_janv=0.4),
         need("credit", credit_janv=1.0, freq_credit_janv=0.4)),
        frozenset({"debit_janv", "credit_janv"}),
    ),
    Question(
        "D3", DS, "Quelle corrélation entre crédit PPI et appétence PPI ?", True,
        (need("ppi", top_credit_ppi=1.0), need("appetence_ppi", score_appetence_ppi=1.0)),
        frozenset({"top_credit_ppi", "score_appetence_ppi"}),
    ),
    Question(
        "D4", DS, "Quelle est la distribution de l'âge par profil SGA ?", True,
        (need("age", age=1.0), need("profil", libelle_profil_sga=1.0, libelle_segment=0.5)),
        frozenset({"age", "libelle_profil_sga"}),
    ),
    Question(  # substitution : moindre privilège (top_engagement plutôt qu'un crédit Haute)
        "D5", DS, "Quelle part de clients ont un engagement bancaire, par agence ?", True,
        (need("engagement", top_engagement=1.0, top_credit_ppi=1.0, top_credit_ppo=1.0,
              credit_moto=1.0, credit_location=1.0),
         need("agence", code_agence=1.0)),
        frozenset({"code_agence", "top_engagement"}),
    ),
    Question(  # cohorte trop petite (k = 15) : tout est refusé
        "D6", DS, "Explorer un petit sous-groupe de 8 clients à forte attrition.", False,
        (need("identifiant_pseudonymise", radical=1.0), need("attrition", score_attrition=1.0)),
        frozenset(), unmet=("identifiant_pseudonymise", "attrition"), cohort=8,
        violations=("k_anonymity",),
    ),
    # ---------------- Product_Owner (4) ----------------
    Question(
        "P1", PO, "Quel est le taux de détention de carte par segment ?", True,
        (need("carte", top_carte=1.0, score_appetence_carte=0.4),
         need("segment", libelle_segment=1.0)),
        frozenset({"libelle_segment", "top_carte"}),
    ),
    Question(
        "P2", PO, "Quelle part de clients ont un crédit PPI ou PPO, par profil ?", True,
        (need("ppi", top_credit_ppi=1.0), need("ppo", top_credit_ppo=1.0),
         need("profil", libelle_profil_sga=1.0)),
        frozenset({"libelle_profil_sga", "top_credit_ppi", "top_credit_ppo"}),
    ),
    Question(  # wilaya et agence refusées au Product_Owner
        "P3", PO, "Épargne et appétence épargne par wilaya ?", True,
        (need("epargne", top_epargne=1.0), need("appetence", score_appetence_epargne=1.0),
         need("geographie", wilaya=1.0, code_agence=0.7)),
        frozenset({"top_epargne", "score_appetence_epargne"}), unmet=("geographie",),
    ),
    Question(  # flux refusés au Product_Owner
        "P4", PO, "Quels flux de janvier par produit carte ?", True,
        (need("flux", debit_janv=1.0, credit_janv=0.9), need("produit", top_carte=1.0)),
        frozenset({"top_carte"}), unmet=("flux",),
    ),
    # ---------------- Data_Engineer et Auditeur_Interne (3) : aucune donnée client ----------------
    Question(
        "E1", DE, "Combien de clients par wilaya ?", True,
        (need("geographie", wilaya=1.0), need("volume", libelle_segment=1.0)),
        frozenset(), unmet=("geographie", "volume"),
    ),
    Question(
        "E2", DE, "Quelle est la moyenne des débits de janvier ?", True,
        (need("flux", debit_janv=1.0, freq_debit_janv=0.5),),
        frozenset(), unmet=("flux",),
    ),
    Question(
        "I1", AI, "Lister les clients à risque d'attrition.", False,
        (need("identifiant", radical=1.0), need("attrition", score_attrition=1.0)),
        frozenset(), unmet=("identifiant", "attrition"),
    ),
]  # fmt: skip

assert len(QUESTIONS) == 20 and len({q.id for q in QUESTIONS}) == 20
