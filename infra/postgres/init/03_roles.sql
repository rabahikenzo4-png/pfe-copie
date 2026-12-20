-- Rôles SoD (séparation des tâches). NOLOGIN ici ; 05_passwords.sh active la connexion.
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY[
        'sga_loader', 'sga_app_reader', 'sga_data_engineer', 'sga_auditor', 'sga_audit_writer',
        'sga_inference', 'sga_rag_reader', 'sga_rag_writer',  -- P8 : droits accordés avec la table du RAG
        'sga_auth',  -- P3 : comptes et sessions, schéma iam (12_iam.sql)
        'sga_mkt'    -- P9.5 : campagnes et exports (16_mkt.sql)
    ]
    LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO sga_loader, sga_app_reader, sga_data_engineer, sga_inference;

-- Les droits sur les données sont accordés par schéma : `core` et `ref` (09 à 11, 14), `iam` (12),
-- `securite` (13). Le rôle auditeur n'a aucun accès aux tables commerciales.

-- Data Engineer : administre son schéma `eng`. Aucun SELECT sur les données clients (SoD).
CREATE SCHEMA IF NOT EXISTS eng;
GRANT ALL ON SCHEMA eng TO sga_data_engineer;
