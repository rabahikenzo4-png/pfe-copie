-- Refonte v2, phase P3 : comptes et authentification interne (rapport v2, 5.5 ; ADR 0019).
-- `policy/matrice.yaml` (postes) et `policy/utilisateurs.yaml` (qui occupe quel poste) sont les sources
-- de vérité ; ces tables en sont la projection, plus l'état d'exécution : mot de passe haché,
-- verrouillage, sessions, révocations, revues. Seul le rôle sga_auth y accède.
CREATE SCHEMA iam;
REVOKE ALL ON SCHEMA iam FROM PUBLIC;

-- Projection de la section `postes` de policy/matrice.yaml : jamais éditée à la main.
CREATE TABLE iam.poste (
    code     text  PRIMARY KEY,
    libelle  text  NOT NULL,
    famille  text  NOT NULL CHECK (famille IN ('DIR', 'MKT', 'PRD', 'DAT', 'AUD')),
    produit  text  REFERENCES ref.produit,                 -- portée ABAC, PRD seulement
    CHECK ((famille = 'PRD') = (produit IS NOT NULL)),
    UNIQUE (code, famille)
);

CREATE TABLE iam.utilisateurs (
    sub                  text         PRIMARY KEY,         -- identifiant stable, ex. 'u-mkt-01'
    login                text         NOT NULL UNIQUE,
    nom                  text         NOT NULL,
    prenom               text         NOT NULL,
    poste                text         NOT NULL,
    famille              text         NOT NULL,
    produit              text,                             -- recopié du poste, pour les claims
    valid_until          timestamptz,                      -- fin de contrat (UCON) ; NULL = CDI
    mot_de_passe_hache   text,                             -- argon2id ; NULL = connexion impossible
    actif                boolean      NOT NULL DEFAULT true,
    desactive_par        text,                             -- 'systeme' (chargeur) ou sub d'un auditeur
    motif_desactivation  text,
    echecs_connexion     smallint     NOT NULL DEFAULT 0,
    verrouille_jusqua    timestamptz,
    derniere_connexion   timestamptz,
    version_source       text         NOT NULL,            -- empreinte du YAML chargé
    synchro_at           timestamptz  NOT NULL,
    -- un compte = un poste = une famille (SoD structurelle)
    FOREIGN KEY (poste, famille) REFERENCES iam.poste (code, famille),
    CHECK ((famille = 'PRD') = (produit IS NOT NULL)),
    CHECK (actif = (desactive_par IS NULL))
);

-- Session : jeton de rafraîchissement opaque, seul son SHA-256 est conservé.
CREATE TABLE iam.session (
    hache      bytea        PRIMARY KEY,
    sub        text         NOT NULL REFERENCES iam.utilisateurs,
    cree_le    timestamptz  NOT NULL,
    expire_le  timestamptz  NOT NULL
);
CREATE INDEX session_sub ON iam.session (sub);

-- Révocation immédiate : tout jeton émis avant revoked_before est refusé.
CREATE TABLE iam.revocation (
    sub             text         PRIMARY KEY REFERENCES iam.utilisateurs,
    revoked_before  timestamptz  NOT NULL,
    motif           text         NOT NULL,    -- decision_aud, changement_poste, depart, deconnexion…
    revoque_par     text         NOT NULL,    -- sub de l'acteur, ou 'systeme'
    CHECK (revoque_par <> sub)                -- SoD S1 : personne ne se révoque soi-même
);

-- Revue périodique des accès, menée par AUD (remplace les campagnes de certification de midPoint).
CREATE TABLE iam.revue_acces (
    campagne     text         NOT NULL,       -- ex. '2027-T1'
    sub_revu     text         NOT NULL REFERENCES iam.utilisateurs,
    decision     text         NOT NULL CHECK (decision IN ('confirme', 'a_revoquer')),
    commentaire  text,
    revu_par     text         NOT NULL,
    revu_le      timestamptz  NOT NULL,
    PRIMARY KEY (campagne, sub_revu),
    CHECK (revu_par <> sub_revu)              -- SoD S1 : personne ne révise son propre compte
);

-- Droits minimaux : pas de DELETE sur les comptes, ni de modification des sessions ou des revues
-- au-delà de ce qu'exige le service.
GRANT USAGE ON SCHEMA iam TO sga_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON iam.poste TO sga_auth;
GRANT SELECT, INSERT, UPDATE ON iam.utilisateurs TO sga_auth;
GRANT SELECT, INSERT, DELETE ON iam.session TO sga_auth;
GRANT SELECT, INSERT, UPDATE ON iam.revocation TO sga_auth;
GRANT SELECT, INSERT, UPDATE ON iam.revue_acces TO sga_auth;
