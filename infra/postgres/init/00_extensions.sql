-- Extensions requises par `core` (HMAC du pseudonyme du radical, D4) et par le RAG de P8 (pgvector).
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
