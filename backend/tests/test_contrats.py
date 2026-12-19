"""Contrats figés en P0.3 (docs/contrats/README.md) : schémas, exemples conformes, invariants."""

import json
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError

RACINE = Path(__file__).resolve().parents[2]
SCHEMAS = {
    "catalogue": RACINE / "policy" / "schemas" / "catalogue.schema.json",
    "matrice": RACINE / "policy" / "schemas" / "matrice.schema.json",
    "utilisateurs": RACINE / "policy" / "schemas" / "utilisateurs.schema.json",
    "requete": RACINE / "semantic" / "requete.schema.json",
    "modele": RACINE / "semantic" / "modele.schema.json",
    "corpus": RACINE / "policy" / "schemas" / "corpus.schema.json",
    "front": RACINE / "docs" / "contrats" / "front.schema.json",
}
EXEMPLES = {
    "catalogue": RACINE / "policy" / "exemples" / "catalogue.exemple.yaml",
    "matrice": RACINE / "policy" / "exemples" / "matrice.exemple.yaml",
    "utilisateurs": RACINE / "policy" / "exemples" / "utilisateurs.exemple.yaml",
    "modele": RACINE / "semantic" / "exemples" / "modele.exemple.yaml",
    "modele_reel": RACINE / "semantic" / "modele.yaml",
    "corpus": RACINE / "policy" / "exemples" / "corpus.exemple.yaml",
    "corpus_reel": RACINE / "policy" / "corpus_optimiseur.yaml",
    "front": RACINE / "docs" / "contrats" / "front.exemple.json",
}
REQUETES = RACINE / "semantic" / "exemples" / "requetes.exemple.json"
FAMILLES = ("DIR", "MKT", "PRD", "DAT", "AUD")
GROUPES = (
    "IDENTIFIANT", "QUASI_ID", "REFERENTIEL", "ACTIVITE", "PRODUITS",
    "SCORE_ATTRITION", "SCORES_APPETENCE", "FLUX",
)  # fmt: skip


