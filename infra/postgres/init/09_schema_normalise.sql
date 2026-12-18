-- Refonte v2, phase P1 : schéma normalisé (rapport v2, partie 5 ; ADR 0014).
-- Il coexiste avec l'ancien schéma (public.dim_clients, v_clients_39_vars) jusqu'à la phase P6, qui
-- bascule le pipeline puis supprime l'ancien. Les rôles existent depuis 03_roles.sql.
-- Ordre d'exécution : 09 (structure), 10 (référentiels, généré), 11 (vue matérialisée, généré).
CREATE SCHEMA ref;
CREATE SCHEMA core;
CREATE SCHEMA copilot;
REVOKE ALL ON SCHEMA ref, core, copilot FROM PUBLIC;

-- ===== Référentiels (remplis par 10_ref_donnees.sql) =====
CREATE TABLE ref.wilaya (
    code_wilaya  smallint  PRIMARY KEY,
    libelle      text      NOT NULL UNIQUE
);
CREATE TABLE ref.agence (
    code_agence  char(3)   PRIMARY KEY,
    libelle      text      NOT NULL,
    code_wilaya  smallint  NOT NULL REFERENCES ref.wilaya
);
CREATE TABLE ref.segment (
    id_segment  smallint  PRIMARY KEY,
    libelle     text      NOT NULL UNIQUE
);
CREATE TABLE ref.categorie_client (
    id_categorie  smallint  PRIMARY KEY,
    libelle       text      NOT NULL UNIQUE   -- anciennement libelle_profil_sga (I10)
);
CREATE TABLE ref.produit (
    code_produit     text  PRIMARY KEY,
    libelle          text  NOT NULL,
    famille_produit  text  NOT NULL
        CHECK (famille_produit IN ('compte', 'epargne', 'credit', 'monetique', 'digital'))
);
CREATE TABLE ref.modele_score (
    code_modele   text  PRIMARY KEY,
    libelle       text  NOT NULL,
    type          text  NOT NULL CHECK (type IN ('attrition', 'appetence')),
    code_produit  text  REFERENCES ref.produit,          -- NULL pour l'attrition
    CHECK ((type = 'attrition') = (code_produit IS NULL))
);

-- ===== Cœur client =====
-- L'identifiant direct est isolé : seuls la fonction HMAC et l'export finalisé y accèderont.
CREATE TABLE core.client_identite (
    id_client  bigint   PRIMARY KEY,
    radical    char(8)  NOT NULL UNIQUE
);

CREATE TABLE core.client (
    id_client             bigint    PRIMARY KEY REFERENCES core.client_identite,
    age                   smallint  NOT NULL CHECK (age BETWEEN 18 AND 110),
    date_entree_relation  date      NOT NULL,
    id_categorie          smallint  NOT NULL REFERENCES ref.categorie_client,
    id_segment            smallint  NOT NULL REFERENCES ref.segment,
    code_agence           char(3)   NOT NULL REFERENCES ref.agence,
    -- Wilaya de rattachement du client : le plus souvent celle de son agence, pas toujours (Q3).
    code_wilaya           smallint  NOT NULL REFERENCES ref.wilaya,
    -- Indicateurs fournis tels quels par la source, sans règle de calcul connue (Q4, Q5).
    top_client_actif      boolean   NOT NULL,
    top_csm               boolean   NOT NULL,   -- client sans mouvement
    top_engagement        boolean   NOT NULL    -- existence d'un engagement bancaire
);

CREATE TABLE core.client_produit (              -- format long : une ligne par produit détenu
    id_client          bigint  NOT NULL REFERENCES core.client,
    code_produit       text    NOT NULL REFERENCES ref.produit,
    date_souscription  date,
    PRIMARY KEY (id_client, code_produit)
);

CREATE TABLE core.client_score (                -- format long et historisé
    id_client    bigint        NOT NULL REFERENCES core.client,
    code_modele  text          NOT NULL REFERENCES ref.modele_score,
    date_calcul  date          NOT NULL,
    valeur       numeric(5,4)  NOT NULL CHECK (valeur BETWEEN 0 AND 1),
    PRIMARY KEY (id_client, code_modele, date_calcul)
);

CREATE TABLE core.mouvement_mensuel (
    id_client       bigint         NOT NULL REFERENCES core.client,
    mois            date           NOT NULL CHECK (EXTRACT(DAY FROM mois) = 1),
    debit_montant   numeric(14,2)  NOT NULL CHECK (debit_montant  >= 0),
    debit_freq      integer        NOT NULL CHECK (debit_freq     >= 0),
    credit_montant  numeric(14,2)  NOT NULL CHECK (credit_montant >= 0),
    credit_freq     integer        NOT NULL CHECK (credit_freq    >= 0),
    PRIMARY KEY (id_client, mois)
);

-- ===== Droits =====
-- Chargeur : écriture seule sur core (aucun SELECT), comme pour l'ancien schéma. Les contrôles de
-- clés étrangères s'exécutent avec les droits du propriétaire des tables référencées.
GRANT USAGE ON SCHEMA core TO sga_loader;
GRANT INSERT, TRUNCATE ON
    core.client_identite, core.client, core.client_produit, core.client_score,
    core.mouvement_mensuel TO sga_loader;
-- sga_app_reader n'a aucun droit sur ref et core : il ne lit que copilot.client_360 (11).
