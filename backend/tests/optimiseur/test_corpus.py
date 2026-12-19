"""P7.1 : le corpus de référence de l'optimiseur est conforme au contrat et cohérent avec le modèle.

Chaque question est une vraie requête sémantique : elle doit passer la validation du Copilot
(`sga.semantique.validation.valider`) dans un contexte où tout est visible, ce qui vérifie
indicateurs, dimensions, filtres, produits et règle de grain sans compilateur.
"""

import json
from collections import Counter
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from sga.pdp.acces.matrice import charger_matrice
from sga.semantique.contexte import Contexte
from sga.semantique.modele import charger_modele
from sga.semantique.validation import valider

RACINE = Path(__file__).resolve().parents[3]
CORPUS = RACINE / "policy" / "corpus_optimiseur.yaml"
SCHEMA = RACINE / "policy" / "schemas" / "corpus.schema.json"
FAMILLES = ("DIR", "MKT", "PRD", "DAT")


@pytest.fixture(scope="module")
def corpus() -> dict:
    return yaml.safe_load(CORPUS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def modele():
    return charger_modele()


@pytest.fixture(scope="module")
def matrice():
    return charger_matrice()


@pytest.fixture(scope="module")
def tout_visible(modele) -> Contexte:
    return Contexte(
        famille="DAT", poste="DATA_ANALYST", produit_poste=None,
        indicateurs={n: modele.produits_indicateur(n) for n in modele.indicateurs},
        dimensions=frozenset(modele.dimensions),
        filtres=frozenset(modele.filtres),
    )  # fmt: skip


def test_conforme_au_schema(corpus):
    Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8"))).validate(corpus)


def test_entre_20_et_30_questions_par_famille_et_aucune_pour_aud(corpus):
    nb = Counter(q["famille"] for q in corpus["questions"])
    assert set(nb) == set(FAMILLES)
    assert all(20 <= n <= 30 for n in nb.values()), nb


def test_identifiants_uniques_et_numerotes_par_famille(corpus):
    ids = [q["id"] for q in corpus["questions"]]
    assert len(ids) == len(set(ids))
    for fam in FAMILLES:
        numeros = sorted(int(i[4:]) for i in ids if i.startswith(fam))
        assert numeros == list(range(1, len(numeros) + 1)), fam


def test_aucune_question_en_double(corpus):
    signatures = [
        (q["famille"], json.dumps(q["requete"], sort_keys=True)) for q in corpus["questions"]
    ]
    assert len(signatures) == len(set(signatures))
    textes = [(q["famille"], q["texte"]) for q in corpus["questions"]]
    assert len(textes) == len(set(textes))


def test_chaque_question_est_une_requete_semantique_valide(corpus, modele, tout_visible):
    for q in corpus["questions"]:
        try:
            valider(q["requete"], tout_visible, modele)
        except Exception as exc:  # noqa: BLE001 - on veut l'identifiant de la question
            pytest.fail(f"{q['id']} : {exc}")


def test_aucune_question_mkt_ou_prd_ne_demande_de_flux(corpus, modele, tout_visible):
    """FLUX est REFUSE par contrainte métier (« sans montants ») pour MKT et PRD : une question
    sur les flux serait irrécupérable pour ces familles et fausserait la couverture."""
    flux = {c.nom for c in modele.catalogue.colonnes if c.groupe == "FLUX"}
    for q in corpus["questions"]:
        if q["famille"] in ("MKT", "PRD"):
            colonnes = valider(q["requete"], tout_visible, modele).colonnes_catalogue(modele)
            assert not flux & set(colonnes), q["id"]


def test_postes_prd_et_portee_du_produit(corpus, modele, matrice, tout_visible):
    """Un score d'appétence PRD porte le produit du poste ; le poste appartient à la famille."""
    for q in corpus["questions"]:
        poste = q.get("poste")
        if poste is not None:
            assert poste in matrice.postes, q["id"]
            assert matrice.postes[poste].famille == q["famille"], q["id"]
        scores = [
            i for i in q["requete"]["indicateurs"] if i["nom"] == "score_appetence_moyen"
        ]
        if q["famille"] == "PRD" and scores:
            assert poste is not None, f"{q['id']} : poste obligatoire (portée ABAC)"
            assert all(matrice.postes[poste].produit == i["produit"] for i in scores), q["id"]
        elif q["famille"] != "PRD":
            assert poste is None or matrice.postes[poste].produit is None, q["id"]


def test_le_corpus_touche_tous_les_groupes_de_donnees_de_la_matrice(corpus, modele, tout_visible):
    """Sans quoi l'optimiseur n'aurait aucun signal de couverture sur ce groupe."""
    vus: dict[str, set[str]] = {f: set() for f in FAMILLES}
    par_nom = {c.nom: c.groupe for c in modele.catalogue.colonnes}
    for q in corpus["questions"]:
        validee = valider(q["requete"], tout_visible, modele)
        vus[q["famille"]] |= {par_nom[c] for c in validee.colonnes_catalogue(modele)}
    for fam in ("DIR", "DAT"):
        assert vus[fam] == {
            "QUASI_ID", "REFERENTIEL", "ACTIVITE", "PRODUITS",
            "SCORE_ATTRITION", "SCORES_APPETENCE", "FLUX",
        }, fam  # fmt: skip
    for fam in ("MKT", "PRD"):
        assert vus[fam] == {
            "QUASI_ID", "REFERENTIEL", "ACTIVITE", "PRODUITS", "SCORE_ATTRITION",
            "SCORES_APPETENCE",
        }, fam  # fmt: skip


POSTE_PAR_DEFAUT = {"DIR": "DIR_RETAIL", "MKT": "RESP_CRM", "DAT": "DATA_ANALYST"}


def test_couverture_de_la_matrice_actuelle(corpus, modele, matrice):
    """Une question est couverte si le Copilot l'accepte pour la famille (contexte du PDP, puis
    validation) : c'est la définition de la couverture qu'utilisera l'optimiseur (P7.2)."""
    from datetime import UTC, datetime

    from sga.pdp.acces.modele import Principal
    from sga.pdp.acces.moteur import Moteur
    from sga.semantique.contexte import calculer_contexte
    from sga.semantique.validation import Rejet

    moteur = Moteur(matrice, modele.catalogue)
    maintenant = datetime(2026, 12, 19, 12, tzinfo=UTC)
    couvertes: dict[str, list[bool]] = {f: [] for f in FAMILLES}
    for q in corpus["questions"]:
        poste = matrice.postes[q.get("poste") or POSTE_PAR_DEFAUT[q["famille"]]]
        principal = Principal(
            "u-test", poste.famille, poste.code, produit=poste.produit
        )
        contexte = calculer_contexte(modele, moteur, principal, maintenant)
        try:
            valider(q["requete"], contexte, modele)
        except Rejet:
            couvertes[q["famille"]].append(False)
        else:
            couvertes[q["famille"]].append(True)
    # Mesuré en P7.1 : DIR, MKT et PRD obtiennent déjà tout (leur matrice est du côté « couverture
    # maximale »), seule DAT échoue sur l'âge exact (QUASI_ID en GENERALISE). Le signal de
    # l'optimiseur vient donc de la baisse de couverture quand on réduit l'exposition.
    assert all(couvertes["DIR"] + couvertes["MKT"] + couvertes["PRD"])
    assert any(couvertes["DAT"]) and not all(couvertes["DAT"])
