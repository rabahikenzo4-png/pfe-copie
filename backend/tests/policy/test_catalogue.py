"""Catalogue des données (policy/catalogue.yaml) : contrat, cohérence et cohérence avec le reste."""

from pathlib import Path

import pytest
import yaml

from sga.policy.catalogue import (
    CATALOGUE_PATH,
    SCHEMA_PATH,
    Catalogue,
    CatalogueError,
    charger_catalogue,
)
from sga.synthetic.columns import COLUMN_NAMES
from sga.synthetic.domains import MODELES_SCORE, PRODUIT_CODES, PRODUITS_AVEC_SCORE
from sga.synthetic.normalise import PRODUIT_COLONNE, SCORE_COLONNE

GROUPES = (
    "IDENTIFIANT", "QUASI_ID", "REFERENTIEL", "ACTIVITE", "PRODUITS",
    "SCORE_ATTRITION", "SCORES_APPETENCE", "FLUX",
)  # fmt: skip
RACINE = CATALOGUE_PATH.parent.parent


@pytest.fixture(scope="module")
def cat() -> Catalogue:
    return charger_catalogue()


def variante(tmp_path: Path, modif) -> Path:
    """Copie du catalogue réel, modifiée par `modif(donnees)`."""
    data = yaml.safe_load(CATALOGUE_PATH.read_text(encoding="utf-8"))
    modif(data)
    cible = tmp_path / "catalogue.yaml"
    cible.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return cible


def colonne(data: dict, nom: str) -> dict:
    return next(c for c in data["colonnes"] if c["nom"] == nom)


# --- Contenu du catalogue réel --------------------------------------------------------------------
def test_39_variables_du_dictionnaire_et_8_groupes(cat):
    assert len(cat.colonnes) == 39
    assert tuple(cat.groupes) == GROUPES
    assert all(cat.du_groupe(g) for g in GROUPES)


def test_noms_issus_du_dictionnaire_aux_trois_renommages_pres(cat):
    renommes = {"segment": "libelle_segment", "categorie_client": "libelle_profil_sga"}
    for c in cat.colonnes:
        assert renommes.get(c.nom, c.nom) in COLUMN_NAMES, c.nom
    assert {renommes.get(c.nom, c.nom) for c in cat.colonnes} == set(COLUMN_NAMES)


def test_rangs_de_sensibilite_du_rapport(cat):
    attendus = {
        "IDENTIFIANT": None, "QUASI_ID": 2, "REFERENTIEL": 1, "ACTIVITE": 1, "PRODUITS": 2,
        "SCORE_ATTRITION": 3, "SCORES_APPETENCE": 3, "FLUX": 4,
    }  # fmt: skip
    assert {g.nom: g.rang for g in cat.groupes.values()} == attendus
    # incohérence I2 : les scores ne sont plus « Faible », les crédits plus « Haute »
    assert cat.rang("score_attrition") == 3 and cat.rang("score_appetence_ppi") == 3
    assert cat.rang("top_credit_ppi") == 2 and cat.rang("date_entree_relation") == 2


def test_classification_decidee_avec_les_reponses_q3_a_q5(cat):
    assert cat.colonne("top_engagement").groupe == "PRODUITS"  # Q4 : binaire
    for nom in ("top_client_actif", "top_csm"):  # Q5 : fournis par la source, pas calculés
        assert cat.colonne(nom).source == "core.client"
    assert cat.colonne("wilaya").source == "ref.wilaya"  # Q3 : wilaya du client, à part de l'agence


def test_nom_des_colonnes_de_la_vue(cat):
    noms = cat.noms_de_la_vue()
    assert noms[0] == "id_client" and "radical" not in noms
    assert len(noms) == 41 and len(set(noms)) == 41  # 38 colonnes + 2 généralisations + clé
    assert noms.index("tranche_age") == noms.index("age") + 1
    assert noms.index("annee_entree") == noms.index("date_entree_relation") + 1


def test_flux_trois_mois_quatre_mesures(cat):
    flux = cat.du_groupe("FLUX")
    assert len(flux) == 12
    assert {(c.mois, c.mesure) for c in flux} == {
        (m, mes)
        for m in (1, 2, 3)
        for mes in ("debit_montant", "debit_freq", "credit_montant", "credit_freq")
    }


def test_catalogue_et_generateur_concordent(cat):
    produits = {c.produit: c.nom for c in cat.colonnes if c.source == "core.client_produit"}
    assert produits == PRODUIT_COLONNE and set(produits) == set(PRODUIT_CODES)
    scores = {c.nom for c in cat.colonnes if c.source == "core.client_score"}
    assert scores == set(SCORE_COLONNE.values())
    assert set(PRODUITS_AVEC_SCORE) == {p for _, _, _, p in MODELES_SCORE if p}


