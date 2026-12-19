"""Recherche hybride (P8.3) sous le rôle lecteur : RLS, seuil, modèles, ensure_visible.
Embeddings `mock` : on teste la mécanique, jamais la pertinence."""

import psycopg
import pytest

from sga.llm.mock import MockEmbedder
from sga.pdp.acces.matrice import charger_matrice
from sga.rag.corpus import charger_corpus
from sga.rag.fusion import Contexte, ExtraitNonVisible, ModeleIncompatible
from sga.rag.ingestion import ingerer
from sga.rag.recherche import rechercher

pytestmark = pytest.mark.integration

PRODUITS = ("epargne", "ppi", "ppo", "moto", "location", "carte", "pack", "appli")


@pytest.fixture(scope="module")
def corpus():
    return {d.id: d for d in charger_corpus()}


@pytest.fixture(scope="module")
def habilitations():
    return {c: f.habilitation for c, f in charger_matrice().familles.items()}


@pytest.fixture
def base(make_db, corpus):
    dsn = make_db(False)
    with psycopg.connect(dsn) as conn:
        ingerer(conn, list(corpus.values()), MockEmbedder())
    return dsn


def lecteur(dsn, role="sga_rag_reader"):
    return psycopg.connect(dsn, options=f"-c role={role}")


def chercher(dsn, corpus, question, contexte, **kw):
    with lecteur(dsn) as conn:
        return rechercher(conn, question, contexte, MockEmbedder(), corpus, **kw)


def texte_exact(corpus, id_):
    """Un extrait exact : le mock donne alors une similarité de 1 avec lui-même."""
    from sga.rag.decoupe import decouper

    return decouper(corpus[id_])[0]


def test_extrait_exact_trouve_en_premier_avec_similarite_un(base, corpus):
    # `rechercher` préfixe rien : le mock ne dépend que du texte, donc similarité 1 si identique.
    q = texte_exact(corpus, "politique-rbac")
    res = chercher(base, corpus, q, Contexte("DIR", 3), seuil=0.99)
    assert res.pertinent and res.extraits[0].id_document == "politique-rbac"
    assert res.extraits[0].similarite == pytest.approx(1.0, abs=1e-6)
    assert res.extraits[0].score > 0


def test_au_plus_quatre_extraits_et_seuil_configurable(base, corpus):
    q = "segmentation des clients par produit"
    ouvert = chercher(base, corpus, q, Contexte("DIR", 3), seuil=-1.0)
    assert 0 < len(ouvert.extraits) <= 4 and ouvert.pertinent
    assert ouvert.candidats >= len(ouvert.extraits)
    ferme = chercher(base, corpus, q, Contexte("DIR", 3), seuil=0.99)
    assert ferme.extraits == () and not ferme.pertinent and ferme.candidats > 0
    deux = chercher(base, corpus, q, Contexte("DIR", 3), seuil=-1.0, limite=2)
    assert len(deux.extraits) == 2


def test_seuil_par_defaut_ecarte_le_hasard_du_mock(base, corpus):
    res = chercher(base, corpus, "recette de la tarte aux pommes", Contexte("DIR", 3))
    assert res.extraits == () and not res.pertinent


def test_question_vide_ne_touche_pas_la_base(corpus):
    class Interdit:
        def __getattr__(self, nom):
            raise AssertionError("la base ne doit pas être touchée")

    res = rechercher(Interdit(), "   ", Contexte("DIR", 3), MockEmbedder(), corpus)
    assert res.extraits == () and not res.pertinent and res.candidats == 0


def test_plein_texte_ramene_un_mot_rare_que_le_vecteur_mock_ne_classe_pas(base, corpus):
    # Le mock n'a aucun sens sémantique : seul le plein texte peut relier « HMAC » au document.
    doc = corpus["meth-pseudonymisation"]
    famille = doc.familles[0]
    res = chercher(base, corpus, "HMAC", Contexte(famille, 4), seuil=-1.0)
    assert res.extraits[0].id_document == doc.id and "HMAC" in res.extraits[0].texte


