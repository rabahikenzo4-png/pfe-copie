#!/bin/bash
# Active la connexion des rôles SoD avec les mots de passe de .env (valeurs de dev uniquement).
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    ALTER ROLE sga_loader        LOGIN PASSWORD '${SGA_LOADER_PASSWORD:-change-me}';
    ALTER ROLE sga_app_reader    LOGIN PASSWORD '${SGA_APP_READER_PASSWORD:-change-me}';
    ALTER ROLE sga_data_engineer LOGIN PASSWORD '${SGA_DATA_ENGINEER_PASSWORD:-change-me}';
    ALTER ROLE sga_auditor       LOGIN PASSWORD '${SGA_AUDITOR_PASSWORD:-change-me}';
    ALTER ROLE sga_audit_writer  LOGIN PASSWORD '${SGA_AUDIT_WRITER_PASSWORD:-change-me}';
    ALTER ROLE sga_inference     LOGIN PASSWORD '${SGA_INFERENCE_PASSWORD:-change-me}';
    ALTER ROLE sga_rag_reader    LOGIN PASSWORD '${SGA_RAG_READER_PASSWORD:-change-me}';
    ALTER ROLE sga_rag_writer    LOGIN PASSWORD '${SGA_RAG_WRITER_PASSWORD:-change-me}';
    ALTER ROLE midpoint          LOGIN PASSWORD '${SGA_MIDPOINT_DB_PASSWORD:-change-me}';
EOSQL
