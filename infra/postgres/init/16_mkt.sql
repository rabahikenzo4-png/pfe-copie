-- P9.5 : campagnes et exports de ciblage (rapport v2, parties 3 et 5.5). Rejouable sur une base
-- existante : le rôle et les tables ne sont créés que s'ils manquent.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'sga_mkt') THEN
        CREATE ROLE sga_mkt NOLOGIN;
    END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS mkt;
REVOKE ALL ON SCHEMA mkt FROM PUBLIC;

CREATE TABLE IF NOT EXISTS mkt.campagne (
    id_campagne  bigserial    PRIMARY KEY,
    nom          text         NOT NULL,
    finalite     text         NOT NULL DEFAULT 'campagne' CHECK (finalite = 'campagne'),
    cree_par     text         NOT NULL,
    cree_le      timestamptz  NOT NULL DEFAULT now()
);

-- La liste nominative n'est PAS stockée : seuls les critères le sont, relus au téléchargement.
CREATE TABLE IF NOT EXISTS mkt.export_ciblage (
    id_export           bigserial    PRIMARY KEY,
    id_campagne         bigint       NOT NULL REFERENCES mkt.campagne,
    nb_lignes           integer      NOT NULL CHECK (nb_lignes BETWEEN 1 AND 5000),
    requete_semantique  jsonb        NOT NULL,
    demande_par         text         NOT NULL,
    valide_par          text,                          -- SoD S2 : double validation
    valide_le           timestamptz,
    audit_seq           bigint       NOT NULL,
    cree_le             timestamptz  NOT NULL DEFAULT now(),
    CHECK (valide_par IS NULL OR valide_par <> demande_par)
);

-- Rôle séparé : lui seul lit le radical avec les critères de ciblage. Aucun flux, aucune détention.
REVOKE ALL ON mkt.campagne, mkt.export_ciblage FROM PUBLIC;
GRANT USAGE ON SCHEMA mkt, core, ref TO sga_mkt;
GRANT SELECT, INSERT ON mkt.campagne, mkt.export_ciblage TO sga_mkt;
GRANT UPDATE (valide_par, valide_le) ON mkt.export_ciblage TO sga_mkt;
GRANT USAGE ON SEQUENCE mkt.campagne_id_campagne_seq, mkt.export_ciblage_id_export_seq TO sga_mkt;
GRANT SELECT ON core.client, core.client_score, core.client_identite, ref.wilaya TO sga_mkt;
