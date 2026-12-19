import copy
import json

import pytest
import yaml

from sga.optimiseur import front as front_mod
from sga.optimiseur.cli import main
from sga.optimiseur.front import (
    FrontError,
    acces_json,
    construire_front,
    domine,
    ecrire_front,
    lire_front,
    proposer,
    verifier_document,
)
from sga.optimiseur.objectifs import Objectifs
from sga.pdp.acces.matrice import MATRICE_PATH, MatriceError, charger_matrice


@pytest.fixture(scope="module")
def base(espace, matrice):
    return espace.depuis_matrice(matrice)


@pytest.fixture(scope="module")
def catalogue(modele):
    return modele.catalogue


@pytest.fixture(scope="module")
def document(evaluateur, catalogue, base):
    doc, ecartees = construire_front(evaluateur, catalogue, base, population=20, generations=8)
    assert ecartees == 0
    return doc


def test_acces_json_reprend_la_matrice_actuelle(matrice):
    reelle = yaml.safe_load(MATRICE_PATH.read_text(encoding="utf-8"))
    assert acces_json(matrice) == reelle["acces"]


def test_document_conforme_au_contrat(document, evaluateur):
    verifier_document(document)
    assert document["graine"] == 42
    assert document["budget"] == {"population": 20, "generations": 8, "evaluations": 160}
    assert document["corpus"]["questions"] == len(evaluateur.couv.besoins)
    ids = [s["id"] for s in document["solutions"]]
    assert ids == list(range(1, len(ids) + 1))
    for s in document["solutions"]:
        assert s["preuves_z3"]["ok"] and all(s["preuves_z3"]["invariants"].values())
        assert set(s["couverture_par_famille"]) == {"DIR", "MKT", "PRD", "DAT"}


def test_chaque_solution_est_une_matrice_valide(document, catalogue, tmp_path):
    for s in document["solutions"][:3]:
        data = yaml.safe_load(MATRICE_PATH.read_text(encoding="utf-8"))
        data["acces"] = s["acces"]
        chemin = tmp_path / f"m{s['id']}.yaml"
        chemin.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        charger_matrice(chemin, catalogue)


def test_domine():
    bon = Objectifs(0.9, 100.0, 5, {})
    moins_bon = Objectifs(0.8, 100.0, 5, {})
    autre_compromis = Objectifs(0.95, 300.0, 5, {})
    assert domine(bon, moins_bon) and not domine(moins_bon, bon)
    assert not domine(bon, bon)
    assert not domine(bon, autre_compromis) and not domine(autre_compromis, bon)


def test_matrice_actuelle_dominee_par_le_front(document):
    assert document["reference"]["domine"] is True


def test_solution_sans_preuve_jamais_proposee(evaluateur, catalogue, base, monkeypatch):
    appels = []

    def une_sur_deux(matrice, cat):
        appels.append(1)
        return {"x": len(appels) % 2 == 0}

    monkeypatch.setattr(front_mod, "prouver_invariants", une_sur_deux)
    doc, ecartees = construire_front(evaluateur, catalogue, base, population=20, generations=6)
    assert ecartees > 0
    assert len(doc["solutions"]) + ecartees == len(appels)


def test_aucune_solution_prouvee_leve(evaluateur, catalogue, base, monkeypatch):
    monkeypatch.setattr(front_mod, "prouver_invariants", lambda m, c: {"x": False})
    with pytest.raises(FrontError, match="aucune solution"):
        construire_front(evaluateur, catalogue, base, population=10, generations=3)


def test_document_non_conforme_refuse(document):
    faux = copy.deepcopy(document)
    del faux["solutions"][0]["preuves_z3"]
    with pytest.raises(FrontError, match="preuves_z3"):
        verifier_document(faux)


def test_ecrire_puis_lire(document, tmp_path):
    chemin = ecrire_front(document, tmp_path / "sous" / "front.json")
    assert lire_front(chemin) == json.loads(chemin.read_text(encoding="utf-8"))
    with pytest.raises(FrontError, match="n'existe pas"):
        lire_front(tmp_path / "absent.json")


def test_proposer_ecrit_une_matrice_valide_sans_toucher_a_la_courante(
    document, catalogue, matrice, tmp_path
):
    avant = MATRICE_PATH.read_bytes()
    sortie = tmp_path / "proposee.yaml"
    proposee = proposer(document, 1, catalogue, sortie)
    assert proposee.version == matrice.version + 1
    assert sortie.read_text(encoding="utf-8").startswith("# PROPOSITION")
    assert acces_json(charger_matrice(sortie, catalogue)) == document["solutions"][0]["acces"]
    assert MATRICE_PATH.read_bytes() == avant


def test_proposer_refuse_d_ecraser_la_matrice_courante(document, catalogue):
    avant = MATRICE_PATH.read_bytes()
    with pytest.raises(FrontError, match="ne remplace jamais"):
        proposer(document, 1, catalogue, MATRICE_PATH)
    assert MATRICE_PATH.read_bytes() == avant


def test_proposer_identifiant_inconnu(document, catalogue, tmp_path):
    with pytest.raises(FrontError, match="inconnue"):
        proposer(document, 9999, catalogue, tmp_path / "p.yaml")
    assert not (tmp_path / "p.yaml").exists()


def test_proposer_supprime_une_matrice_invalide(document, catalogue, tmp_path):
    faux = copy.deepcopy(document)
    faux["solutions"][0]["acces"]["AUD"]["QUASI_ID"] = "CLAIR"  # AUD ne voit rien
    sortie = tmp_path / "p.yaml"
    with pytest.raises(MatriceError):
        proposer(faux, 1, catalogue, sortie)
    assert not sortie.exists()


def test_proposer_supprime_si_z3_echoue(document, catalogue, tmp_path, monkeypatch):
    monkeypatch.setattr(front_mod, "prouver_invariants", lambda m, c: {"a": True, "b": False})
    sortie = tmp_path / "p.yaml"
    with pytest.raises(FrontError, match="b"):
        proposer(document, 1, catalogue, sortie)
    assert not sortie.exists()


def test_cli_front_puis_proposer(tmp_path, capsys):
    front = tmp_path / "front.json"
    assert main(["front", "--sortie", str(front), "--population", "20", "--generations", "5"]) == 0
    assert "solutions prouvées par Z3" in capsys.readouterr().out
    proposition = tmp_path / "p.yaml"
    assert main(["proposer", "1", "--front", str(front), "--sortie", str(proposition)]) == 0
    assert "rien n'a été appliqué" in capsys.readouterr().out
    assert proposition.exists()


def test_cli_erreur_propre(tmp_path, capsys):
    assert main(["proposer", "1", "--front", str(tmp_path / "absent.json")]) == 1
    assert "Erreur" in capsys.readouterr().err


def test_module_executable(tmp_path, monkeypatch):
    import runpy

    monkeypatch.setattr(
        "sys.argv", ["sga.optimiseur", "proposer", "1", "--front", str(tmp_path / "x")]
    )
    with pytest.raises(SystemExit) as sortie:
        runpy.run_module("sga.optimiseur", run_name="__main__")
    assert sortie.value.code == 1
