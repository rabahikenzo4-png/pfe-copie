-- Phase 1 : schéma hybride Long + Vue T1 (ADR 0003). Colonnes en snake_case.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- HMAC du pseudonyme du radical (D4)

CREATE TABLE dim_clients (
    radical                  char(8)       PRIMARY KEY,
    date_entree_relation     date          NOT NULL,
    age                      smallint      NOT NULL CHECK (age BETWEEN 18 AND 100),
    libelle_profil_sga       text          NOT NULL,
    wilaya                   text          NOT NULL,
    code_agence              char(3)       NOT NULL,
    libelle_segment          text          NOT NULL,
    top_client_actif         smallint      NOT NULL CHECK (top_client_actif IN (0, 1)),
    score_attrition          numeric(5,4)  NOT NULL CHECK (score_attrition BETWEEN 0 AND 1),
    top_csm                  smallint      NOT NULL CHECK (top_csm IN (0, 1)),
    cpt_cheque_dinars_115    smallint      NOT NULL CHECK (cpt_cheque_dinars_115 IN (0, 1)),
    cpt_devise_122           smallint      NOT NULL CHECK (cpt_devise_122 IN (0, 1)),
    cpt_ccp_128              smallint      NOT NULL CHECK (cpt_ccp_128 IN (0, 1)),
    top_epargne              smallint      NOT NULL CHECK (top_epargne IN (0, 1)),
    score_appetence_epargne  numeric(5,4)  NOT NULL CHECK (score_appetence_epargne BETWEEN 0 AND 1),
    top_carte                smallint      NOT NULL CHECK (top_carte IN (0, 1)),
    score_appetence_carte    numeric(5,4)  NOT NULL CHECK (score_appetence_carte BETWEEN 0 AND 1),
    pack                     smallint      NOT NULL CHECK (pack IN (0, 1)),
    appli                    smallint      NOT NULL CHECK (appli IN (0, 1)),
    score_appetence_appli    numeric(5,4)  NOT NULL CHECK (score_appetence_appli BETWEEN 0 AND 1),
    top_engagement           smallint      NOT NULL CHECK (top_engagement IN (0, 1)),
    top_credit_ppi           smallint      NOT NULL CHECK (top_credit_ppi IN (0, 1)),
    score_appetence_ppi      numeric(5,4)  NOT NULL CHECK (score_appetence_ppi BETWEEN 0 AND 1),
    top_credit_ppo           smallint      NOT NULL CHECK (top_credit_ppo IN (0, 1)),
    score_appetence_ppo      numeric(5,4)  NOT NULL CHECK (score_appetence_ppo BETWEEN 0 AND 1),
    credit_moto              smallint      NOT NULL CHECK (credit_moto IN (0, 1)),
    credit_location          smallint      NOT NULL CHECK (credit_location IN (0, 1))
);

CREATE TABLE fact_flux_mensuels (
    radical      char(8)        NOT NULL REFERENCES dim_clients (radical),
    mois         smallint       NOT NULL CHECK (mois BETWEEN 1 AND 12),
    debit        numeric(14,2)  NOT NULL CHECK (debit >= 0),
    freq_debit   smallint       NOT NULL CHECK (freq_debit >= 0),
    credit       numeric(14,2)  NOT NULL CHECK (credit >= 0),
    freq_credit  smallint       NOT NULL CHECK (freq_credit >= 0),
    PRIMARY KEY (radical, mois)
);

-- Table de correspondance colonnes SQL <-> libellés métiers (remplie par 04_ref_colonnes.sql).
CREATE TABLE ref_colonnes (
    num             smallint  PRIMARY KEY,
    colonne         text      NOT NULL UNIQUE,
    libelle_metier  text      NOT NULL,
    type_metier     text      NOT NULL,
    sensibilite     text      NOT NULL CHECK (sensibilite IN ('Haute', 'Moyenne', 'Faible')),
    description     text      NOT NULL,
    table_source    text      NOT NULL
);