def test_modes_de_la_matrice_d_exemple_applicables_aux_groupes_reels(cat):
    matrice = yaml.safe_load(
        (RACINE / "policy" / "exemples" / "matrice.exemple.yaml").read_text(encoding="utf-8")
    )
    for famille, ligne in matrice["acces"].items():
        for groupe, regle in ligne.items():
            mode = regle if isinstance(regle, str) else regle["mode"]
            assert mode in cat.groupes[groupe].modes_applicables, (famille, groupe, mode)


def test_postes_de_prd_references_dans_ref_produit():
    matrice = yaml.safe_load(
        (RACINE / "policy" / "exemples" / "matrice.exemple.yaml").read_text(encoding="utf-8")
    )
    assert {p["produit"] for p in matrice["postes"] if "produit" in p} <= set(PRODUIT_CODES)


# --- Catalogues invalides -------------------------------------------------------------------------
def refuse(tmp_path, modif, fragment):
    with pytest.raises(CatalogueError) as exc:
        charger_catalogue(variante(tmp_path, modif))
    assert fragment in str(exc.value)


def test_colonne_en_double(tmp_path):
    refuse(tmp_path, lambda d: d["colonnes"].append(dict(colonne(d, "age"))), "colonne en double")


def test_groupe_sans_colonne(tmp_path):
    def modif(d):
        d["colonnes"] = [c for c in d["colonnes"] if c["groupe"] != "FLUX"]

    refuse(tmp_path, modif, "groupe sans colonne : FLUX")


def test_mode_inconnu_refuse_par_le_contrat(tmp_path):
    modif = lambda d: d["groupes"]["FLUX"].update(modes_applicables=["TOUT_VOIR"])  # noqa: E731
    refuse(tmp_path, modif, "TOUT_VOIR")


def test_groupe_manquant_refuse_par_le_contrat(tmp_path):
    refuse(tmp_path, lambda d: d["groupes"].pop("FLUX"), "FLUX")


def test_seul_l_identifiant_est_hors_rang(tmp_path):
    refuse(tmp_path, lambda d: d["groupes"]["FLUX"].update(rang=None), "hors rang")


def test_identifiant_dans_la_vue_refuse(tmp_path):
    refuse(
        tmp_path,
        lambda d: colonne(d, "radical").update(table="copilot.client_360", source="core.client"),
        "se lit dans core.client_identite",
    )


def test_colonne_hors_vue_refusee(tmp_path):
    refuse(tmp_path, lambda d: colonne(d, "age").update(table="core.client"), "se lit dans copilot")


def test_source_inconnue(tmp_path):
    refuse(tmp_path, lambda d: colonne(d, "age").update(source="core.secret"), "source absente")


def test_produit_inconnu(tmp_path):
    refuse(tmp_path, lambda d: colonne(d, "top_epargne").update(produit="crypto"), "produit connu")


def test_score_d_un_produit_sans_modele(tmp_path):
    refuse(
        tmp_path,
        lambda d: colonne(d, "score_appetence_epargne").update(produit="moto"),
        "d'appétence d'un produit qui en a un",
    )


def test_flux_sans_mois_ni_mesure(tmp_path):
    def modif(d):
        c = colonne(d, "debit_janv")
        c.pop("mois")
        c.pop("mesure")

    refuse(tmp_path, modif, "un mois et une mesure")


def test_double_emploi_d_un_flux(tmp_path):
    refuse(tmp_path, lambda d: colonne(d, "debit_fev").update(mois=1), "double emploi")


def test_mois_hors_flux(tmp_path):
    refuse(
        tmp_path,
        lambda d: colonne(d, "age").update(mois=1, mesure="debit_freq"),
        "réservés aux flux",
    )


def test_produit_sur_une_source_sans_produit(tmp_path):
    refuse(tmp_path, lambda d: colonne(d, "age").update(produit="epargne"), "produit sans objet")


def test_generalisation_mal_placee_ou_inconnue(tmp_path):
    refuse(
        tmp_path,
        lambda d: colonne(d, "code_agence").update(generalisation="wilaya"),
        "non prise en charge",
    )
    refuse(
        tmp_path,
        lambda d: colonne(d, "segment").update(generalisation="annee"),
        "s'applique à un quasi-identifiant",
    )


def test_nom_reserve_a_une_colonne_derivee(tmp_path):
    refuse(tmp_path, lambda d: colonne(d, "segment").update(nom="tranche_age"), "nom réservé")
    refuse(tmp_path, lambda d: colonne(d, "segment").update(nom="id_client"), "clé technique")


def test_yaml_illisible(tmp_path):
    cible = tmp_path / "casse.yaml"
    cible.write_text("colonnes: [\n  - {", encoding="utf-8")
    with pytest.raises(CatalogueError, match="YAML illisible"):
        charger_catalogue(cible)


def test_le_contrat_valide_le_catalogue_reel():
    assert SCHEMA_PATH.is_file() and SCHEMA_PATH.name == "catalogue.schema.json"
    assert charger_catalogue(CATALOGUE_PATH, SCHEMA_PATH).version == 1
