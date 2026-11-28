-- Vue exposant exactement les 39 variables (27 de dim_clients + 12 de flux T1 pivotés).
CREATE VIEW v_clients_39_vars AS
SELECT
    c.radical,
    c.date_entree_relation,
    c.age,
    c.libelle_profil_sga,
    c.wilaya,
    c.code_agence,
    c.libelle_segment,
    c.top_client_actif,
    c.score_attrition,
    c.top_csm,
    c.cpt_cheque_dinars_115,
    c.cpt_devise_122,
    c.cpt_ccp_128,
    c.top_epargne,
    c.score_appetence_epargne,
    c.top_carte,
    c.score_appetence_carte,
    c.pack,
    c.appli,
    c.score_appetence_appli,
    c.top_engagement,
    c.top_credit_ppi,
    c.score_appetence_ppi,
    c.top_credit_ppo,
    c.score_appetence_ppo,
    c.credit_moto,
    c.credit_location,
    MAX(f.debit)       FILTER (WHERE f.mois = 1) AS debit_janv,
    MAX(f.freq_debit)  FILTER (WHERE f.mois = 1) AS freq_debit_janv,
    MAX(f.credit)      FILTER (WHERE f.mois = 1) AS credit_janv,
    MAX(f.freq_credit) FILTER (WHERE f.mois = 1) AS freq_credit_janv,
    MAX(f.debit)       FILTER (WHERE f.mois = 2) AS debit_fev,
    MAX(f.freq_debit)  FILTER (WHERE f.mois = 2) AS freq_debit_fev,
    MAX(f.credit)      FILTER (WHERE f.mois = 2) AS credit_fev,
    MAX(f.freq_credit) FILTER (WHERE f.mois = 2) AS freq_credit_fev,
    MAX(f.debit)       FILTER (WHERE f.mois = 3) AS debit_mars,
    MAX(f.freq_debit)  FILTER (WHERE f.mois = 3) AS freq_debit_mars,
    MAX(f.credit)      FILTER (WHERE f.mois = 3) AS credit_mars,
    MAX(f.freq_credit) FILTER (WHERE f.mois = 3) AS freq_credit_mars
FROM dim_clients c
LEFT JOIN fact_flux_mensuels f ON f.radical = c.radical AND f.mois BETWEEN 1 AND 3
GROUP BY c.radical;

-- Métriques techniques anonymisées (aucune donnée client) pour le rôle Data_Engineer.
CREATE VIEW v_qualite_donnees AS
SELECT 'dim_clients'::text AS table_name, count(*)::bigint AS nb_lignes FROM dim_clients
UNION ALL
SELECT 'fact_flux_mensuels'::text, count(*)::bigint FROM fact_flux_mensuels;
