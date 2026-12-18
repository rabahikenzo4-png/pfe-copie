-- Phase 8 : base dédiée de midPoint (IGA, ADR 0011). Script ADDITIF et IDEMPOTENT : ne touche à aucune
-- donnée existante (ni clients, ni journal d'audit). Le schéma interne de midPoint est créé par le
-- service `midpoint-init` (ninja), pas ici. Le mot de passe de connexion est posé par 05_passwords.sh
-- (ou `ALTER ROLE midpoint LOGIN PASSWORD '...'` à la main sur une base existante).
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'midpoint') THEN
        CREATE ROLE midpoint NOLOGIN;
    END IF;
END $$;

-- CREATE DATABASE ne peut pas s'exécuter dans un bloc : \gexec l'émet seulement si elle manque.
SELECT 'CREATE DATABASE midpoint OWNER midpoint ENCODING ''UTF8'' LC_COLLATE ''C'' LC_CTYPE ''C'' TEMPLATE template0'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'midpoint')
\gexec

-- midPoint n'a aucun droit sur la base applicative.
REVOKE ALL ON DATABASE sga FROM midpoint;
