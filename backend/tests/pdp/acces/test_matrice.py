"""Matrice d'accès : chargement de la vraie matrice et refus de chaque matrice invalide."""

from pathlib import Path

import pytest
import yaml

from sga.pdp.acces import MatriceError, Mode, charger_matrice, verifier_matrice
from sga.pdp.acces.matrice import (
    CONTRAINTES_METIER,
    MATRICE_PATH,
    PLAFOND_EXPORT_DEFAUT,
    Regle,
)

RACINE = Path(MATRICE_PATH).parent.parent
FAMILLES = ("DIR", "MKT", "PRD", "DAT", "AUD")


# --- La vraie matrice ------------------------------------------------------------
def test_la_vraie_matrice_respecte_tous_les_invariants(matrice, catalogue):
    assert verifier_matrice(matrice, catalogue) == []
    assert matrice.k == 15 and matrice.plafond_export == 5000
    assert matrice.libelle_version == "matrice-v1"
    assert tuple(matrice.familles) == FAMILLES


def test_habilitations_et_finalites_du_rapport(matrice):
    attendues = {"DIR": 4, "MKT": 3, "PRD": 3, "DAT": 4, "AUD": 0}
    assert {f: x.habilitation for f, x in matrice.familles.items()} == attendues
    assert matrice.familles["MKT"].finalites == {"pilotage", "campagne"}
    assert matrice.familles["DAT"].finalites == {"etude"}
    assert matrice.familles["AUD"].finalites == frozenset()


def test_postes_du_rapport(matrice):
    assert len(matrice.postes) == 21
    assert {p.famille for p in matrice.postes.values()} == set(FAMILLES)
    assert matrice.postes["CDP_EPARGNE"].produit == "epargne"
    assert matrice.postes["RESP_DIGITAL"].produit == "appli"
    assert all(p.produit is None for p in matrice.postes.values() if p.famille != "PRD")


def test_regles_cles_de_la_matrice(matrice):
    assert matrice.regle("MKT", "IDENTIFIANT") == Regle(Mode.EXPORT_FINALISE)
    assert matrice.regle("MKT", "SCORE_ATTRITION") == Regle(Mode.AGREGE, export=True)
    assert matrice.regle("PRD", "SCORES_APPETENCE").portee == "produit_du_poste"
    assert matrice.regle("DAT", "QUASI_ID").mode is Mode.GENERALISE
    assert all(r.mode is Mode.REFUSE for r in matrice.acces["AUD"].values())
    for (famille, groupe), mode in CONTRAINTES_METIER.items():
        assert matrice.regle(famille, groupe).mode is mode


def test_exportable():
    assert Regle(Mode.EXPORT_FINALISE).exportable
    assert Regle(Mode.AGREGE, export=True).exportable
    assert not Regle(Mode.AGREGE).exportable and not Regle(Mode.CLAIR).exportable


def test_la_matrice_d_exemple_du_contrat_reste_identique_a_la_vraie(brut):
    exemple = yaml.safe_load(
        (RACINE / "policy" / "exemples" / "matrice.exemple.yaml").read_text(encoding="utf-8")
    )
    for cle in ("familles", "postes", "acces", "k_anonymat"):
        assert exemple[cle] == brut[cle], cle


def test_plafond_d_export_par_defaut(brut, tmp_path):
    data = {k: v for k, v in brut.items() if k != "plafond_export"}
    cible = tmp_path / "matrice.yaml"
    cible.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    assert charger_matrice(cible).plafond_export == PLAFOND_EXPORT_DEFAUT == 5000


# --- Fichiers invalides ------------------------------------------------------------
def ecrire(tmp_path, data) -> Path:
    cible = tmp_path / "matrice.yaml"
    cible.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return cible


def refuse_fichier(tmp_path, data, fragment):
    with pytest.raises(MatriceError) as exc:
        charger_matrice(ecrire(tmp_path, data))
    assert fragment in str(exc.value)


def test_yaml_illisible(tmp_path):
    cible = tmp_path / "casse.yaml"
    cible.write_text("familles: [\n  - {", encoding="utf-8")
    with pytest.raises(MatriceError, match="YAML illisible"):
        charger_matrice(cible)


def test_contrat_non_respecte_famille_adm(tmp_path, brut):
    data = dict(brut)
    adm = {"libelle": "x", "habilitation": 0, "finalites": []}
    data["familles"] = {**brut["familles"], "ADM": adm}
    refuse_fichier(tmp_path, data, "ADM")


def test_contrat_non_respecte_k_inferieur_a_15(tmp_path, brut):
    refuse_fichier(tmp_path, {**brut, "k_anonymat": 5}, "k_anonymat")


def test_postes_en_double_detectes_avant_d_etre_ecrases(tmp_path, brut):
    data = {**brut, "postes": [*brut["postes"], dict(brut["postes"][0])]}
    refuse_fichier(tmp_path, data, f"poste en double : {brut['postes'][0]['code']}")


def test_invariant_dur_viole_dans_un_fichier(tmp_path, brut):
    data = {**brut, "acces": {**brut["acces"], "MKT": {**brut["acces"]["MKT"], "FLUX": "AGREGE"}}}
    refuse_fichier(tmp_path, data, "MKT/FLUX")


