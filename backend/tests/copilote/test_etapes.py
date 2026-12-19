"""Chaque étape du pipeline testée seule."""

import json
from dataclasses import replace
from decimal import Decimal

import pytest

from sga.llm.client import LlmError
from sga.pdp.acces import Decision, Mode, Verdict
from sga.pdp.acces.modele import DecisionColonne
from sga.pep.copilote import compilation, decision, entree, execution, sortie
from sga.pep.copilote.copilote import Copilote
from sga.pep.copilote.erreurs import ComposantIndisponible, Refus
from sga.pep.copilote.semantique import interpreter
from sga.semantique.compilateur import compiler
from sga.semantique.validation import Indicateur, RequeteValidee
from tests.copilote.conftest import DIR, NOW, QUESTION, LecteurFactice

K = 15


# --- entrée -------------------------------------------------------------------------------
def test_entree_borne_la_question():
    assert entree.normaliser("  bonjour  ") == "bonjour"
    for mauvaise in ("", "   ", "x" * (entree.MAX_QUESTION + 1)):
        with pytest.raises(Refus) as e:
            entree.normaliser(mauvaise)
        assert (e.value.motif, e.value.code, e.value.statut) == (
            "hors_perimetre", "question_invalide", "refus",
        )  # fmt: skip
    assert len(entree.normaliser("x" * entree.MAX_QUESTION)) == entree.MAX_QUESTION


# --- sémantique ---------------------------------------------------------------------------
class LlmScripte:
    mode = "mock"

    def __init__(self, reponse):
        self.reponse = reponse

    def chat(self, *_):
        if isinstance(self.reponse, Exception):
            raise self.reponse
        return json.dumps(self.reponse)


def interpreter_avec(monde, reponse):
    return interpreter(
        QUESTION, DIR, modele=monde.modele, moteur=monde.moteur, graphe=monde.graphe,
        llm=LlmScripte(reponse), maintenant=NOW,
    )  # fmt: skip


def test_interpretation_valide(monde):
    brute = {"outil": "donnees", "indicateurs": [{"nom": "nb_clients"}], "dimensions": ["segment"]}
    i = interpreter_avec(monde, brute)
    assert i.brute == brute and i.requete.dimensions == ("segment",) and not i.contexte.vide


@pytest.mark.parametrize(
    "reponse, code",
    [
        ({"outil": "donnees", "indicateurs": [{"nom": "inconnu"}], "dimensions": ["segment"]},
         "indicateur_inconnu"),
        ({"outil": "document", "question_documentaire": "  "}, "document_indisponible"),
        ({"pas": "une requête"}, "requete_invalide"),
    ],
)  # fmt: skip
def test_un_rejet_de_validation_devient_un_refus_hors_perimetre(monde, reponse, code):
    with pytest.raises(Refus) as e:
        interpreter_avec(monde, reponse)
    assert e.value.motif == "hors_perimetre" and e.value.code == code


def test_llm_en_erreur_devient_composant_indisponible(monde):
    with pytest.raises(ComposantIndisponible) as e:
        interpreter_avec(monde, LlmError("down"))
    assert e.value.composant == "llm"


# --- décision -----------------------------------------------------------------------------
def refusee(*, colonne=(), globales=()):
    return Decision(
        Verdict.REFUSE, (DecisionColonne("c", Mode.REFUSE, tuple(colonne)),), tuple(globales), "v"
    )


@pytest.mark.parametrize(
    "d, motif, code",
    [
        (refusee(colonne=["rbac"]), "rbac", "pdp:rbac"),
        (refusee(colonne=["portee"]), "abac", "pdp:portee"),
        (refusee(colonne=["mls", "portee"]), "abac", "pdp:portee"),  # priorité : portée avant MLS
        (refusee(globales=["ucon"]), "ucon", "pdp:ucon"),
        (refusee(globales=["k_anonymat"]), "k_anonymat", "pdp:k_anonymat"),
        (refusee(globales=["finalite"]), "finalite", "pdp:finalite"),
        (refusee(globales=["inference"]), "inference", "pdp:inference"),
        (refusee(globales=["colonne_inconnue"]), "hors_perimetre", "pdp:colonne_inconnue"),
        (refusee(globales=["famille_inconnue"]), "rbac", "pdp:famille_inconnue"),
        (refusee(globales=["regle_future"]), "rbac", "pdp:regle_future"),  # inconnu : fail-closed
        (Decision(Verdict.REFUSE, (), (), "v"), "rbac", "pdp:refuse"),
    ],
)  # fmt: skip
def test_motif_de_refus_du_pdp(d, motif, code):
    refus = decision.refus_de(d)
    assert (refus.motif, refus.code, refus.statut) == (motif, code, "refus")
    assert refus.explication


