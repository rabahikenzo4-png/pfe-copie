"""Modèle sémantique (P6.1) : chargement, résolution vers le catalogue, chemins, cohérence."""

import copy
from pathlib import Path

import pytest
import yaml

from sga.semantique import modele as mod
from sga.semantique.modele import ModeleError, charger_modele

MODELE = yaml.safe_load(mod.MODELE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def m():
    return charger_modele()


def charger_altere(tmp_path: Path, alterer) -> None:
    data = copy.deepcopy(MODELE)
    alterer(data)
    fichier = tmp_path / "modele.yaml"
    fichier.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return charger_modele(fichier)


# --- contenu ---------------------------------------------------------------------------------
def test_chaque_champ_pointe_vers_des_colonnes_du_catalogue(m):
    noms = {c.nom for c in m.catalogue.colonnes}
    for champ in m.champs.values():
        for produit in m.produits(champ.nom) or (None,):
            colonnes = m.colonnes_catalogue(champ.nom, produit)
            assert colonnes and set(colonnes) <= noms, champ.nom


def test_le_radical_n_est_jamais_atteignable(m):
    assert all(t.relation != "core.client_identite" for t in m.tables.values())
    assert all("radical" not in m.colonnes_catalogue(c) for c in m.champs if not m.champs[c].par)


def test_produits_admis(m):
    assert len(m.produits("detention")) == 11
    assert m.produits("score_appetence") == ("epargne", "carte", "appli", "ppi", "ppo")
    assert m.produits_indicateur("score_appetence_moyen") == m.produits("score_appetence")
    assert m.produits("age") == () and m.produits_indicateur("nb_clients") == ()


def test_resolution_par_produit_par_mesure_par_groupe(m):
    assert m.colonnes_catalogue("detention", "epargne") == ("top_epargne",)
    assert m.colonnes_catalogue("score_appetence", "ppi") == ("score_appetence_ppi",)
    assert m.colonnes_catalogue("debit_montant") == ("debit_janv", "debit_fev", "debit_mars")
    assert len(m.colonnes_catalogue("mois")) == 12  # tout le groupe FLUX
    assert m.colonnes_catalogue("detention", "inconnu") == ()


def test_chemins_depuis_la_racine(m):
    assert [j.vers for j in m.chemin("wilaya")] == ["wilaya"]
    assert m.chemin("client") == ()
    with pytest.raises(ValueError, match="aucun chemin"):
        m.chemin("table_fantome")


def test_aucun_min_ni_max_dans_les_formules(m):
    assert not any(mod._EXTREMUM.search(i.formule) for i in m.indicateurs.values())


def test_equivalence_de_l_age_exact_vers_la_tranche(m):
    (e,) = m.equivalences
    assert (e.de, e.vers) == ("age", "tranche_age")


def test_champ_parametre_sans_restriction_admet_les_produits_du_catalogue(tmp_path):
    m = charger_altere(tmp_path, lambda d: d["champs"]["detention"].pop("restriction"))
    assert len(m.produits("detention")) == 11


# --- refus ----------------------------------------------------------------------------------
def _champ(nom, **valeurs):
    def alterer(d):
        d["champs"][nom].update(valeurs)

    return alterer


ALTERATIONS = {
    "contrat": (lambda d: d.update(version=2), "version"),
    "racine": (lambda d: d.update(racine="fantome"), "racine"),
    "radical": (
        lambda d: d["tables"].update(
            identite={"relation": "core.client_identite", "grain": "client"}
        ),
        "identifiant direct",
    ),
    "jointure_inconnue": (
        lambda d: d["jointures"].append(
            {
                "de": "client",
                "vers": "fantome",
                "cle_de": "a",
                "cle_vers": "b",
                "cardinalite": "N-1",
            }
        ),
        "table inconnue",
    ),
    "table_isolee": (
        lambda d: d["tables"].update(isolee={"relation": "ref.isolee", "grain": "x"}),
        "aucun chemin",
    ),
    "champ_table": (_champ("age", table="fantome"), "table 'fantome' inconnue"),
    "gabarit": (_champ("age", expression="{x}.age"), "{t}"),
    "injection": (_champ("age", expression="{t}.age; DROP TABLE x"), "{t}"),
    "restriction_n1": (
        _champ("age", restriction={"colonne": "code_produit", "valeur": "epargne"}),
        "pas en 1-N",
    ),
    "generalisation": (_champ("segment", forme="generalisee"), "QUASI_ID"),
    "par_sans_produit": (_champ("age", par="produit"), "sans {produit}"),
    "par_aucun_produit": (
        _champ("detention", catalogue={"groupe": "FLUX", "produit": "{produit}"}),
        "aucun produit admis",
    ),
    "restriction_domaine": (
        _champ("score_attrition", restriction={"colonne": "code_modele", "valeur": "inconnu"}),
        "hors du domaine",
    ),
    "catalogue": (_champ("age", catalogue="colonne_fantome"), "aucune colonne"),
    "indicateur_champ": (
        lambda d: d["indicateurs"]["part_actifs"].update(champs=["fantome"]),
        "champs inconnus",
    ),
    "formule_champs": (
        lambda d: d["indicateurs"]["part_actifs"].update(formule="AVG(1)"),
        "citer exactement",
    ),
    "extremum": (
        lambda d: d["indicateurs"]["debit_moyen"].update(formule="MAX({debit_montant})"),
        "MIN et MAX",
    ),
    "formule_commentaire": (
        lambda d: d["indicateurs"]["debit_moyen"].update(formule="AVG({debit_montant}) -- x"),
        "commentaires",
    ),
    "par_indicateur": (lambda d: d["indicateurs"]["taux_detention"].pop("par"), "`par`"),
    "dimension_champ": (lambda d: d["dimensions"]["wilaya"].update(champ="fantome"), "inconnu"),
    "dimension_parametree": (
        lambda d: d["dimensions"]["wilaya"].update(champ="detention"),
        "paramétré ne peut pas",
    ),
    "filtre_champ": (lambda d: d["filtres"]["age"].update(champ="fantome"), "inconnu"),
    "filtre_sans_produit": (lambda d: d["filtres"]["detient_pack"].pop("produit"), "requis"),
    "filtre_produit": (
        lambda d: d["filtres"]["score_appetence_ppi"].update(produit="moto"),
        "non admis",
    ),
    "equivalence_inconnue": (
        lambda d: d["equivalences"].append({"de": "age", "vers": "fantome", "raison": "x"}),
        "dimension inconnue",
    ),
    "equivalence_sens": (
        lambda d: d["equivalences"].append({"de": "tranche_age", "vers": "age", "raison": "x"}),
        "forme exacte",
    ),
    "synonyme": (
        lambda d: d["synonymes"].append({"texte": "xx", "produit": "fantome"}),
        "inconnu",
    ),
}


@pytest.mark.parametrize("cas", sorted(ALTERATIONS))
def test_modele_incoherent_refuse(tmp_path, cas):
    alterer, attendu = ALTERATIONS[cas]
    with pytest.raises(ModeleError, match=None) as e:
        charger_altere(tmp_path, alterer)
    assert any(attendu in p for p in e.value.problemes), e.value.problemes
