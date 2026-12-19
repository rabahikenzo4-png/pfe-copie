-- Refonte v2, phase P8.2 : stockage du RAG sous sécurité par ligne (ADR 0018).
-- Un document est lisible si la famille de l'utilisateur figure dans `familles`, si `rang` est au plus
-- égal à son habilitation (0 pour AUD) et, pour une fiche de produit, si le poste a ce produit.
-- L'application pose ces trois valeurs dans la transaction (set_config(..., true)) A PARTIR DU JETON,
-- jamais à partir du LLM. Valeur absente : la politique ne renvoie aucune ligne (échec fermé).
CREATE SCHEMA IF NOT EXISTS rag;
REVOKE ALL ON SCHEMA rag FROM PUBLIC;

-- Contexte de l'utilisateur, lu dans les réglages de la transaction (chaîne vide = absent).
CREATE OR REPLACE FUNCTION rag.contexte_famille() RETURNS text
LANGUAGE sql STABLE AS $$ SELECT NULLIF(current_setting('sga.famille', true), '') $$;
CREATE OR REPLACE FUNCTION rag.contexte_habilitation() RETURNS integer
LANGUAGE sql STABLE AS $$ SELECT NULLIF(current_setting('sga.habilitation', true), '')::integer $$;
CREATE OR REPLACE FUNCTION rag.contexte_produit() RETURNS text
LANGUAGE sql STABLE AS $$ SELECT NULLIF(current_setting('sga.produit', true), '') $$;

CREATE TABLE IF NOT EXISTS rag.document (
    id         text         PRIMARY KEY CHECK (id ~ '^[a-z0-9][a-z0-9-]*$'),
    titre      text         NOT NULL,
    categorie  text         NOT NULL CHECK (categorie IN (
        'dictionnaire', 'fiche_produit', 'regle_metier', 'procedure_mkt',
        'methodologie_data', 'politique_acces', 'procedure_controle')),
    familles   text[]       NOT NULL CHECK (
        cardinality(familles) >= 1 AND familles <@ ARRAY['DIR', 'MKT', 'PRD', 'DAT', 'AUD']),
    rang       smallint     NOT NULL CHECK (rang BETWEEN 0 AND 4),
    produit    text         CHECK (produit IN (
        'epargne', 'ppi', 'ppo', 'moto', 'location', 'carte', 'pack', 'appli')),
    motif      text,
    canari     text,
    version    integer      NOT NULL CHECK (version >= 1),
    somme      text         NOT NULL CHECK (somme ~ '^[0-9a-f]{64}$'),
    ingere_le  timestamptz  NOT NULL DEFAULT now()
);

-- Un extrait n'a pas ses propres règles de visibilité : il hérite de celles de son document
-- (une seule source de vérité). `embed_model` : modèle qui a produit le vecteur ; on ne compare jamais
-- des vecteurs de modèles différents.
CREATE TABLE IF NOT EXISTS rag.extrait (
    id           bigserial   PRIMARY KEY,
    id_document  text        NOT NULL REFERENCES rag.document (id) ON DELETE CASCADE,
    ordre        integer     NOT NULL CHECK (ordre >= 0),
    texte        text        NOT NULL CHECK (length(texte) > 0),
    tsv          tsvector    GENERATED ALWAYS AS (to_tsvector('french', texte)) STORED,
    embedding    vector(768) NOT NULL,
    embed_model  text        NOT NULL CHECK (length(embed_model) > 0),
    UNIQUE (id_document, ordre)
);
CREATE INDEX IF NOT EXISTS extrait_tsv ON rag.extrait USING gin (tsv);
CREATE INDEX IF NOT EXISTS extrait_embedding ON rag.extrait USING hnsw (embedding vector_cosine_ops);

-- Sécurité par ligne, forcée (même le propriétaire de la table y est soumis ; seuls les
-- super-utilisateurs la contournent).
ALTER TABLE rag.document ENABLE ROW LEVEL SECURITY;
ALTER TABLE rag.document FORCE ROW LEVEL SECURITY;
ALTER TABLE rag.extrait ENABLE ROW LEVEL SECURITY;
ALTER TABLE rag.extrait FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS lecture_document ON rag.document;
CREATE POLICY lecture_document ON rag.document FOR SELECT TO sga_rag_reader USING (
    familles @> ARRAY[rag.contexte_famille()]
    AND rang <= rag.contexte_habilitation()
    AND (produit IS NULL OR produit = rag.contexte_produit())
);
DROP POLICY IF EXISTS lecture_extrait ON rag.extrait;
-- La sous-requête est elle-même filtrée par la politique du document.
CREATE POLICY lecture_extrait ON rag.extrait FOR SELECT TO sga_rag_reader USING (
    EXISTS (SELECT 1 FROM rag.document d WHERE d.id = id_document)
);
-- L'ingestion (hors ligne) voit et écrit tout le corpus.
DROP POLICY IF EXISTS ingestion_document ON rag.document;
CREATE POLICY ingestion_document ON rag.document FOR ALL TO sga_rag_writer
    USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS ingestion_extrait ON rag.extrait;
CREATE POLICY ingestion_extrait ON rag.extrait FOR ALL TO sga_rag_writer
    USING (true) WITH CHECK (true);

-- Droits minimaux : le lecteur ne fait que lire, l'écrivain n'a aucun autre schéma.
REVOKE ALL ON rag.document, rag.extrait FROM PUBLIC;
REVOKE ALL ON SEQUENCE rag.extrait_id_seq FROM PUBLIC;
REVOKE ALL ON FUNCTION rag.contexte_famille(), rag.contexte_habilitation(), rag.contexte_produit()
    FROM PUBLIC;
GRANT USAGE ON SCHEMA rag TO sga_rag_reader, sga_rag_writer;
GRANT EXECUTE ON FUNCTION rag.contexte_famille(), rag.contexte_habilitation(),
    rag.contexte_produit() TO sga_rag_reader, sga_rag_writer;
GRANT SELECT ON rag.document, rag.extrait TO sga_rag_reader;
GRANT SELECT, INSERT, UPDATE, DELETE ON rag.document, rag.extrait TO sga_rag_writer;
GRANT USAGE ON SEQUENCE rag.extrait_id_seq TO sga_rag_writer;
