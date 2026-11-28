-- Phase 7 : anti-inférence (ADR 0010). Les tables du RAG (rag_documents, rag_chunks) seront
-- ajoutées à ce même fichier plus tard. Script IDEMPOTENT : réapplicable sans perte sur une base
-- existante (les scripts d'init ne s'exécutent qu'à la création du volume).

-- Rôle dédié au détecteur d'attaques par différence : lit la vue et client_index, rien d'autre.
-- NOLOGIN ici ; 05_passwords.sh (ou ALTER ROLE à la main) active la connexion.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'sga_inference') THEN
        CREATE ROLE sga_inference NOLOGIN;
    END IF;
END $$;

-- Index dense des clients : chaque radical a un rang stable idx (0..N-1), utilisé comme position
-- de bit dans les ensembles de clients (bitsets) des groupes de résultat. Pas de clé étrangère :
-- le chargeur doit pouvoir faire TRUNCATE de dim_clients.
CREATE TABLE IF NOT EXISTS client_index (
    radical  char(8)  PRIMARY KEY,
    idx      integer  NOT NULL UNIQUE CHECK (idx >= 0)
);

-- Remplissage : seul point d'écriture, appelé par le chargeur (qui n'a aucun SELECT). Ajoute les
-- radicaux manquants à la suite des rangs existants (les rangs déjà attribués ne changent jamais :
-- les bitsets déjà stockés restent valides). Retourne le nombre de radicaux ajoutés.
CREATE OR REPLACE FUNCTION refresh_client_index() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_next  integer;
    v_added integer;
BEGIN
    LOCK TABLE client_index IN EXCLUSIVE MODE;
    SELECT COALESCE(MAX(idx) + 1, 0) INTO v_next FROM client_index;
    INSERT INTO client_index (radical, idx)
    SELECT d.radical, v_next + (row_number() OVER (ORDER BY d.radical))::integer - 1
    FROM dim_clients d
    WHERE NOT EXISTS (SELECT 1 FROM client_index c WHERE c.radical = d.radical);
    GET DIAGNOSTICS v_added = ROW_COUNT;
    RETURN v_added;
END $$;

REVOKE ALL ON client_index FROM PUBLIC;
REVOKE ALL ON FUNCTION refresh_client_index() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION refresh_client_index() TO sga_loader;

GRANT USAGE ON SCHEMA public TO sga_inference;
GRANT SELECT ON v_clients_39_vars, client_index TO sga_inference;
