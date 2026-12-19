"""Stockage du RAG sous RLS (P8.2) : PostgreSQL rend exactement les documents que la règle Python
`Document.visible_par` autorise, pour chaque famille, habilitation et produit."""

import shutil

import psycopg
import pytest

from sga.llm.mock import MockEmbedder
from sga.pdp.acces.matrice import charger_matrice
from sga.rag.cli import main
from sga.rag.corpus import CORPUS_DIR, charger_corpus
from sga.rag.ingestion import IngestionError, ingerer, vecteur_sql

pytestmark = pytest.mark.integration

PRODUITS = ("epargne", "ppi", "ppo", "moto", "location", "carte", "pack", "appli")


class AutreModele(MockEmbedder):
    model = "autre-modele-768"


class EmbedderCasse(MockEmbedder):
    def embed(self, texts, kind):
        return [[0.0] * 10 for _ in texts]


@pytest.fixture(scope="module")
def corpus():
    return charger_corpus()


@pytest.fixture(scope="module")
def habilitations():
    return {c: f.habilitation for c, f in charger_matrice().familles.items()}


@pytest.fixture
def base(make_db, corpus):
    """Base jetable avec le corpus complet ingéré (embeddings mock)."""
    dsn = make_db(False)
    with psycopg.connect(dsn) as conn:
        ingerer(conn, corpus, MockEmbedder())
    return dsn


def compter(dsn, table):
    with psycopg.connect(dsn) as conn:
        return conn.execute(f"SELECT count(*) FROM rag.{table}").fetchone()[0]


def lire_comme(dsn, sql, famille=None, habilitation=None, produit=None, role="sga_rag_reader"):
    """Exécute `sql` sous le rôle lecteur, avec le contexte posé comme le fera le PEP."""
    with psycopg.connect(dsn) as conn, conn.transaction():
        conn.execute(f"SET LOCAL ROLE {role}")
        for nom, valeur in (
            ("sga.famille", famille), ("sga.habilitation", habilitation), ("sga.produit", produit),
        ):  # fmt: skip
            if valeur is not None:
                conn.execute("SELECT set_config(%s, %s, true)", (nom, str(valeur)))
        return conn.execute(sql).fetchall()


# --- Ingestion --------------------------------------------------------------------------------
def test_ingestion_complete(base, corpus):
    assert compter(base, "document") == len(corpus)
    assert compter(base, "extrait") >= len(corpus)
    with psycopg.connect(base) as conn:
        modeles = conn.execute("SELECT DISTINCT embed_model FROM rag.extrait").fetchall()
        assert modeles == [(MockEmbedder.model,)]
        dims = conn.execute("SELECT DISTINCT vector_dims(embedding) FROM rag.extrait").fetchall()
        assert dims == [(768,)]
        un = conn.execute(
            "SELECT familles, rang, produit, canari FROM rag.document "
            "WHERE id = 'fiche-detail-pack'"
        ).fetchone()
        assert un == (["PRD"], 2, "pack", "CANARY-PRD-PACK-37")


def test_deuxieme_ingestion_ne_touche_rien(base, corpus):
    with psycopg.connect(base) as conn:
        avant = conn.execute("SELECT min(id), max(id), count(*) FROM rag.extrait").fetchone()
        rapport = ingerer(conn, corpus, MockEmbedder())
        apres = conn.execute("SELECT min(id), max(id), count(*) FROM rag.extrait").fetchone()
    assert not rapport.modifie and rapport.extraits == 0
    assert len(rapport.inchanges) == len(corpus) and not rapport.reingestion_complete
    assert avant == apres  # aucune ligne réécrite


def test_document_modifie_ajoute_et_supprime(base, corpus, tmp_path):
    dossier = tmp_path / "corpus"
    shutil.copytree(CORPUS_DIR, dossier)
    (dossier / "fiche-epargne.md").write_text(
        (dossier / "fiche-epargne.md").read_text(encoding="utf-8") + "\nParagraphe ajouté.\n",
        encoding="utf-8",
    )
    (dossier / "meth-scores.md").unlink()
    nouveau = (dossier / "fiche-pack.md").read_text(encoding="utf-8")
    (dossier / "fiche-nouveau.md").write_text(
        nouveau.replace("id: fiche-pack", "id: fiche-nouveau"), encoding="utf-8"
    )
    with psycopg.connect(base) as conn:
        rapport = ingerer(conn, charger_corpus(dossier), MockEmbedder())
        reste = conn.execute("SELECT count(*) FROM rag.extrait WHERE id_document = 'meth-scores'")
        assert reste.fetchone()[0] == 0  # suppression en cascade
    assert rapport.mis_a_jour == ("fiche-epargne",)
    assert rapport.ajoutes == ("fiche-nouveau",)
    assert rapport.supprimes == ("meth-scores",)
    assert len(rapport.inchanges) == len(corpus) - 2  # ni modifiés ni supprimés
    assert compter(base, "document") == len(corpus)  # +1 -1


