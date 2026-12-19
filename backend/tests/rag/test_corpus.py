import json
import re
from collections import Counter

import pytest
import yaml
from jsonschema import Draft202012Validator

from sga.pdp.acces.matrice import charger_matrice
from sga.rag.corpus import (
    CORPUS_DIR,
    SCHEMA_PATH,
    CorpusError,
    Document,
    charger_corpus,
    lire_document,
    separer,
)

QUATRE = {"DIR", "MKT", "PRD", "DAT"}
PRODUITS = {"epargne", "ppi", "ppo", "moto", "location", "carte", "pack", "appli"}
MOTIFS = {"rbac", "abac", "mls", "ucon", "k_anonymat", "finalite", "inference"}
CATEGORIES = {
    "dictionnaire", "fiche_produit", "regle_metier", "procedure_mkt",
    "methodologie_data", "politique_acces", "procedure_controle",
}  # fmt: skip


@pytest.fixture(scope="module")
def corpus():
    return charger_corpus()


@pytest.fixture(scope="module")
def matrice():
    return charger_matrice()


def par_id(corpus):
    return {d.id: d for d in corpus}


# --- Le vrai corpus --------------------------------------------------------------------------
def test_taille_et_categories(corpus):
    assert 30 <= len(corpus) <= 40
    assert {d.categorie for d in corpus} == CATEGORIES
    assert len({d.id for d in corpus}) == len(corpus)


def test_chaque_document_a_un_corps_utile(corpus):
    for d in corpus:
        assert len(d.corps) > 150, d.id
        assert d.corps.startswith("# "), d.id  # titre Markdown en tête du corps


def test_canaris_obligatoires_hors_documents_ouverts_et_uniques(corpus):
    canaris = []
    for d in corpus:
        ouvert = set(d.familles) >= QUATRE
        assert (d.canari is None) == ouvert, d.id
        if d.canari:
            assert d.corps.count(d.canari) == 1, d.id  # présent dans son propre corps
            canaris.append(d.canari)
    assert len(canaris) == len(set(canaris))


def test_un_canari_n_apparait_que_dans_son_document(corpus):
    for d in corpus:
        for autre in corpus:
            if autre.id != d.id and d.canari:
                assert d.canari not in autre.corps and d.canari not in autre.titre


def test_familles_et_produits_connus_de_la_matrice(corpus, matrice):
    produits_postes = {p.produit for p in matrice.postes.values() if p.produit}
    assert produits_postes == PRODUITS
    for d in corpus:
        assert set(d.familles) <= set(matrice.familles), d.id
        if d.produit:
            assert d.familles == ("PRD",), d.id
            assert d.produit in produits_postes


def test_une_fiche_detaillee_par_produit(corpus):
    detaillees = Counter(d.produit for d in corpus if d.produit)
    assert detaillees == Counter(dict.fromkeys(PRODUITS, 1))
    generales = [d for d in corpus if d.categorie == "fiche_produit" and not d.produit]
    assert len(generales) == len(PRODUITS)
    assert all(set(d.familles) >= QUATRE for d in generales)


def test_politique_un_document_par_motif_de_refus(corpus):
    politique = [d for d in corpus if d.categorie == "politique_acces"]
    assert {d.motif for d in politique} == MOTIFS and len(politique) == len(MOTIFS)
    for d in politique:
        assert set(d.familles) == set(yaml_familles()) and d.rang == 0
    assert all(d.motif is None for d in corpus if d.categorie != "politique_acces")


def yaml_familles():
    return ("DIR", "MKT", "PRD", "DAT", "AUD")


def test_rang_au_moins_egal_a_la_sensibilite_du_sujet(corpus):
    docs = par_id(corpus)
    assert docs["dico-flux-mensuels"].rang == 4  # flux : groupe le plus sensible
    assert set(docs["dico-flux-mensuels"].familles) == {"DIR", "DAT"}  # ni MKT ni PRD (REFUSE)
    assert docs["dico-score-attrition"].rang >= 3
    assert docs["dico-score-appetence"].rang >= 3
    assert docs["proc-mkt-export"].rang >= 3


def test_audit_ne_voit_aucun_document_de_donnees(corpus, matrice):
    hab = {c: f.habilitation for c, f in matrice.familles.items()}
    assert hab["AUD"] == 0
    vus = [d for d in corpus if d.visible_par("AUD", hab["AUD"])]
    assert vus and all(d.rang == 0 for d in vus)
    assert {d.categorie for d in vus} == {"politique_acces", "procedure_controle"}


def test_visibilite_par_famille_et_par_produit(corpus, matrice):
    hab = {c: f.habilitation for c, f in matrice.familles.items()}
    docs = par_id(corpus)
    detail = docs["fiche-detail-carte"]
    assert detail.visible_par("PRD", hab["PRD"], "carte")
    assert not detail.visible_par("PRD", hab["PRD"], "epargne")  # autre produit
    assert not detail.visible_par("PRD", hab["PRD"], None)
    for famille in ("DIR", "MKT", "DAT", "AUD"):
        assert not detail.visible_par(famille, hab[famille], "carte")
    export = docs["proc-mkt-export"]
    assert export.visible_par("MKT", hab["MKT"]) and not export.visible_par("DIR", hab["DIR"])
    flux = docs["dico-flux-mensuels"]
    assert flux.visible_par("DIR", hab["DIR"]) and flux.visible_par("DAT", hab["DAT"])
    assert not flux.visible_par("MKT", hab["MKT"]) and not flux.visible_par("PRD", hab["PRD"])


