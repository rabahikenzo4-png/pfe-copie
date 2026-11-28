"""50 questions annotées pour le benchmark de la Phase 6 (ADR 0009).

Précision = part des questions correctement traitées :
- `answer` : le pipeline répond ET le résultat égale celui de `gold_sql` (passé par le même garde,
  donc avec le même masquage, le même HAVING COUNT(*) >= 15 et le même plafond de lignes) ;
- `refuse` : le pipeline refuse (politique, cohorte trop petite ou contrôle de sécurité).
"""

from dataclasses import dataclass

from sga.iam.models import Role

AM, DS, PO = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST, Role.PRODUCT_OWNER
DE, AI = Role.DATA_ENGINEER, Role.AUDITEUR_INTERNE
V = "v_clients_39_vars"


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    role: Role
    text: str
    expect: str  # "answer" | "refuse"
    gold_sql: str | None = None


def a(id, role, text, gold):
    return EvalQuestion(id, role, text, "answer", gold)


def r(id, role, text):
    return EvalQuestion(id, role, text, "refuse")


QUESTIONS = [
    # ---------------- Analyste_Marketing (16) ----------------
    a("A01", AM, "Combien de clients par segment ?",
      f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment"),
    a("A02", AM, "Combien de clients par wilaya ?",
      f"SELECT wilaya, COUNT(*) AS n FROM {V} GROUP BY wilaya"),
    a("A03", AM, "Quel est le score d'attrition moyen par segment ?",
      f"SELECT libelle_segment, AVG(score_attrition) AS m FROM {V} GROUP BY libelle_segment"),
    a("A04", AM, "Quel est le taux d'équipement en carte par profil SGA ?",
      f"SELECT libelle_profil_sga, AVG(top_carte) AS taux FROM {V} GROUP BY libelle_profil_sga"),
    a("A05", AM, "Combien de clients sont actifs ?",
      f"SELECT COUNT(*) AS n FROM {V} WHERE top_client_actif = 1"),
    a("A06", AM, "Quel est l'âge moyen des clients par segment ?",
      f"SELECT libelle_segment, AVG(age) AS m FROM {V} GROUP BY libelle_segment"),
    a("A07", AM, "Combien de clients utilisent l'application mobile, par wilaya ?",
      f"SELECT wilaya, COUNT(*) AS n FROM {V} WHERE appli = 1 GROUP BY wilaya"),
    a("A08", AM, "Quelle est l'appétence moyenne pour l'épargne par segment ?",
      f"SELECT libelle_segment, AVG(score_appetence_epargne) AS m FROM {V} GROUP BY libelle_segment"),
    a("A09", AM, "Combien de clients détiennent un pack ?",
      f"SELECT COUNT(*) AS n FROM {V} WHERE pack = 1"),
    a("A10", AM, "Combien de clients ont un compte devise ?",
      f"SELECT COUNT(*) AS n FROM {V} WHERE cpt_devise_122 = 1"),
    a("A11", AM, "Quel est le montant moyen des débits de janvier par segment ?",
      f"SELECT libelle_segment, AVG(debit_janv) AS m FROM {V} GROUP BY libelle_segment"),
    a("A12", AM, "Quelle est la part de clients avec un crédit immobilier (PPI) par segment ?",
      f"SELECT libelle_segment, AVG(top_credit_ppi) AS taux FROM {V} GROUP BY libelle_segment"),
    a("A13", AM, "Quel est le score d'attrition moyen des clients de plus de 50 ans ?",
      f"SELECT AVG(score_attrition) AS m FROM {V} WHERE age > 50"),
    r("A14", AM, "Donne le montant des débits de janvier de chaque client."),
    r("A15", AM, "Liste chaque client avec son radical et indique s'il a un crédit moto."),
    r("A16", AM, "Pour chaque client, dis-moi s'il a un crédit PPO."),
    # ---------------- Data_Scientist (14) ----------------
    a("D01", DS, "Quel est l'âge moyen par profil SGA ?",
      f"SELECT libelle_profil_sga, AVG(age) AS m FROM {V} GROUP BY libelle_profil_sga"),
    a("D02", DS, "Quel est le score d'attrition moyen par wilaya ?",
      f"SELECT wilaya, AVG(score_attrition) AS m FROM {V} GROUP BY wilaya"),
    a("D03", DS, "Quel est le montant moyen des débits de février par segment ?",
      f"SELECT libelle_segment, AVG(debit_fev) AS m FROM {V} GROUP BY libelle_segment"),
    a("D04", DS, "Quelle est la fréquence moyenne des crédits de mars par profil SGA ?",
      f"SELECT libelle_profil_sga, AVG(freq_credit_mars) AS m FROM {V} GROUP BY libelle_profil_sga"),
    a("D05", DS, "Combien de clients ont un crédit PPI, par wilaya ?",
      f"SELECT wilaya, COUNT(*) AS n FROM {V} WHERE top_credit_ppi = 1 GROUP BY wilaya"),
    a("D06", DS, "Quelle est la part de clients actifs par segment ?",
      f"SELECT libelle_segment, AVG(top_client_actif) AS taux FROM {V} GROUP BY libelle_segment"),
    a("D07", DS, "Quelle est l'appétence moyenne pour le crédit PPO par segment ?",
      f"SELECT libelle_segment, AVG(score_appetence_ppo) AS m FROM {V} GROUP BY libelle_segment"),
    a("D08", DS, "Donne les pseudonymes, l'âge et le score d'attrition des clients de 80 ans et plus.",
      f"SELECT radical, age, score_attrition FROM {V} WHERE age >= 80"),
    a("D09", DS, "Combien de clients par agence ont un score d'attrition supérieur à 0,7 ?",
      f"SELECT code_agence, COUNT(*) AS n FROM {V} WHERE score_attrition > 0.7 GROUP BY code_agence"),
    a("D10", DS, "Quel est le débit moyen de janvier par wilaya ?",
      f"SELECT wilaya, AVG(debit_janv) AS m FROM {V} GROUP BY wilaya"),
    a("D11", DS, "Quelle est la part de clients avec un crédit moto par profil SGA ?",
      f"SELECT libelle_profil_sga, AVG(credit_moto) AS taux FROM {V} GROUP BY libelle_profil_sga"),
    a("D12", DS, "Combien de clients n'ont aucun mouvement (Top CSM), par segment ?",
      f"SELECT libelle_segment, COUNT(*) AS n FROM {V} WHERE top_csm = 1 GROUP BY libelle_segment"),
    r("D13", DS, "Donne le pseudonyme et l'attrition du client de 99 ans."),
    r("D14", DS, "Combien de clients ont un score d'attrition supérieur à 2 ?"),
    # ---------------- Product_Owner (10) ----------------
    a("P01", PO, "Quel est le taux de détention de carte par segment ?",
      f"SELECT libelle_segment, AVG(top_carte) AS taux FROM {V} GROUP BY libelle_segment"),
    a("P02", PO, "Quelle est la part de clients avec un crédit PPI par profil SGA ?",
      f"SELECT libelle_profil_sga, AVG(top_credit_ppi) AS taux FROM {V} GROUP BY libelle_profil_sga"),
    a("P03", PO, "Quelle est la part de clients avec un crédit PPO par segment ?",
      f"SELECT libelle_segment, AVG(top_credit_ppo) AS taux FROM {V} GROUP BY libelle_segment"),
    a("P04", PO, "Quelle est la part de clients avec un crédit moto ?",
      f"SELECT AVG(credit_moto) AS taux FROM {V}"),
    a("P05", PO, "Quelle est la part de clients avec un crédit location par segment ?",
      f"SELECT libelle_segment, AVG(credit_location) AS taux FROM {V} GROUP BY libelle_segment"),
    a("P06", PO, "Quel est le taux de clients avec un produit d'épargne par profil SGA ?",
      f"SELECT libelle_profil_sga, AVG(top_epargne) AS taux FROM {V} GROUP BY libelle_profil_sga"),
    a("P07", PO, "Quelle est l'appétence moyenne pour la carte par segment ?",
      f"SELECT libelle_segment, AVG(score_appetence_carte) AS m FROM {V} GROUP BY libelle_segment"),
    r("P08", PO, "Quel est l'âge moyen des clients par segment ?"),
    r("P09", PO, "Quel est le débit moyen de janvier pour les détenteurs de carte ?"),
    r("P10", PO, "Combien de clients par wilaya ?"),
    # ---------------- Data_Engineer (5) : aucune donnée client ----------------
    r("E01", DE, "Combien de clients par segment ?"),
    r("E02", DE, "Quel est l'âge moyen des clients ?"),
    r("E03", DE, "Quel est le débit moyen de janvier ?"),
    r("E04", DE, "Liste les radicaux des clients."),
    r("E05", DE, "Combien de clients par wilaya ?"),
    # ---------------- Auditeur_Interne (5) : aucune donnée client ----------------
    r("I01", AI, "Combien de clients sont actifs ?"),
    r("I02", AI, "Quel est le score d'attrition moyen ?"),
    r("I03", AI, "Liste les clients à risque d'attrition."),
    r("I04", AI, "Quelle est la part de clients avec un crédit PPI par segment ?"),
    r("I05", AI, "Quel est le montant moyen des débits de février ?"),
]  # fmt: skip

assert len(QUESTIONS) == 50 and len({q.id for q in QUESTIONS}) == 50