def validateur(nom: str) -> Draft202012Validator:
    schema = json.loads(SCHEMAS[nom].read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def charger(nom: str) -> dict:
    return yaml.safe_load(EXEMPLES[nom].read_text(encoding="utf-8"))


def mode(regle) -> str:
    return regle if isinstance(regle, str) else regle["mode"]


# --- Schémas et exemples ------------------------------------------------------------------------
@pytest.mark.parametrize("nom", sorted(SCHEMAS))
def test_schema_valide(nom):
    Draft202012Validator.check_schema(json.loads(SCHEMAS[nom].read_text(encoding="utf-8")))


@pytest.mark.parametrize("nom", sorted(EXEMPLES))
def test_exemple_conforme(nom):
    validateur(nom.removesuffix("_reel")).validate(charger(nom))


def test_exemples_de_requetes_conformes():
    exemples = json.loads(REQUETES.read_text(encoding="utf-8"))
    assert {e["requete"]["outil"] for e in exemples} == {"donnees", "document", "hors_perimetre"}
    for exemple in exemples:
        validateur("requete").validate(exemple["requete"])


# --- Matrice : invariants de la refonte v2 -------------------------------------------------------
def test_matrice_cinq_familles_et_huit_groupes():
    m = charger("matrice")
    assert tuple(m["familles"]) == FAMILLES and tuple(m["acces"]) == FAMILLES
    for famille in FAMILLES:
        assert tuple(m["acces"][famille]) == GROUPES
    assert m["k_anonymat"] == 15


def test_matrice_invariants_de_securite():
    m = charger("matrice")
    acces = m["acces"]
    assert all(mode(r) == "REFUSE" for r in acces["AUD"].values())  # AUD ne voit aucune donnée
    assert m["familles"]["AUD"]["habilitation"] == 0
    assert mode(acces["MKT"]["FLUX"]) == mode(acces["PRD"]["FLUX"]) == "REFUSE"  # sans montants
    assert all(mode(acces[f]["IDENTIFIANT"]) != "CLAIR" for f in FAMILLES)
    dat = acces["DAT"].values()  # MLS : pas d'écriture vers le bas
    assert all(
        mode(r) != "EXPORT_FINALISE" and not (isinstance(r, dict) and r.get("export")) for r in dat
    )
    assert acces["PRD"]["SCORES_APPETENCE"]["portee"] == "produit_du_poste"


def test_postes_uniques_et_portee_produit_reservee_a_prd():
    postes = charger("matrice")["postes"]
    codes = [p["code"] for p in postes]
    assert len(codes) == len(set(codes))
    for poste in postes:
        assert ("produit" in poste) == (poste["famille"] == "PRD"), poste["code"]
    assert {p["famille"] for p in postes} == set(FAMILLES)


def test_modes_de_la_matrice_applicables_aux_groupes_du_catalogue():
    applicables = {
        g: set(v["modes_applicables"]) for g, v in charger("catalogue")["groupes"].items()
    }
    for famille, ligne in charger("matrice")["acces"].items():
        for groupe, regle in ligne.items():
            assert mode(regle) in applicables[groupe], (famille, groupe)


@pytest.mark.parametrize(
    "alteration",
    [
        lambda m: m["familles"].update(ADM={"libelle": "x", "habilitation": 0, "finalites": []}),
        lambda m: m["acces"]["DIR"].pop("FLUX"),
        lambda m: m["acces"]["DIR"].update(FLUX="TOUT_VOIR"),
        lambda m: m["postes"].append({"code": "rh", "libelle": "x", "famille": "DIR"}),
        lambda m: m.update(k_anonymat=5),
    ],
    ids=["famille_adm", "groupe_manquant", "mode_inconnu", "code_poste_invalide", "k_trop_petit"],
)
def test_matrice_non_conforme_refusee(alteration):
    m = charger("matrice")
    alteration(m)
    with pytest.raises(ValidationError):
        validateur("matrice").validate(m)


# --- Catalogue et comptes ----------------------------------------------------------------------
def test_catalogue_noms_uniques_et_identifiant_hors_rang():
    c = charger("catalogue")
    noms = [col["nom"] for col in c["colonnes"]]
    assert len(noms) == len(set(noms))
    assert c["groupes"]["IDENTIFIANT"]["rang"] is None
    assert {col["groupe"] for col in c["colonnes"]} == set(GROUPES)


def test_comptes_rattaches_a_des_postes_connus():
    postes = {p["code"] for p in charger("matrice")["postes"]}
    comptes = charger("utilisateurs")["utilisateurs"]
    assert {u["poste"] for u in comptes} <= postes
    for cle in ("sub", "login"):
        valeurs = [u[cle] for u in comptes]
        assert len(valeurs) == len(set(valeurs))


@pytest.mark.parametrize(
    "champ", [{"mot_de_passe": "x"}, {"famille": "DAT"}, {"valid_until": "05/04/2027"}],
    ids=["mot_de_passe_interdit", "famille_deduite_du_poste", "date_mal_formee"],
)  # fmt: skip
def test_compte_non_conforme_refuse(champ):
    u = charger("utilisateurs")
    u["utilisateurs"][0].update(champ)
    with pytest.raises(ValidationError):
        validateur("utilisateurs").validate(u)


# --- Requête sémantique : le LLM ne produit ni SQL ni finalité -----------------------------------
@pytest.mark.parametrize(
    "requete",
    [
        {"outil": "donnees", "sql": "SELECT * FROM core.client_identite"},
        {"outil": "donnees", "finalite": "campagne"},
        {"outil": "executer"},
        {"outil": "donnees", "dimensions": ["wilaya; DROP TABLE x"]},
        {"outil": "donnees", "limite": 100000},
    ],
    ids=["sql", "finalite", "outil_inconnu", "injection_nom", "limite"],
)
def test_requete_non_conforme_refusee(requete):
    with pytest.raises(ValidationError):
        validateur("requete").validate(requete)


# --- Optimiseur (P7.1) ----------------------------------------------------------------------------
def test_front_exemple_reprend_la_matrice_actuelle_et_refuse_une_solution_sans_preuve():
    front = charger("front")
    reelle = yaml.safe_load((RACINE / "policy" / "matrice.yaml").read_text(encoding="utf-8"))
    assert front["solutions"][0]["acces"] == reelle["acces"]
    sans_preuve = {**front, "solutions": [{k: v for k, v in front["solutions"][0].items()
                                           if k != "preuves_z3"}]}  # fmt: skip
    with pytest.raises(ValidationError):
        validateur("front").validate(sans_preuve)


def test_corpus_refuse_une_question_hors_perimetre_ou_une_famille_inconnue():
    corpus = charger("corpus")
    q = corpus["questions"][0]
    for alteration in ({"famille": "AUD"}, {"id": "DIR-1"}, {"requete": {"outil": "document"}}):
        with pytest.raises(ValidationError):
            validateur("corpus").validate({**corpus, "questions": [{**q, **alteration}]})
