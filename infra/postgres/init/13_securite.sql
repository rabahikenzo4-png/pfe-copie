-- Refonte v2, phase P4 : historique anti-inférence dans PostgreSQL (ADR 0016, défauts D5 et D9).
-- Remplace le stockage Neo4j des groupes libérés. La vérification et l'enregistrement d'un groupe se
-- font dans UNE transaction, sous un verrou consultatif par utilisateur (voir sga.securite).
CREATE SCHEMA IF NOT EXISTS securite;
REVOKE ALL ON SCHEMA securite FROM PUBLIC;

-- Rang dense de chaque client (position de bit dans les ensembles de clients). Les rangs déjà
-- attribués ne changent jamais : les bitsets déjà stockés restent valides. Pas de clé étrangère :
-- le chargeur doit pouvoir faire TRUNCATE de core.client.
CREATE TABLE IF NOT EXISTS securite.client_index (
    id_client  bigint   PRIMARY KEY,
    idx        integer  NOT NULL UNIQUE CHECK (idx >= 0)
);

-- Seul point d'écriture, appelé par le chargeur (qui ne lit pas les données). Retourne le nombre
-- de clients ajoutés.
CREATE OR REPLACE FUNCTION securite.rafraichir_client_index() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = securite, core, pg_temp AS $$
DECLARE
    v_next  integer;
    v_added integer;
BEGIN
    LOCK TABLE securite.client_index IN EXCLUSIVE MODE;
    SELECT COALESCE(MAX(idx) + 1, 0) INTO v_next FROM securite.client_index;
    INSERT INTO securite.client_index (id_client, idx)
    SELECT c.id_client, v_next + (row_number() OVER (ORDER BY c.id_client))::integer - 1
    FROM core.client c
    WHERE NOT EXISTS (SELECT 1 FROM securite.client_index i WHERE i.id_client = c.id_client);
    GET DIAGNOSTICS v_added = ROW_COUNT;
    RETURN v_added;
END $$;

-- Groupes de résultat des requêtes LIBÉRÉES (jamais d'une requête refusée). `bits` : bitset des
-- rangs de clients, octets en petit-boutiste. Pas de clé étrangère vers iam : l'historique d'un
-- compte supprimé ou révoqué reste exploitable jusqu'à la purge.
CREATE TABLE IF NOT EXISTS securite.groupe_publie (
    sub        text         NOT NULL,
    audit_seq  bigint       NOT NULL,
    ord        integer      NOT NULL CHECK (ord >= 0),
    bits       bytea        NOT NULL,
    taille     integer      NOT NULL CHECK (taille > 0),
    publie_le  timestamptz  NOT NULL,
    PRIMARY KEY (sub, audit_seq, ord)
);
-- Lecture de l'historique d'un utilisateur et purge à 90 jours (D9).
CREATE INDEX IF NOT EXISTS groupe_publie_sub_date ON securite.groupe_publie (sub, publie_le);
CREATE INDEX IF NOT EXISTS groupe_publie_date ON securite.groupe_publie (publie_le);

-- Droits minimaux. sga_inference : lit les rangs et la vue (groupes), lit et écrit l'historique,
-- le purge. Elle ne modifie ni les rangs ni les données.
REVOKE ALL ON securite.client_index, securite.groupe_publie FROM PUBLIC;
REVOKE ALL ON FUNCTION securite.rafraichir_client_index() FROM PUBLIC;
GRANT USAGE ON SCHEMA securite TO sga_inference, sga_loader;
GRANT SELECT ON securite.client_index TO sga_inference;
GRANT SELECT, INSERT, DELETE ON securite.groupe_publie TO sga_inference;
GRANT EXECUTE ON FUNCTION securite.rafraichir_client_index() TO sga_loader;
GRANT USAGE ON SCHEMA copilot TO sga_inference;
GRANT SELECT ON copilot.client_360 TO sga_inference;
