-- Rôles SoD (séparation des tâches). NOLOGIN ici ; 05_passwords.sh active la connexion.
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY[
        'sga_loader', 'sga_app_reader', 'sga_data_engineer', 'sga_auditor', 'sga_audit_writer',
        'sga_inference', 'sga_rag_reader', 'sga_rag_writer',  -- Phase 7 : droits accordés par 07
        'midpoint'  -- Phase 8 : base dédiée créée par 08_midpoint.sql (05 s'exécute avant 07 et 08)
    ]
    LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO sga_loader, sga_app_reader, sga_data_engineer;

-- Chargeur synthétique : écriture seule (aucun SELECT).
GRANT INSERT, TRUNCATE ON dim_clients, fact_flux_mensuels TO sga_loader;

-- Application (PEP / sql_guard) : lecture seule de la vue 39 variables et du dictionnaire.
-- Les vues s'exécutent avec les droits de leur propriétaire : aucun droit sur les tables de base.
GRANT SELECT ON v_clients_39_vars, ref_colonnes TO sga_app_reader;

-- Data Engineer : administre son schéma `eng`, voit les métadonnées et métriques anonymisées.
-- Aucun SELECT sur les données clients (SoD).
CREATE SCHEMA IF NOT EXISTS eng;
GRANT ALL ON SCHEMA eng TO sga_data_engineer;
GRANT SELECT ON ref_colonnes, v_qualite_donnees TO sga_data_engineer;

-- Auditeur : aucun accès aux tables commerciales (le journal d'audit arrive en Phase 4).