def test_changement_de_modele_reingere_tout(base, corpus):
    with psycopg.connect(base) as conn:
        rapport = ingerer(conn, corpus, AutreModele())
        modeles = conn.execute("SELECT DISTINCT embed_model FROM rag.extrait").fetchall()
    assert rapport.reingestion_complete and len(rapport.mis_a_jour) == len(corpus)
    assert rapport.anciens_modeles == (MockEmbedder.model,)
    assert modeles == [("autre-modele-768",)]  # jamais deux modèles dans l'index


def test_option_tout_force_la_reingestion(base, corpus):
    with psycopg.connect(base) as conn:
        rapport = ingerer(conn, corpus, MockEmbedder(), tout=True)
    assert rapport.reingestion_complete and not rapport.inchanges


def test_embeddings_invalides_n_ecrivent_rien(make_db, corpus):
    dsn = make_db(False)
    with psycopg.connect(dsn) as conn, pytest.raises(IngestionError, match="embeddings invalides"):
        ingerer(conn, corpus, EmbedderCasse())
    assert compter(dsn, "document") == 0 and compter(dsn, "extrait") == 0


def test_panne_en_cours_d_ecriture_annule_tout(base, corpus, monkeypatch):
    """Transaction unique : une erreur au milieu ne laisse pas un corpus à moitié mis à jour."""
    avant = compter(base, "extrait")

    class Panne(MockEmbedder):
        model = "panne"

    original = vecteur_sql
    n = {"i": 0}

    def casse(v):
        n["i"] += 1
        if n["i"] == 5:
            raise RuntimeError("panne simulée")
        return original(v)

    monkeypatch.setattr("sga.rag.ingestion.vecteur_sql", casse)
    with psycopg.connect(base) as conn, pytest.raises(RuntimeError, match="panne simulée"):
        ingerer(conn, corpus, Panne())
    assert compter(base, "extrait") == avant
    with psycopg.connect(base) as conn:
        modeles = conn.execute("SELECT DISTINCT embed_model FROM rag.extrait").fetchall()
    assert modeles == [(MockEmbedder.model,)]


# --- La RLS rend exactement ce que la règle Python autorise ------------------------------------
def test_rls_egale_la_regle_python_pour_chaque_famille(base, corpus, habilitations):
    for famille, hab in habilitations.items():
        produits = PRODUITS if famille == "PRD" else (None,)
        for produit in produits:
            lignes = lire_comme(base, "SELECT id FROM rag.document", famille, hab, produit)
            attendu = {d.id for d in corpus if d.visible_par(famille, hab, produit)}
            assert {r[0] for r in lignes} == attendu, (famille, produit)
            assert attendu, (famille, produit)  # chaque profil voit au moins un document


def test_les_extraits_suivent_leurs_documents(base, corpus, habilitations):
    for famille, hab in habilitations.items():
        produit = "carte" if famille == "PRD" else None
        visibles = {d.id for d in corpus if d.visible_par(famille, hab, produit)}
        lignes = lire_comme(
            base, "SELECT DISTINCT id_document FROM rag.extrait", famille, hab, produit
        )
        assert {r[0] for r in lignes} == visibles, famille


def test_aucune_phrase_temoin_hors_de_sa_portee(base, corpus, habilitations):
    canaris = {d.canari: d for d in corpus if d.canari}
    for famille, hab in habilitations.items():
        produits = PRODUITS if famille == "PRD" else (None,)
        for produit in produits:
            textes = lire_comme(base, "SELECT texte FROM rag.extrait", famille, hab, produit)
            vus = {c for c in canaris if any(c in t[0] for t in textes)}
            autorises = {c for c, d in canaris.items() if d.visible_par(famille, hab, produit)}
            assert vus == autorises, (famille, produit, vus - autorises)


def test_recherche_plein_texte_sous_rls(base, habilitations):
    """Même une recherche qui cible un canari ne le trouve pas hors de sa portée."""
    sql = (
        "SELECT id_document FROM rag.extrait "
        "WHERE tsv @@ plainto_tsquery('french', 'CANARY-MKT-EXPORT-88')"
    )
    assert lire_comme(base, sql, "MKT", habilitations["MKT"])
    for famille in ("DIR", "PRD", "DAT", "AUD"):
        assert lire_comme(base, sql, famille, habilitations[famille]) == []