def test_violations_sans_doublon_colonnes_puis_demande():
    d = Decision(
        Verdict.REFUSE,
        (DecisionColonne("a", Mode.REFUSE, ("mls",)), DecisionColonne("b", Mode.REFUSE, ("mls",))),
        ("ucon", "mls"), "v",
    )  # fmt: skip
    assert decision.violations(d) == ("mls", "ucon")


def test_decider_accorde_une_demande_agregee_sur_les_colonnes_de_la_requete(monde):
    requete = interpreter_avec(
        monde,
        {"outil": "donnees", "indicateurs": [{"nom": "nb_clients"}], "dimensions": ["segment"]},
    ).requete
    d = decision.decider(requete, monde.modele, monde.moteur, DIR, NOW)
    assert d.accordee and [c.colonne for c in d.colonnes] == list(
        requete.colonnes_catalogue(monde.modele)
    )


# --- compilation et contrôle --------------------------------------------------------------
def requete_segment(monde):
    return RequeteValidee((Indicateur("nb_clients"),), ("segment",), (), None, 50, "tableau")


def accordee(monde, requete):
    return decision.decider(requete, monde.modele, monde.moteur, DIR, NOW)


def test_compilation_puis_controle_acceptent_la_requete_saine(monde):
    requete = requete_segment(monde)
    c = compilation.compiler_requete(requete, monde.modele, K, accordee(monde, requete))
    compilation.controler_sql(c, monde.modele, K)
    assert c.colonnes == ("segment", "nb_clients", "n")


def test_erreur_de_compilation_devient_une_erreur_generique(monde):
    requete = requete_segment(monde)
    with pytest.raises(Refus) as e:
        compilation.compiler_requete(requete, monde.modele, 0, accordee(monde, requete))
    assert (e.value.erreur, e.value.code) == (True, "compilation:k_invalide")
    assert "k" not in e.value.explication.split()


def test_chemin_introuvable_devient_une_erreur_generique(monde):
    requete = requete_segment(monde)

    def sans_chemin(_):
        raise ValueError("aucun chemin")

    with pytest.raises(Refus) as e:
        compilation.compiler_requete(
            requete, monde.modele, K, accordee(monde, requete), sans_chemin
        )  # fmt: skip
    assert e.value.code == "compilation:chemin_introuvable"


def test_le_controle_refuse_un_sql_altere(monde):
    requete = requete_segment(monde)
    c = compiler(requete, monde.modele, K)
    pirate = replace(c, sql=c.sql.replace("COUNT(DISTINCT", "MAX(DISTINCT", 1))
    with pytest.raises(Refus) as e:
        compilation.controler_sql(pirate, monde.modele, K)
    assert e.value.erreur and e.value.code.startswith("controle:")


# --- exécution ----------------------------------------------------------------------------
def une_compilation(monde):
    return compiler(requete_segment(monde), monde.modele, K)


def test_execution_retire_la_colonne_n_et_compte_les_groupes_masques(monde):
    c = une_compilation(monde)
    lecteur = LecteurFactice(lignes=[("A", 20, 20), ("B", 40, 40)], masques=2)
    r = execution.executer(lecteur, c, K)
    assert (r.colonnes, r.lignes, r.effectifs, r.masques) == (
        ("segment", "nb_clients"), (("A", 20), ("B", 40)), (20, 40), 2,
    )  # fmt: skip
    (sql, params), (masques_sql, params2) = lecteur.appels[0]
    assert (sql, masques_sql, params, params2) == (
        c.sql, c.masques_sql, c.params, c.params,
    )  # fmt: skip


def test_execution_accepte_un_resultat_vide(monde):
    r = execution.executer(LecteurFactice(lignes=[], masques=5), une_compilation(monde), K)
    assert (r.lignes, r.effectifs, r.masques) == ((), (), 5)


def test_execution_bloque_un_groupe_sous_le_seuil(monde):
    lecteur = LecteurFactice(lignes=[("A", 20, 20), ("B", 14, 14)])
    with pytest.raises(execution.SortieBloquee):
        execution.executer(lecteur, une_compilation(monde), K)
    exactement_k = LecteurFactice(lignes=[("A", 15, 15)])
    assert execution.executer(exactement_k, une_compilation(monde), K).effectifs == (15,)


