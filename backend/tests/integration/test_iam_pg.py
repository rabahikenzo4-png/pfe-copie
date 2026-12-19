"""Schéma `iam` sur PostgreSQL : contraintes, droits de sga_auth, chargeur, parcours complet."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from sga.audit.chain import verify_chain
from sga.audit.store import PgAuditStore
from sga.auth.cles import charger_cles, generer_cle_privee
from sga.auth.comptes import GestionComptes
from sga.auth.controle import Controleur
from sga.auth.jetons import Emetteur
from sga.auth.motdepasse import hacher
from sga.auth.service import AuthService
from sga.auth.stockage_pg import StockagePg
from sga.auth.wiring import (
    cookies_securises,
    get_cles,
    get_controleur,
    get_gestion,
    get_service,
    get_stockage,
)
from sga.iam.chargeur import appliquer, lire_utilisateurs, planifier
from sga.iam.jwt import JwtVerifier, OidcSettings
from sga.main import creer_app
from sga.pdp.acces.matrice import charger_matrice

pytestmark = pytest.mark.integration
MOT_DE_PASSE = "correct horse battery staple"


def execute(pg, sql, params=None):
    return pg.execute(sql, params)


def en_tant_que(pg, role, sql):
    pg.rollback()
    try:
        pg.execute(f"SET ROLE {role}")
        cur = pg.execute(sql)
        return cur.fetchall() if cur.description else []
    finally:
        pg.rollback()


def refuse(pg, role, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        en_tant_que(pg, role, sql)


def rejette(pg, erreur, *requetes):
    pg.rollback()
    try:
        with pytest.raises(erreur):
            for sql in requetes:
                pg.execute(sql)
    finally:
        pg.rollback()


POSTES = (
    "INSERT INTO iam.poste VALUES ('RESP_CRM', 'Responsable CRM', 'MKT', NULL), "
    "('CDP_EPARGNE', 'Chef de produit épargne', 'PRD', 'epargne'), ('DPO', 'DPO', 'AUD', NULL)"
)
COMPTE = (
    "INSERT INTO iam.utilisateurs (sub, login, nom, prenom, poste, famille, produit, "
    "version_source, synchro_at) VALUES "
)


# --- Contraintes du schéma ------------------------------------------------------------
def test_un_poste_prd_exige_un_produit_et_les_autres_l_interdisent(pg):
    rejette(
        pg, psycopg.errors.CheckViolation, "INSERT INTO iam.poste VALUES ('X', 'x', 'PRD', NULL)"
    )
    rejette(
        pg, psycopg.errors.CheckViolation,
        "INSERT INTO iam.poste VALUES ('X', 'x', 'MKT', 'epargne')",
    )  # fmt: skip


def test_un_compte_ne_peut_pas_avoir_un_poste_et_une_famille_incoherents(pg):
    rejette(
        pg, psycopg.errors.ForeignKeyViolation,
        POSTES, COMPTE + "('u-1', 'a.b', 'N', 'P', 'RESP_CRM', 'DIR', NULL, 'v', now())",
    )  # fmt: skip


def test_un_compte_prd_exige_un_produit(pg):
    rejette(
        pg, psycopg.errors.CheckViolation,
        POSTES, COMPTE + "('u-1', 'a.b', 'N', 'P', 'CDP_EPARGNE', 'PRD', NULL, 'v', now())",
    )  # fmt: skip


def test_actif_et_desactive_par_sont_lies(pg):
    rejette(
        pg, psycopg.errors.CheckViolation,
        POSTES, COMPTE + "('u-1', 'a.b', 'N', 'P', 'RESP_CRM', 'MKT', NULL, 'v', now())",
        "UPDATE iam.utilisateurs SET actif = false WHERE sub = 'u-1'",  # sans désactivé_par
    )  # fmt: skip


def test_login_unique(pg):
    rejette(
        pg, psycopg.errors.UniqueViolation,
        POSTES, COMPTE + "('u-1', 'a.b', 'N', 'P', 'RESP_CRM', 'MKT', NULL, 'v', now())",
        COMPTE + "('u-2', 'a.b', 'N', 'P', 'RESP_CRM', 'MKT', NULL, 'v', now())",
    )  # fmt: skip


def test_personne_ne_se_revoque_ni_ne_se_revise_soi_meme(pg):
    base = (POSTES, COMPTE + "('u-1', 'a.b', 'N', 'P', 'DPO', 'AUD', NULL, 'v', now())")
    rejette(
        pg, psycopg.errors.CheckViolation, *base,
        "INSERT INTO iam.revocation VALUES ('u-1', now(), 'test', 'u-1')",
    )  # fmt: skip
    rejette(
        pg, psycopg.errors.CheckViolation, *base,
        "INSERT INTO iam.revue_acces VALUES ('2027-T1', 'u-1', 'confirme', NULL, 'u-1', now())",
    )  # fmt: skip


def test_decision_de_revue_bornee(pg):
    rejette(
        pg, psycopg.errors.CheckViolation, POSTES,
        COMPTE + "('u-1', 'a.b', 'N', 'P', 'DPO', 'AUD', NULL, 'v', now())",
        COMPTE + "('u-2', 'c.d', 'N', 'P', 'DPO', 'AUD', NULL, 'v', now())",
        "INSERT INTO iam.revue_acces VALUES ('2027-T1', 'u-1', 'peut-etre', NULL, 'u-2', now())",
    )  # fmt: skip


# --- Droits du rôle sga_auth et des autres ---------------------------------------------------
def test_sga_auth_lit_et_ecrit_les_tables_iam_sans_pouvoir_supprimer_un_compte(pg):
    pg.rollback()
    pg.execute(POSTES)
    pg.execute(COMPTE + "('u-1', 'a.b', 'N', 'P', 'DPO', 'AUD', NULL, 'v', now())")
    pg.commit()
    try:
        assert en_tant_que(pg, "sga_auth", "SELECT sub FROM iam.utilisateurs") == [("u-1",)]
        en_tant_que(pg, "sga_auth", "UPDATE iam.utilisateurs SET nom = 'M' WHERE sub = 'u-1'")
        refuse(pg, "sga_auth", "DELETE FROM iam.utilisateurs")  # jamais de suppression de compte
        refuse(
            pg, "sga_auth", "UPDATE iam.session SET sub = 'u-1'"
        )  # une session ne se modifie pas
        refuse(pg, "sga_auth", "TRUNCATE iam.revocation")
    finally:
        pg.rollback()
        pg.execute("DELETE FROM iam.revocation")
        pg.execute("DELETE FROM iam.utilisateurs")
        pg.execute("DELETE FROM iam.poste")
        pg.commit()


def test_sga_auth_n_a_aucun_droit_hors_du_schema_iam(pg):
    for sql in (
        "SELECT * FROM core.client",
        "SELECT * FROM core.client_identite",
        "SELECT * FROM copilot.client_360",
        "SELECT * FROM ref.wilaya",
        "SELECT * FROM audit_log",
    ):
        refuse(pg, "sga_auth", sql)


def test_les_autres_roles_ne_voient_pas_les_comptes(pg):
    for role in ("sga_app_reader", "sga_loader", "sga_inference", "sga_rag_reader",
                 "sga_data_engineer", "sga_audit_writer", "sga_auditor"):  # fmt: skip
        refuse(pg, role, "SELECT * FROM iam.utilisateurs")
        refuse(pg, role, "SELECT * FROM iam.session")


# --- Chargeur de bout en bout ------------------------------------------------------------
@pytest.fixture
def magasin(make_db):
    return StockagePg(make_db(False))


def test_le_chargeur_projette_le_vrai_fichier_dans_postgresql(magasin):
    matrice = charger_matrice()
    souhaits, version = lire_utilisateurs()
    maintenant = datetime.now(UTC)
    plan = planifier(souhaits, magasin.comptes(), matrice, version, maintenant)
    appliquer(plan, magasin, maintenant)
    assert len(magasin.comptes()) == len(souhaits) == 17 and len(magasin.postes()) == 21
    prd = magasin.compte("u-prd-01")
    assert (prd.famille, prd.produit, prd.poste) == ("PRD", "epargne", "CDP_EPARGNE")
    assert all(c.mot_de_passe_hache is None and c.actif for c in magasin.comptes())
    relance = planifier(souhaits, magasin.comptes(), matrice, version, maintenant)
    assert relance.actions == ()  # idempotent


def test_un_changement_de_poste_revoque_dans_postgresql(magasin):
    matrice = charger_matrice()
    souhaits, version = lire_utilisateurs()
    t0 = datetime.now(UTC)
    appliquer(planifier(souhaits, [], matrice, version, t0), magasin, t0)
    from dataclasses import replace

    modifies = [replace(s, poste="CDP_PPI") if s.sub == "u-prd-01" else s for s in souhaits]
    retire = [s for s in modifies if s.sub != "u-dat-02"]
    plan = planifier(retire, magasin.comptes(), matrice, version, t0)
    appliquer(plan, magasin, t0)
    assert magasin.compte("u-prd-01").produit == "ppi"
    assert magasin.revoque_avant("u-prd-01") == int(t0.timestamp())
    sorti = magasin.compte("u-dat-02")
    assert (sorti.actif, sorti.desactive_par) == (False, "systeme")
    assert magasin.revoque_avant("u-dat-02") == int(t0.timestamp())


# --- Parcours complet par l'API sur PostgreSQL -----------------------------------------------
@pytest.fixture
def parcours(make_db, tmp_path):
    dsn = make_db(False)
    magasin = StockagePg(dsn)
    matrice = charger_matrice()
    souhaits, version = lire_utilisateurs()
    # Dans le passé : `definir_mot_de_passe` révoque à `t0` et un jeton émis dans la même seconde
    # est refusé (`iat <= coupure`, règle volontaire). Sans ce décalage, le test était instable.
    t0 = datetime.now(UTC) - timedelta(seconds=5)
    appliquer(planifier(souhaits, [], matrice, version, t0), magasin, t0)
    for sub in ("u-mkt-01", "u-aud-01", "u-aud-02"):
        magasin.definir_mot_de_passe(sub, hacher(MOT_DE_PASSE), t0)
    chemin = tmp_path / "cle.pem"
    generer_cle_privee(chemin, bits=2048)
    cles = charger_cles(chemin, "cle-integration-1")
    audit = PgAuditStore(dsn)
    service = AuthService(magasin, Emetteur(cles, "sga-api", "sga"), audit.append)
    controleur = Controleur(
        JwtVerifier(OidcSettings("sga-api", "sga"), cles.fournisseur()), magasin, matrice.familles
    )
    app = creer_app(demo=False)
    app.dependency_overrides.update(
        {
            get_service: lambda: service,
            get_controleur: lambda: controleur,
            get_gestion: lambda: GestionComptes(magasin, audit.append),
            get_stockage: lambda: magasin,
            get_cles: lambda: cles,
            cookies_securises: lambda: False,
        }
    )
    return TestClient(app), magasin, audit


def test_connexion_revocation_et_journal_sur_postgresql(parcours):
    client, magasin, audit = parcours
    r = client.post("/auth/connexion", json={"login": "l.bouzid", "mot_de_passe": MOT_DE_PASSE})
    assert r.status_code == 204
    moi = client.get("/moi")
    assert moi.json().get("famille") == "MKT", (moi.status_code, moi.json())
    assert (
        client.post(
            "/auth/connexion", json={"login": "l.bouzid", "mot_de_passe": "faux faux faux"}
        ).status_code
        == 401
    )

    auditeur = TestClient(client.app)
    auditeur.post("/auth/connexion", json={"login": "s.haddad", "mot_de_passe": MOT_DE_PASSE})
    assert len(auditeur.get("/aud/comptes").json()) == 17
    r = auditeur.post("/aud/comptes/u-mkt-01/revocation", json={"motif": "compte compromis"})
    assert r.status_code == 200
    assert client.get("/moi").json()["erreur"] == "jeton_revoque"  # immédiat, base à l'appui
    assert client.post("/auth/rafraichir").status_code == 401  # sessions supprimées
    assert not magasin.compte("u-mkt-01").actif
    own = auditeur.post("/aud/comptes/u-aud-01/revocation", json={"motif": "essai"})
    assert own.status_code == 403 and own.json()["motif"] == ["sod_violation"]

    evenements = [e.event_type for e in audit.entries()]
    assert evenements == [
        "auth_connexion", "auth_echec", "auth_connexion", "auth_revocation",
    ]  # fmt: skip
    assert verify_chain(list(audit.entries())).ok  # la chaîne de hachage reste intacte


def test_le_verrouillage_tient_sur_postgresql(parcours):
    client, magasin, _ = parcours
    for _ in range(5):
        client.post("/auth/connexion", json={"login": "l.bouzid", "mot_de_passe": "faux faux faux"})
    assert magasin.compte("u-mkt-01").verrouille_jusqua is not None
    bon = client.post("/auth/connexion", json={"login": "l.bouzid", "mot_de_passe": MOT_DE_PASSE})
    assert bon.status_code == 401  # verrouillé, même avec le bon mot de passe