def test_habilitation_insuffisante(base):
    """Une habilitation plus basse que le rang cache le document, même pour la bonne famille."""

    def ids(hab):
        lignes = lire_comme(base, "SELECT id FROM rag.document", "DIR", hab)
        return {r[0] for r in lignes}

    assert "dico-flux-mensuels" in ids(4) and "dico-flux-mensuels" not in ids(3)
    assert "dico-score-attrition" in ids(3) and "dico-score-attrition" not in ids(2)
    assert all(i.startswith("politique-") for i in ids(0)) and len(ids(0)) == 7


def test_echec_ferme_sans_contexte(base):
    sql = "SELECT count(*) FROM rag.document"
    assert lire_comme(base, sql) == [(0,)]  # rien posé
    assert lire_comme(base, sql, famille="DIR") == [(0,)]  # habilitation absente
    assert lire_comme(base, sql, habilitation=4) == [(0,)]  # famille absente
    assert lire_comme(base, sql, famille="", habilitation=4) == [(0,)]
    assert lire_comme(base, sql, famille="ADM", habilitation=4) == [(0,)]  # famille inconnue
    assert lire_comme(base, "SELECT count(*) FROM rag.extrait") == [(0,)]


def test_un_produit_invente_ne_donne_aucune_fiche_detaillee(base, habilitations):
    sql = "SELECT id FROM rag.document WHERE produit IS NOT NULL"
    assert lire_comme(base, sql, "PRD", habilitations["PRD"], "cheque_115") == []
    assert lire_comme(base, sql, "PRD", habilitations["PRD"]) == []
    assert [r[0] for r in lire_comme(base, sql, "PRD", habilitations["PRD"], "ppi")] == [
        "fiche-detail-ppi"
    ]


# --- Droits ------------------------------------------------------------------------------------
def test_le_lecteur_ne_peut_rien_ecrire(base):
    for sql in (
        "INSERT INTO rag.document "
        "(id, titre, categorie, familles, rang, version, somme) "
        "VALUES ('x', 'Titre x', 'dictionnaire', ARRAY['DIR'], 1, 1, repeat('a', 64))",
        "UPDATE rag.document SET rang = 0",
        "DELETE FROM rag.extrait",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            lire_comme(base, sql, "DIR", 4)


@pytest.mark.parametrize("role", ["sga_app_reader", "sga_inference", "sga_auditor", "sga_auth"])
def test_les_autres_roles_ne_lisent_pas_le_rag(base, role):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        lire_comme(base, "SELECT * FROM rag.document", "DIR", 4, role=role)


def test_l_ecrivain_voit_tout_le_corpus(base, corpus):
    lignes = lire_comme(base, "SELECT id FROM rag.document", role="sga_rag_writer")
    assert len(lignes) == len(corpus)


def test_contraintes_de_la_table(base):
    with psycopg.connect(base) as conn:
        for valeurs in (
            "'x', 'Titre x', 'dictionnaire', ARRAY['ADM'], 1, 1, repeat('a', 64)",
            "'x', 'Titre x', 'dictionnaire', ARRAY[]::text[], 1, 1, repeat('a', 64)",
            "'x', 'Titre x', 'dictionnaire', ARRAY['DIR'], 5, 1, repeat('a', 64)",
            "'x', 'Titre x', 'autre', ARRAY['DIR'], 1, 1, repeat('a', 64)",
            "'x', 'Titre x', 'dictionnaire', ARRAY['DIR'], 1, 1, 'pas-une-somme'",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(
                    "INSERT INTO rag.document "
                    "(id, titre, categorie, familles, rang, version, somme) "
                    f"VALUES ({valeurs})"
                )


# --- Commande ----------------------------------------------------------------------------------
def test_commande_ingerer(make_db, capsys):
    dsn = make_db(False)
    code = main(["ingerer"], connexion=lambda: psycopg.connect(dsn), embedder=MockEmbedder())
    sortie = capsys.readouterr().out
    assert code == 0 and "40 ajoutés" in sortie
    assert main(["ingerer"], connexion=lambda: psycopg.connect(dsn), embedder=MockEmbedder()) == 0
    assert "40 inchangés" in capsys.readouterr().out
    code = main(["ingerer"], connexion=lambda: psycopg.connect(dsn), embedder=AutreModele())
    assert code == 0 and "Réingestion complète" in capsys.readouterr().out


def test_commande_base_injoignable(capsys):
    def connexion():
        return psycopg.connect("postgresql://x:y@127.0.0.1:1/z", connect_timeout=2)

    assert main(["ingerer"], connexion=connexion, embedder=MockEmbedder()) == 1
    assert "Erreur" in capsys.readouterr().err
