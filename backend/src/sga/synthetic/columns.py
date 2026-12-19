"""Dictionnaire strict des 39 variables (cahier des charges, section 5).

Source unique de vérité : colonnes `snake_case`, libellés métiers, type, sensibilité.
Les 27 premières variables sont les variables fixes du client, les 12 dernières (flux T1) sont
issues de la table longue des flux mensuels. Le schéma de la base est `core`/`ref` (P1).
"""

from __future__ import annotations

from dataclasses import dataclass

HAUTE, MOYENNE, FAIBLE = "Haute", "Moyenne", "Faible"
# Tables sources du dictionnaire des données (nom d'origine, conservé dans `Column.table`).
DIM_TABLE, FLUX_TABLE = "dim_clients", "fact_flux_mensuels"


@dataclass(frozen=True)
class Column:
    num: int
    name: str
    label: str
    kind: str
    sensitivity: str
    description: str
    table: str = DIM_TABLE


def _c(num: int, name: str, label: str, kind: str, sens: str, desc: str) -> Column:
    return Column(num, name, label, kind, sens, desc)


_DIM = [
    # A. Identification, profil client & rattachement réseau (10)
    _c(1, "radical", "Radical", "Identifiant", HAUTE,
       "Identifiant unique du client (PII critique)."),
    _c(2, "date_entree_relation", "Date entrée en relation", "Date", FAIBLE,
       "Début de la relation client-banque."),
    _c(3, "age", "Age", "Numérique", MOYENNE, "Âge du client."),
    _c(4, "libelle_profil_sga", "Libellé profil SGA", "Catégorielle", FAIBLE,
       "Profil commercial attribué au client."),
    _c(5, "wilaya", "Wilaya", "Catégorielle", MOYENNE, "Wilaya de rattachement du client."),
    _c(6, "code_agence", "Code agence", "Catégorielle", MOYENNE,
       "Agence bancaire de rattachement."),
    _c(7, "libelle_segment", "Libellé Segment", "Catégorielle", FAIBLE,
       "Segment marketing existant."),
    _c(8, "top_client_actif", "Top Client Actif", "Binaire", FAIBLE,
       "Statut actif (1) ou inactif (0)."),
    _c(9, "score_attrition", "Score d'attrition", "Numérique", MOYENNE,
       "Risque de désengagement (churn) du client."),
    _c(10, "top_csm", "Top CSM", "Binaire", FAIBLE, "Indicateur client sans mouvement."),
    # B. Équipement comptes, épargne, cartes & digital (11)
    _c(11, "cpt_cheque_dinars_115", "Cpt chèque dinars 115", "Binaire", FAIBLE,
       "Détention d'un compte chèque en dinars (115)."),
    _c(12, "cpt_devise_122", "CPT Devise 122", "Binaire", MOYENNE,
       "Détention d'un compte devise (122)."),
    _c(13, "cpt_ccp_128", "Cpt CCP 128", "Binaire", FAIBLE, "Détention d'un compte CCP (128)."),
    _c(14, "top_epargne", "Top Epargne", "Binaire", FAIBLE, "Détention d'un produit d'épargne."),
    _c(15, "score_appetence_epargne", "Score appétence Epargne", "Numérique", FAIBLE,
       "Probabilité d'intérêt pour l'épargne."),
    _c(16, "top_carte", "Top Carte", "Binaire", FAIBLE, "Détention d'une carte bancaire."),
    _c(17, "score_appetence_carte", "Score appétence Carte", "Numérique", FAIBLE,
       "Appétence pour une carte bancaire."),
    _c(18, "pack", "Pack", "Binaire", FAIBLE, "Détention d'un pack bancaire."),
    _c(19, "appli", "APPLI", "Binaire", FAIBLE, "Utilisation de l'application mobile SGA."),
    _c(20, "score_appetence_appli", "Score appétence APPLI", "Numérique", FAIBLE,
       "Appétence pour l'application mobile."),
    _c(21, "top_engagement", "TOP Engagement", "Binaire", MOYENNE,
       "Existence d'un engagement bancaire global."),
    # C. Engagements & crédits (6)
    _c(22, "top_credit_ppi", "TOP Crédit PPI", "Binaire", HAUTE,
       "Détention d'un crédit PPI (Immobilier)."),
    _c(23, "score_appetence_ppi", "Score appétence PPI", "Numérique", MOYENNE,
       "Appétence pour le crédit PPI."),
    _c(24, "top_credit_ppo", "Top Crédit PPO", "Binaire", HAUTE,
       "Détention d'un crédit PPO (Consommation)."),
    _c(25, "score_appetence_ppo", "Score appétence PPO", "Numérique", MOYENNE,
       "Appétence pour le crédit PPO."),
    _c(26, "credit_moto", "Crédit Moto", "Binaire", HAUTE, "Détention d'un crédit moto."),
    _c(27, "credit_location", "Crédit Location", "Binaire", HAUTE,
       "Détention d'un crédit location."),
]

# D. Flux financiers & fréquences trimestrielles T1 (12) : mois -> (suffixe SQL, libellé)
T1_MOIS = {1: ("janv", "Janv"), 2: ("fev", "Fév"), 3: ("mars", "Mars")}


def _flux() -> list[Column]:
    cols: list[Column] = []
    num = 28
    for sfx, lbl in T1_MOIS.values():
        spec = [
            (f"debit_{sfx}", f"Débit {lbl}", HAUTE, f"Montant des débits en {lbl.lower()}."),
            (f"freq_debit_{sfx}", f"Freq débit {lbl}", MOYENNE,
             f"Fréquence des débits en {lbl.lower()}."),
            (f"credit_{sfx}", f"Crédit {lbl}", HAUTE, f"Montant des crédits en {lbl.lower()}."),
            (f"freq_credit_{sfx}", f"Freq crédit {lbl}", MOYENNE,
             f"Fréquence des crédits en {lbl.lower()}."),
        ]
        for name, label, sens, desc in spec:
            cols.append(Column(num, name, label, "Numérique", sens, desc, FLUX_TABLE))
            num += 1
    return cols


COLUMNS: list[Column] = [*_DIM, *_flux()]
DIM_COLUMNS: list[Column] = _DIM
FLUX_T1_COLUMNS: list[Column] = COLUMNS[27:]

DIM_NAMES = [c.name for c in DIM_COLUMNS]
COLUMN_NAMES = [c.name for c in COLUMNS]
BINARY_COLUMNS = [c.name for c in COLUMNS if c.kind == "Binaire"]
SCORE_COLUMNS = [c.name for c in COLUMNS if c.name.startswith("score_")]

# Colonnes de la table longue des flux mensuels (source du jeu synthétique).
FLUX_TABLE_COLUMNS = ["radical", "mois", "debit", "freq_debit", "credit", "freq_credit"]

assert len(COLUMNS) == 39 and len(DIM_COLUMNS) == 27 and len(FLUX_T1_COLUMNS) == 12