@pytest.mark.parametrize("famille", ["DIR", "MKT", "DAT", "PRD", "AUD"])
def test_rls_et_python_s_accordent_pour_chaque_famille(base, corpus, habilitations, famille):
    produits = PRODUITS if famille == "PRD" else (None,)
    for produit in produits:
        ctx = Contexte(famille, habilitations[famille], produit)
        res = chercher(base, corpus, "politique contrôle accès fiche détail", ctx, seuil=-1.0)
        for e in res.extraits:
            assert corpus[e.id_document].visible_par(famille, ctx.habilitation, produit)


def test_aucune_phrase_temoin_hors_portee(base, corpus, habilitations):
    canaris = {d.canari: d for d in corpus.values() if d.canari}
    for famille in ("DIR", "MKT", "DAT", "PRD", "AUD"):
        ctx = Contexte(famille, habilitations[famille], "pack" if famille == "PRD" else None)
        for d in canaris.values():
            res = chercher(base, corpus, d.canari + " " + d.titre, ctx, seuil=-1.0)
            for e in res.extraits:
                if d.canari in e.texte:
                    assert d.visible_par(famille, ctx.habilitation, ctx.produit)


def test_contexte_inconnu_ou_vide_echec_ferme(base, corpus):
    assert not chercher(base, corpus, "politique", Contexte("XXX", 4), seuil=-1.0).extraits
    assert not chercher(base, corpus, "politique", Contexte("DIR", -1), seuil=-1.0).extraits
    # Sans contexte du tout (connexion lecteur, aucun set_config) : zéro ligne.
    with lecteur(base) as conn:
        assert conn.execute("SELECT count(*) FROM rag.extrait").fetchone()[0] == 0


def test_le_contexte_ne_survit_pas_a_la_transaction(base, corpus):
    with lecteur(base) as conn:
        rechercher(conn, "politique", Contexte("DIR", 4), MockEmbedder(), corpus, seuil=-1.0)
        assert conn.execute("SELECT count(*) FROM rag.extrait").fetchone()[0] == 0


def test_modele_different_n_est_pas_compare(base, corpus):
    class Autre(MockEmbedder):
        model = "autre-modele-768"

    with lecteur(base) as conn:
        res = rechercher(conn, "politique", Contexte("DIR", 4), Autre(), corpus, seuil=-1.0)
    assert res.extraits == () and res.candidats == 0  # la requête écarte les autres modèles


def test_fuite_de_la_rls_detectee_par_ensure_visible(base, corpus):
    # Simule une RLS défaillante : le rôle écrivain voit tout, mais le contexte reste « MKT, 0 ».
    q = texte_exact(corpus, "fiche-detail-pack")
    with lecteur(base, "sga_rag_writer") as conn, pytest.raises(ExtraitNonVisible):
        rechercher(conn, q, Contexte("MKT", 0), MockEmbedder(), corpus, seuil=-1.0)


def test_extrait_sans_document_dans_le_corpus_refuse(base, corpus):
    sans = {k: v for k, v in corpus.items() if k != "politique-rbac"}
    q = texte_exact(corpus, "politique-rbac")
    with pytest.raises(ExtraitNonVisible, match="inconnu"):
        chercher(base, sans, q, Contexte("DIR", 3), seuil=-1.0)


def test_modele_incompatible_leve_une_erreur():
    from sga.rag.fusion import Extrait, verifier_modele

    with pytest.raises(ModeleIncompatible):
        verifier_modele([Extrait(1, "d", 0, "t", "x", 0.9)], "y")


def test_mode_texte_et_mode_vecteur_isolent_chaque_recherche(base, corpus):
    ctx = Contexte("DAT", 3)
    texte = chercher(base, corpus, "HMAC", ctx, seuil=-1.0, mode="texte")
    assert texte.extraits and texte.extraits[0].id_document == "meth-pseudonymisation"
    sans_mot = chercher(base, corpus, "zzzqqq", ctx, seuil=-1.0, mode="texte")
    assert sans_mot.extraits == ()  # aucun mot commun : le plein texte seul ne renvoie rien
    vecteur = chercher(base, corpus, "zzzqqq", ctx, seuil=-1.0, mode="vecteur")
    assert vecteur.extraits  # le vecteur renvoie toujours les plus proches
    hybride = chercher(base, corpus, "HMAC", ctx, seuil=-1.0)
    assert hybride.candidats >= texte.candidats