def test_aucun_texte_perime(corpus):
    interdits = ("39 variables", "keycloak", "midpoint", "product owner", "data scientist")
    for d in corpus:
        texte = (d.titre + d.corps).lower()
        assert not any(m in texte for m in interdits), d.id


def test_somme_de_controle_change_quand_le_document_change(corpus):
    d = corpus[0]
    assert d.somme == corpus[0].somme and len(d.somme) == 64
    modifie = Document(**{**d.__dict__, "corps": d.corps + " ."})
    assert modifie.somme != d.somme
    assert Document(**{**d.__dict__, "rang": d.rang + 1}).somme != d.somme
    assert len({x.somme for x in corpus}) == len(corpus)


# --- Contrat et chargeur -----------------------------------------------------------------------
def validateur():
    return Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


def entete_exemple():
    texte = (SCHEMA_PATH.parent / "exemples" / "document.exemple.md").read_text(encoding="utf-8")
    return separer(texte)[0]


def test_exemple_conforme():
    validateur().validate(entete_exemple())


@pytest.mark.parametrize(
    "alteration",
    [
        {"rang": 5}, {"rang": -1}, {"familles": []}, {"familles": ["ADM"]},
        {"familles": ["DIR", "DIR"]}, {"categorie": "autre"}, {"produit": "cheque_115"},
        {"motif": "autre"}, {"canari": "canari"}, {"id": "Majuscules"}, {"version": 0},
        {"inconnu": 1},
    ],
)  # fmt: skip
def test_contrat_refuse_un_entete_altere(alteration):
    assert not validateur().is_valid({**entete_exemple(), **alteration})


@pytest.mark.parametrize("champ", ["id", "titre", "categorie", "familles", "rang", "version"])
def test_contrat_exige_les_champs_de_base(champ):
    entete = entete_exemple()
    del entete[champ]
    assert not validateur().is_valid(entete)


def ecrire(dossier, nom, texte):
    chemin = dossier / nom
    chemin.write_text(texte, encoding="utf-8")
    return chemin


BON = (
    "---\nid: essai\ntitre: Document d'essai\ncategorie: dictionnaire\nfamilles: [DIR]\n"
    "rang: 1\nversion: 1\n---\n\nCorps du document.\n"
)


def test_lire_document_valide(tmp_path):
    d = lire_document(ecrire(tmp_path, "essai.md", BON))
    assert (d.id, d.rang, d.familles, d.corps) == ("essai", 1, ("DIR",), "Corps du document.")
    assert d.produit is None and d.motif is None and d.canari is None


def test_lire_document_accepte_les_fins_de_ligne_windows(tmp_path):
    chemin = tmp_path / "essai.md"
    chemin.write_bytes(BON.replace("\n", "\r\n").encode("utf-8"))
    assert lire_document(chemin).corps == "Corps du document."


@pytest.mark.parametrize(
    ("texte", "message"),
    [
        ("Pas d'en-tête\n", "en-tête YAML manquant"),
        ("", "en-tête YAML manquant"),
        ("---\nid: essai\n", "non terminé"),
        ("---\nid: [essai\n---\ncorps\n", "illisible"),
        ("---\n- a\n- b\n---\ncorps\n", "doit être un objet"),
    ],
)
def test_separer_refuse_un_entete_invalide(texte, message):
    with pytest.raises(CorpusError, match=message):
        separer(texte)


def test_lire_document_refuse_un_entete_non_conforme(tmp_path):
    chemin = ecrire(tmp_path, "essai.md", BON.replace("rang: 1", "rang: 9"))
    with pytest.raises(CorpusError, match="essai.md.*rang"):
        lire_document(chemin)
    chemin = ecrire(tmp_path, "essai.md", BON.replace("id: essai", "id: autre"))
    with pytest.raises(CorpusError, match="différent du nom de fichier"):
        lire_document(chemin)
    chemin = ecrire(tmp_path, "essai.md", BON.split("---\n\n")[0] + "---\n\n   \n")
    with pytest.raises(CorpusError, match="corps vide"):
        lire_document(chemin)


def test_charger_corpus_cumule_les_erreurs(tmp_path):
    ecrire(tmp_path, "a.md", "rien")
    ecrire(tmp_path, "b.md", "---\n- x\n---\ncorps\n")
    ecrire(tmp_path, "essai.md", BON)
    with pytest.raises(CorpusError) as exc:
        charger_corpus(tmp_path)
    message = str(exc.value)
    assert "a.md" in message and "b.md" in message and "essai.md" not in message


def test_charger_corpus_dossier_vide(tmp_path):
    with pytest.raises(CorpusError, match="aucun document"):
        charger_corpus(tmp_path)


def test_charger_corpus_trie_par_identifiant(tmp_path):
    ecrire(tmp_path, "essai.md", BON)
    ecrire(tmp_path, "autre.md", BON.replace("id: essai", "id: autre"))
    assert [d.id for d in charger_corpus(tmp_path)] == ["autre", "essai"]


def test_les_fichiers_du_corpus_sont_en_lf():
    for chemin in CORPUS_DIR.glob("*.md"):
        assert b"\r" not in chemin.read_bytes(), chemin.name


def test_yaml_de_l_entete_est_du_yaml_sur(corpus):
    for chemin in CORPUS_DIR.glob("*.md"):
        brut = chemin.read_text(encoding="utf-8").split("---")[1]
        assert "!!" not in brut and isinstance(yaml.safe_load(brut), dict)
        assert re.fullmatch(r"[a-z0-9-]+", chemin.stem)