def test_message_listant_tous_les_problemes(tmp_path, brut):
    data = {**brut, "acces": {**brut["acces"], "MKT": {**brut["acces"]["MKT"], "FLUX": "AGREGE"}}}
    data["acces"]["PRD"] = {**brut["acces"]["PRD"], "FLUX": "AGREGE"}
    with pytest.raises(MatriceError) as exc:
        charger_matrice(ecrire(tmp_path, data))
    assert len(exc.value.problemes) >= 2


# --- Chaque invariant dur ------------------------------------------------------------
def modifie(famille, groupe, valeur):
    def modif(data):
        data["acces"][famille][groupe] = valeur

    return modif


def poste_prd_sans_produit(data):
    del next(p for p in data["postes"] if p["code"] == "CDP_PPI")["produit"]


def poste_dir_avec_produit(data):
    next(p for p in data["postes"] if p["code"] == "DIR_RETAIL")["produit"] = "epargne"


def poste_produit_inconnu(data):
    next(p for p in data["postes"] if p["code"] == "CDP_PPI")["produit"] = "crypto"


def famille_sans_poste(data):
    data["postes"] = [p for p in data["postes"] if p["famille"] != "DAT"]


def aud_avec_finalite(data):
    data["familles"]["AUD"]["finalites"] = ["pilotage"]


def dir_sans_finalite(data):
    data["familles"]["DIR"]["finalites"] = []


def aud_voit_les_donnees(data):
    data["familles"]["AUD"]["habilitation"] = 4
    data["familles"]["AUD"]["finalites"] = ["pilotage"]


def dat_exporte(data):
    data["familles"]["DAT"]["finalites"] = ["etude", "campagne"]
    data["acces"]["DAT"]["SCORE_ATTRITION"] = {"mode": "CLAIR", "export": True}


def dir_exporte_sans_campagne(data):
    data["acces"]["DIR"]["SCORE_ATTRITION"] = {"mode": "AGREGE", "export": True}


@pytest.mark.parametrize(
    ("modif", "fragment"),
    [
        (poste_prd_sans_produit, "un produit est exigé pour PRD"),
        (poste_dir_avec_produit, "un produit est exigé pour PRD et interdit ailleurs"),
        (poste_produit_inconnu, "produit inconnu (crypto)"),
        (famille_sans_poste, "famille DAT : aucun poste"),
        (aud_avec_finalite, "sans finalité si et seulement si l'habilitation est 0"),
        (dir_sans_finalite, "sans finalité si et seulement si l'habilitation est 0"),
        (modifie("AUD", "QUASI_ID", "AGREGE"), "habilitation 0, donc aucune donnée client"),
        (aud_voit_les_donnees, "famille AUD : habilitation 0 exigée"),
        (modifie("DIR", "IDENTIFIANT", "CLAIR"), "DIR/IDENTIFIANT : mode CLAIR non applicable"),
        (modifie("DIR", "IDENTIFIANT", "CLAIR"), "l'identifiant n'est jamais en clair"),
        (modifie("DIR", "FLUX", "GENERALISE"), "mode GENERALISE non applicable"),
        (modifie("DIR", "FLUX", {"mode": "REFUSE", "export": True}), "groupe refusé"),
        (modifie("DIR", "FLUX", {"mode": "REFUSE", "portee": "produit_du_poste"}), "sans objet"),
        (modifie("DIR", "SCORES_APPETENCE", {"mode": "AGREGE", "portee": "produit_du_poste"}),
         "portée par produit réservée à PRD"),
        (modifie("PRD", "SCORE_ATTRITION", {"mode": "AGREGE", "portee": "produit_du_poste"}),
         "portée par produit réservée à PRD"),
        (dir_exporte_sans_campagne, "export sans la finalité campagne"),
        (dat_exporte, "pas d'export à l'habilitation 4"),
        (modifie("MKT", "FLUX", "CLAIR"), "rang 4 au-dessus de l'habilitation 3 (MLS)"),
        (modifie("PRD", "FLUX", "AGREGE"), "PRD/FLUX : doit rester REFUSE"),
        (modifie("MKT", "FLUX", "AGREGE"), "MKT/FLUX : doit rester REFUSE"),
        (modifie("PRD", "SCORES_APPETENCE", "AGREGE"), "portée par produit exigée"),
    ],
    ids=[
        "prd_sans_produit", "dir_avec_produit", "produit_inconnu", "famille_sans_poste",
        "aud_avec_finalite", "dir_sans_finalite", "aud_voit_des_donnees", "aud_habilitation",
        "identifiant_non_applicable", "identifiant_en_clair", "mode_non_applicable",
        "refuse_avec_export", "refuse_avec_portee", "portee_hors_prd", "portee_sans_produit",
        "export_sans_campagne", "export_habilitation_4", "mls", "flux_prd", "flux_mkt",
        "prd_voit_tous_les_scores",
    ],
)  # fmt: skip
def test_invariant_dur_refuse(variante, catalogue, modif, fragment):
    problemes = verifier_matrice(variante(modif), catalogue)
    assert any(fragment in p for p in problemes), problemes

