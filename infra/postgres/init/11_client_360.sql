-- GÉNÉRÉ par `python -m sga.policy.ddl` : ne pas éditer.
-- Source : policy/catalogue.yaml (colonnes de la vue : 41, clé technique comprise).
-- Une ligne par client, dénormalisée : lue par sga_app_reader, rafraîchie après chaque chargement.
CREATE MATERIALIZED VIEW copilot.client_360 AS
WITH produits AS (
    SELECT id_client,
           bool_or(code_produit = 'cheque_115') AS cpt_cheque_dinars_115,
           bool_or(code_produit = 'devise_122') AS cpt_devise_122,
           bool_or(code_produit = 'ccp_128') AS cpt_ccp_128,
           bool_or(code_produit = 'epargne') AS top_epargne,
           bool_or(code_produit = 'carte') AS top_carte,
           bool_or(code_produit = 'pack') AS pack,
           bool_or(code_produit = 'appli') AS appli,
           bool_or(code_produit = 'ppi') AS top_credit_ppi,
           bool_or(code_produit = 'ppo') AS top_credit_ppo,
           bool_or(code_produit = 'moto') AS credit_moto,
           bool_or(code_produit = 'location') AS credit_location
      FROM core.client_produit
     GROUP BY id_client
),
scores AS (
    SELECT id_client,
           MAX(valeur) FILTER (WHERE code_modele = 'attrition') AS score_attrition,
           MAX(valeur) FILTER (WHERE code_modele = 'app_epargne') AS score_appetence_epargne,
           MAX(valeur) FILTER (WHERE code_modele = 'app_carte') AS score_appetence_carte,
           MAX(valeur) FILTER (WHERE code_modele = 'app_appli') AS score_appetence_appli,
           MAX(valeur) FILTER (WHERE code_modele = 'app_ppi') AS score_appetence_ppi,
           MAX(valeur) FILTER (WHERE code_modele = 'app_ppo') AS score_appetence_ppo
      FROM (SELECT DISTINCT ON (id_client, code_modele)
                   id_client, code_modele, valeur
              FROM core.client_score
             ORDER BY id_client, code_modele, date_calcul DESC) dernier
     GROUP BY id_client
),
flux AS (
    SELECT id_client,
           MAX(debit_montant) FILTER (WHERE EXTRACT(MONTH FROM mois) = 1) AS debit_janv,
           MAX(debit_freq) FILTER (WHERE EXTRACT(MONTH FROM mois) = 1) AS freq_debit_janv,
           MAX(credit_montant) FILTER (WHERE EXTRACT(MONTH FROM mois) = 1) AS credit_janv,
           MAX(credit_freq) FILTER (WHERE EXTRACT(MONTH FROM mois) = 1) AS freq_credit_janv,
           MAX(debit_montant) FILTER (WHERE EXTRACT(MONTH FROM mois) = 2) AS debit_fev,
           MAX(debit_freq) FILTER (WHERE EXTRACT(MONTH FROM mois) = 2) AS freq_debit_fev,
           MAX(credit_montant) FILTER (WHERE EXTRACT(MONTH FROM mois) = 2) AS credit_fev,
           MAX(credit_freq) FILTER (WHERE EXTRACT(MONTH FROM mois) = 2) AS freq_credit_fev,
           MAX(debit_montant) FILTER (WHERE EXTRACT(MONTH FROM mois) = 3) AS debit_mars,
           MAX(debit_freq) FILTER (WHERE EXTRACT(MONTH FROM mois) = 3) AS freq_debit_mars,
           MAX(credit_montant) FILTER (WHERE EXTRACT(MONTH FROM mois) = 3) AS credit_mars,
           MAX(credit_freq) FILTER (WHERE EXTRACT(MONTH FROM mois) = 3) AS freq_credit_mars
      FROM core.mouvement_mensuel
     GROUP BY id_client
)
SELECT c.id_client,
       c.age,
       ((c.age / 10) * 10)::text || '-' || ((c.age / 10) * 10 + 9)::text AS tranche_age,
       c.date_entree_relation,
       EXTRACT(YEAR FROM c.date_entree_relation)::smallint AS annee_entree,
       c.code_agence,
       w.libelle AS wilaya,
       seg.libelle AS segment,
       cat.libelle AS categorie_client,
       c.top_client_actif,
       c.top_csm,
       COALESCE(p.cpt_cheque_dinars_115, false) AS cpt_cheque_dinars_115,
       COALESCE(p.cpt_devise_122, false) AS cpt_devise_122,
       COALESCE(p.cpt_ccp_128, false) AS cpt_ccp_128,
       COALESCE(p.top_epargne, false) AS top_epargne,
       COALESCE(p.top_carte, false) AS top_carte,
       COALESCE(p.pack, false) AS pack,
       COALESCE(p.appli, false) AS appli,
       COALESCE(p.top_credit_ppi, false) AS top_credit_ppi,
       COALESCE(p.top_credit_ppo, false) AS top_credit_ppo,
       COALESCE(p.credit_moto, false) AS credit_moto,
       COALESCE(p.credit_location, false) AS credit_location,
       c.top_engagement,
       s.score_attrition,
       s.score_appetence_epargne,
       s.score_appetence_carte,
       s.score_appetence_appli,
       s.score_appetence_ppi,
       s.score_appetence_ppo,
       f.debit_janv,
       f.freq_debit_janv,
       f.credit_janv,
       f.freq_credit_janv,
       f.debit_fev,
       f.freq_debit_fev,
       f.credit_fev,
       f.freq_credit_fev,
       f.debit_mars,
       f.freq_debit_mars,
       f.credit_mars,
       f.freq_credit_mars
  FROM core.client c
  JOIN ref.segment seg ON seg.id_segment = c.id_segment
  JOIN ref.categorie_client cat ON cat.id_categorie = c.id_categorie
  JOIN ref.wilaya w ON w.code_wilaya = c.code_wilaya
  LEFT JOIN produits p ON p.id_client = c.id_client
  LEFT JOIN scores s ON s.id_client = c.id_client
  LEFT JOIN flux f ON f.id_client = c.id_client;

-- Index unique : obligatoire pour REFRESH MATERIALIZED VIEW CONCURRENTLY.
CREATE UNIQUE INDEX client_360_id_client ON copilot.client_360 (id_client);
CREATE INDEX client_360_wilaya ON copilot.client_360 (wilaya);
CREATE INDEX client_360_segment ON copilot.client_360 (segment);
CREATE INDEX client_360_agence ON copilot.client_360 (code_agence);

-- Le chargeur n'a aucun droit de lecture ni sur la vue ni sur core : il ne peut que la rafraîchir.
CREATE FUNCTION copilot.rafraichir_client_360() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, copilot
AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY copilot.client_360;
END;
$$;

REVOKE ALL ON FUNCTION copilot.rafraichir_client_360() FROM PUBLIC;
GRANT USAGE ON SCHEMA copilot TO sga_app_reader, sga_loader;
GRANT SELECT ON copilot.client_360 TO sga_app_reader;
GRANT EXECUTE ON FUNCTION copilot.rafraichir_client_360() TO sga_loader;
