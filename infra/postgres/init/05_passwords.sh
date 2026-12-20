#!/bin/bash
# Active la connexion des rôles SoD avec les mots de passe de .env (aucune valeur par défaut : le script échoue si une variable manque).
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    ALTER ROLE sga_loader        LOGIN PASSWORD '${SGA_LOADER_PASSWORD:?SGA_LOADER_PASSWORD manquant}';
    ALTER ROLE sga_app_reader    LOGIN PASSWORD '${SGA_APP_READER_PASSWORD:?SGA_APP_READER_PASSWORD manquant}';
    ALTER ROLE sga_data_engineer LOGIN PASSWORD '${SGA_DATA_ENGINEER_PASSWORD:?SGA_DATA_ENGINEER_PASSWORD manquant}';
    ALTER ROLE sga_auditor       LOGIN PASSWORD '${SGA_AUDITOR_PASSWORD:?SGA_AUDITOR_PASSWORD manquant}';
    ALTER ROLE sga_audit_writer  LOGIN PASSWORD '${SGA_AUDIT_WRITER_PASSWORD:?SGA_AUDIT_WRITER_PASSWORD manquant}';
    ALTER ROLE sga_inference     LOGIN PASSWORD '${SGA_INFERENCE_PASSWORD:?SGA_INFERENCE_PASSWORD manquant}';
    ALTER ROLE sga_rag_reader    LOGIN PASSWORD '${SGA_RAG_READER_PASSWORD:?SGA_RAG_READER_PASSWORD manquant}';
    ALTER ROLE sga_rag_writer    LOGIN PASSWORD '${SGA_RAG_WRITER_PASSWORD:?SGA_RAG_WRITER_PASSWORD manquant}';
    ALTER ROLE sga_mkt           LOGIN PASSWORD '${SGA_MKT_PASSWORD:?SGA_MKT_PASSWORD manquant}';
    ALTER ROLE sga_auth          LOGIN PASSWORD '${SGA_AUTH_PASSWORD:?SGA_AUTH_PASSWORD manquant}';
EOSQL