def test_execution_refuse_des_colonnes_inattendues(monde):
    with pytest.raises(execution.ErreurExecution):
        execution.executer(LecteurFactice(colonnes=("x", "n")), une_compilation(monde), K)


def test_execution_refuse_une_reponse_de_masques_mal_formee(monde):
    class Bancal(LecteurFactice):
        def lire(self, requetes):
            principal, _ = super().lire(requetes)
            return [principal, (("count",), [])]

    with pytest.raises(execution.ErreurExecution):
        execution.executer(Bancal(), une_compilation(monde), K)


# --- sortie -------------------------------------------------------------------------------
def un_resultat(lignes=(("A", 20), ("B", 40)), masques=0, effectifs=(20, 40)):
    return execution.Resultat(("segment", "nb_clients"), tuple(lignes), tuple(effectifs), masques)


def test_graphique_selon_le_type_demande(monde):
    base = requete_segment(monde)
    for demande, type_ in (("barres", "bar"), ("lignes", "line"), ("secteurs", "pie")):
        g = sortie.graphique(replace(base, graphique=demande), un_resultat(), K)
        assert g["type"] == type_ and g["option_echarts"]
    for rien in ("tableau", "carte", "aucun"):
        assert sortie.graphique(replace(base, graphique=rien), un_resultat(), K) is None


def test_pas_de_graphique_pour_un_resultat_vide_ou_bloque(monde):
    base = replace(requete_segment(monde), graphique="barres")
    assert sortie.graphique(base, un_resultat(lignes=(), effectifs=()), K) is None
    assert sortie.graphique(base, un_resultat(effectifs=(20, 3)), K) is None  # effectif < k


def test_syntheses(monde):
    requete, m = requete_segment(monde), monde.modele
    assert "2 groupe(s)" in sortie.synthese(requete, un_resultat(), m, K)
    assert "5 groupe(s) masqué(s) (moins de 15 clients)" in sortie.synthese(
        requete, un_resultat(masques=5), m, K
    )  # fmt: skip
    vide = un_resultat(lignes=(), effectifs=())
    assert "Aucun client" in sortie.synthese(requete, vide, m, K)
    assert "seuil de 15" in sortie.synthese(requete, replace(vide, masques=4), m, K)
    sans_axe = replace(requete, dimensions=())
    assert sortie.synthese(sans_axe, un_resultat(), m, K).endswith(".")
    assert "par" not in sortie.synthese(sans_axe, un_resultat(), m, K)


def test_reponse_ok_rend_les_decimaux_en_nombres(monde):
    r = sortie.reponse_ok(
        {"outil": "donnees"}, requete_segment(monde), un_resultat(lignes=(("A", Decimal("0.42")),
        ("B", 40))), monde.modele, K, mode_llm="remote", audit_seq=9,
    )  # fmt: skip
    assert r["lignes"][0] == ["A", 0.42] and isinstance(r["lignes"][0][1], float)
    assert (r["mode_llm"], r["audit_seq"], r["statut"]) == ("remote", 9, "ok")
    json.dumps(r)


def test_reponse_ok_signale_les_equivalences(monde):
    from sga.semantique.modele import Equivalence

    equiv = Equivalence("age", "tranche_age", "âge exact interdit")
    requete = replace(requete_segment(monde), equivalences=(equiv,))
    r = sortie.reponse_ok(
        {}, requete, un_resultat(), monde.modele, K, mode_llm="mock", audit_seq=1
    )
    attendu = {"de": "age", "vers": "tranche_age", "raison": "âge exact interdit"}
    assert r["equivalences"] == [attendu]


def test_reponses_de_refus_et_d_erreur():
    refus = Refus("mls", "pdp:mls", "Habilitation insuffisante.")
    assert sortie.reponse_refus(refus, mode_llm="mock", audit_seq=4) == {
        "statut": "refus", "motif": "mls", "explication": "Habilitation insuffisante.",
        "mode_llm": "mock", "audit_seq": 4,
    }  # fmt: skip
    erreur = Refus("hors_perimetre", "execution", "Échec.", erreur=True)
    assert sortie.reponse_refus(erreur, mode_llm="mock", audit_seq=5) == {
        "statut": "erreur", "explication": "Échec.", "mode_llm": "mock", "audit_seq": 5,
    }  # fmt: skip


def test_horloge_par_defaut_donne_l_heure_utc():
    assert Copilote.__init__.__kwdefaults__["horloge"]().utcoffset().total_seconds() == 0
