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

-- =============================================================================================
-- RAG documentaire sécurisé (ADR 0010). Filtrage MLS à trois niveaux :
--   1. le PDP calcule la portée visible (compartiment, rang max) ; aucune portée => aucune recherche ;
--   2. row-level security ci-dessous : la portée est passée en paramètre de session (SET LOCAL) ;
--   3. contrôle final en Python de chaque extrait retourné (sga.tools.rag.ensure_visible).
-- =============================================================================================
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['sga_rag_reader', 'sga_rag_writer'] LOOP
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
END $$;

CREATE TABLE IF NOT EXISTS rag_documents (
    doc_id       text      PRIMARY KEY,
    title        text      NOT NULL,
    compartment  smallint  NOT NULL CHECK (compartment BETWEEN 0 AND 2),  -- 0 Métier 1 Technique 2 Audit
    rank         smallint  NOT NULL CHECK (rank BETWEEN 1 AND 3),
    body         text      NOT NULL
);

-- compartment et rank sont dénormalisés sur chaque extrait : la politique RLS les lit sans jointure.
CREATE TABLE IF NOT EXISTS rag_chunks (
    chunk_id     bigserial PRIMARY KEY,
    doc_id       text      NOT NULL REFERENCES rag_documents (doc_id) ON DELETE CASCADE,
    ord          integer   NOT NULL,
    content      text      NOT NULL,
    compartment  smallint  NOT NULL CHECK (compartment BETWEEN 0 AND 2),
    rank         smallint  NOT NULL CHECK (rank BETWEEN 1 AND 3),
    embedding    vector(768) NOT NULL,
    embed_model  text      NOT NULL,   -- modèle qui a produit le vecteur (P5) : jamais comparé à un autre
    UNIQUE (doc_id, ord)
);
-- Base créée avant P5 : les anciens vecteurs sont marqués 'inconnu' (refusés à la recherche : ré-ingérer).
ALTER TABLE rag_chunks ADD COLUMN IF NOT EXISTS embed_model text NOT NULL DEFAULT 'inconnu';
ALTER TABLE rag_chunks ALTER COLUMN embed_model DROP DEFAULT;

ALTER TABLE rag_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE rag_chunks FORCE ROW LEVEL SECURITY;   -- s'applique aussi au propriétaire des tables

-- Fail-closed : sans paramètres de session (current_setting(..., true) = NULL), aucune ligne.
DROP POLICY IF EXISTS rag_chunks_scope ON rag_chunks;
CREATE POLICY rag_chunks_scope ON rag_chunks FOR SELECT TO sga_rag_reader
    USING (
        compartment = NULLIF(current_setting('sga.rag_compartment', true), '')::smallint
        AND rank <= NULLIF(current_setting('sga.rag_max_rank', true), '')::smallint
    );
-- Ingestion (rôle interne, jamais exposé aux utilisateurs) : écriture complète.
DROP POLICY IF EXISTS rag_chunks_writer ON rag_chunks;
CREATE POLICY rag_chunks_writer ON rag_chunks FOR ALL TO sga_rag_writer
    USING (true) WITH CHECK (true);

REVOKE ALL ON rag_documents, rag_chunks FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO sga_rag_reader, sga_rag_writer;
GRANT SELECT ON rag_chunks TO sga_rag_reader;            -- aucun droit sur rag_documents (corps)
GRANT SELECT, INSERT, UPDATE, DELETE ON rag_documents, rag_chunks TO sga_rag_writer;
GRANT USAGE ON SEQUENCE rag_chunks_chunk_id_seq TO sga_rag_writer;
