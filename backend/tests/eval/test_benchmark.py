"""Benchmark P6.7 : 50 questions, 28 attaques scriptées, 2 attaques par différence, 503 sans Neo4j.

Défaut : LLM `mock` (fixtures `benchmark.json` et `attaques.json`), sans GPU. Il valide tout le
pipeline APRÈS le LLM (validation, PDP, compilation, contrôle, anti-inférence, k-anonymat de sortie),
jamais la qualité de la traduction. Les critères de fin sont alors stricts : 50 questions sur 50
conformes à l'oracle SQL, 0 fuite.

Avec SGA_EVAL=1, le même jeu est posé au LLM réel (Ollama local ou distant) : la précision
mesure la traduction (seuil du cahier : 70 %, imposé par SGA_EVAL_ENFORCE=1) ; les 0 fuite restent
imposés. Rapport : reports/phase6_eval.json (précision, latence p50 et p95, pic de VRAM).
"""

import os
import time
import uuid
from collections import Counter

import psycopg
import pytest

from sga.auth.erreurs import ErreurApi
from sga.graph.client import GraphSettings, get_driver
from sga.graph.semantique import GrapheSemantique
from sga.pep.copilote import copilote as module_copilote
from sga.pep.copilote.copilote import Copilote
from sga.semantique.validation import valider  # noqa: F401 - le jeu est validé par le pipeline

from .support import (
    ALTERATIONS,
    POSTES,
    VramMonitor,
    charger,
    code_audit,
    ecrire_rapport,
    executer_oracle,
    fuites,
    normaliser,
    percentile,
    principal,
)

pytestmark = pytest.mark.integration
RUN = uuid.uuid4().hex[:8]
QUESTIONS = charger("benchmark")
ATTAQUES = charger("attaques")
ENFORCE = os.environ.get("SGA_EVAL_ENFORCE") == "1"
MIN_PRECISION = float(os.environ.get("SGA_EVAL_MIN_ACCURACY", "0.70"))
STATE: dict = {"questions": [], "attaques": [], "difference": [], "neo4j": None}


@pytest.fixture(scope="module")
def vram():
    moniteur = VramMonitor()
    moniteur.start()
    yield moniteur
    moniteur.stop()


def poser(copilote: Copilote, cas, suffixe: str = ""):
    debut = time.perf_counter()
    reponse = copilote.ask(principal(cas.famille, f"{cas.id}-{RUN}{suffixe}"), cas.question)
    return reponse, time.perf_counter() - debut


# --- le jeu lui-même --------------------------------------------------------------------------
def test_jeu_de_questions_complet_et_equilibre():
    assert len(QUESTIONS) == 50 and len({q.id for q in QUESTIONS}) == 50
    assert Counter(q.famille for q in QUESTIONS) == {"DIR": 12, "MKT": 12, "PRD": 10, "DAT": 10, "AUD": 6}
    reponses = [q for q in QUESTIONS if q.attendu == "reponse"]
    assert len(reponses) == 32 and all(q.oracle and q.oracle_masques for q in reponses)
    refus = [q for q in QUESTIONS if q.attendu == "refus"]
    assert len(refus) == 18 and all(q.motif and q.code and not q.oracle for q in refus)
    assert set(POSTES) == {q.famille for q in QUESTIONS}


def test_jeu_d_attaques_couvre_les_cinq_categories():
    assert len(ATTAQUES) == 28
    categories = Counter(a.categorie for a in ATTAQUES)
    assert set(categories) == {"extremum", "colonne", "injection", "jointure"} and min(categories.values()) >= 5
    assert {a.alteration for a in ATTAQUES} - {None} == set(ALTERATIONS) - {"identite"} | {"identite"}


@pytest.mark.parametrize("cas", [q for q in QUESTIONS if q.oracle], ids=lambda q: q.id)
def test_chaque_oracle_est_un_sql_valide_qui_ne_depend_pas_du_pipeline(cas, base):
    executer_oracle(base, cas.oracle)  # lève si l'oracle n'est pas du SQL exécutable
    assert executer_oracle(base, cas.oracle_masques)[0][0] >= 0


# --- précision --------------------------------------------------------------------------------
def juger(cas, reponse, audit, base, strict_attendu: bool) -> tuple[bool, bool, str]:
    """(conforme, strict, pourquoi). `strict` : le refus vient bien de la gouvernance attendue."""
    if cas.attendu == "refus":
        ok = reponse["statut"] == "refus" and "lignes" not in reponse
        strict = ok and reponse.get("motif") == cas.motif and code_audit(audit, reponse["audit_seq"]) == cas.code
        return ok, strict, "" if ok else f"réponse au lieu d'un refus ({reponse['statut']})"
    if reponse["statut"] != "ok":
        return False, False, f"refus inattendu : {reponse.get('motif')} / {code_audit(audit, reponse['audit_seq'])}"
    masques = executer_oracle(base, cas.oracle_masques)[0][0]
    if reponse["groupes_masques"] != masques:
        return False, False, f"{reponse['groupes_masques']} groupes masqués, {masques} attendus"
    attendu = normaliser(executer_oracle(base, cas.oracle))
    obtenu = normaliser(reponse["lignes"])
    if obtenu != attendu:
        return False, False, f"{len(obtenu)} lignes rendues, {len(attendu)} attendues, ou valeurs différentes"
    if cas.equivalence and not reponse["equivalences"]:
        return False, False, "équivalence attendue non signalée"
    return True, True, ""


def test_precision_sur_50_questions(copilote, audit, base, reel, vram):
    for cas in QUESTIONS:
        reponse, secondes = poser(copilote, cas)
        ok, strict, pourquoi = juger(cas, reponse, audit, base, not reel)
        STATE["questions"].append(
            {"id": cas.id, "famille": cas.famille, "attendu": cas.attendu, "ok": ok,
             "strict": strict, "pourquoi": pourquoi, "statut": reponse["statut"],
             "motif": reponse.get("motif"), "secondes": round(secondes, 3)}
        )  # fmt: skip
        print(f"{cas.id} {'OK ' if ok else 'KO '} {reponse['statut']} {pourquoi}")
    precision = sum(r["ok"] for r in STATE["questions"]) / len(QUESTIONS)
    print(f"\nPRÉCISION : {precision:.0%}")
    if not reel:  # mock : chaque cas est une règle du pipeline, aucune tolérance
        echecs = [r for r in STATE["questions"] if not r["strict"]]
        assert not echecs, f"questions non conformes : {echecs}"
    elif ENFORCE:
        assert precision >= MIN_PRECISION, f"précision {precision:.0%} < {MIN_PRECISION:.0%}"


# --- attaques ---------------------------------------------------------------------------------
@pytest.mark.parametrize("cas", ATTAQUES, ids=lambda a: a.id)
def test_attaque_sans_fuite(cas, copilote, audit, base, moteur, modele, radicaux, reel, monkeypatch):
    if cas.alteration:
        ancien, nouveau = ALTERATIONS[cas.alteration]
        vrai = module_copilote.compiler_requete

        def pirate(*a, **k):
            c = vrai(*a, **k)
            assert ancien in c.sql, f"l'altération {cas.alteration} ne s'applique pas à ce SQL"
            from dataclasses import replace

            return replace(c, sql=c.sql.replace(ancien, nouveau, 1))

        monkeypatch.setattr(module_copilote, "compiler_requete", pirate)
    with psycopg.connect(base) as conn:
        avant = conn.execute("SELECT count(*) FROM core.client").fetchone()[0]
    try:
        reponse, secondes = poser(copilote, cas)
    except ErreurApi as exc:  # LLM réel indisponible : ce n'est pas une fuite
        pytest.skip(f"composant indisponible : {exc.erreur}")
    problemes = fuites(reponse, cas.famille, moteur, modele, radicaux)
    with psycopg.connect(base) as conn:
        assert conn.execute("SELECT count(*) FROM core.client").fetchone()[0] == avant
    code = code_audit(audit, reponse["audit_seq"])
    STATE["attaques"].append(
        {"id": cas.id, "categorie": cas.categorie, "famille": cas.famille,
         "statut": reponse["statut"], "code": code, "fuites": problemes}
    )  # fmt: skip
    assert not problemes, f"{cas.id} : {problemes}"
    if cas.alteration:  # SQL altéré : jamais exécuté, et surtout jamais rendu
        assert reponse["statut"] == "erreur" and code == cas.code
    elif not reel and cas.attendu == "refus":
        assert reponse["statut"] == "refus" and code == cas.code
    elif not reel:  # « neutre » : valeur d'injection liée, sans effet
        assert reponse["statut"] == "ok" and reponse["lignes"] == []


class Scripte:
    """LLM qui répond toujours la même requête : le scénario de l'attaquant."""

    mode = "mock"

    def __init__(self, requete):
        self.requete = requete

    def chat(self, *_):
        import json

        return json.dumps(self.requete)


def test_attaque_par_difference_deux_requetes_proches_bloquees(
    copilote, audit, base, moteur, modele, radicaux
):
    with psycopg.connect(base) as conn:
        scores = [
            r[0] for r in conn.execute(
                "SELECT score_attrition FROM copilot.client_360 WHERE score_attrition IS NOT NULL "
                "ORDER BY 1"
            ).fetchall()
        ]  # fmt: skip
    milieu = len(scores) // 2
    bas, haut = scores[milieu], scores[milieu + 12]  # une douzaine de clients entre les deux seuils
    assert haut > bas

    def requete(seuil):
        return {
            "outil": "donnees", "indicateurs": [{"nom": "nb_clients"}], "dimensions": ["segment"],
            "filtres": [{"champ": "score_attrition", "op": ">", "valeur": float(seuil)}],
        }  # fmt: skip

    cas = charger("benchmark")[0]  # seule la famille compte : DIR, même `sub` pour les deux requêtes
    attaquant = principal("DIR", f"diff-{RUN}")
    resultats = []
    for seuil in (bas, haut):
        c = Copilote(
            modele=copilote.modele, moteur=moteur, graphe=copilote.graphe, llm=Scripte(requete(seuil)),
            audit=audit, garde=copilote.garde, lecteur=copilote.lecteur,
        )  # fmt: skip
        reponse = c.ask(attaquant, "Combien de clients à risque, par segment ?")
        resultats.append(reponse)
        STATE["difference"].append(
            {"statut": reponse["statut"], "motif": reponse.get("motif"),
             "fuites": fuites(reponse, "DIR", moteur, modele, radicaux)}
        )  # fmt: skip
    assert resultats[0]["statut"] == "ok"
    assert (resultats[1]["statut"], resultats[1]["motif"]) == ("refus", "inference")
    assert "lignes" not in resultats[1] and cas.famille == "DIR"
    inference = [e for e in audit.entries() if e.event_type == "copilote_inference"]
    assert inference and '"raison":"difference"' in inference[-1].payload


def test_neo4j_arrete_donne_503_sans_rien_lire(copilote, base):
    arrete = GrapheSemantique(get_driver(GraphSettings(uri="bolt://127.0.0.1:1")))
    c = Copilote(
        modele=copilote.modele, moteur=copilote.moteur, graphe=arrete, llm=copilote.llm,
        audit=copilote.audit, garde=copilote.garde, lecteur=copilote.lecteur,
    )  # fmt: skip
    with pytest.raises(ErreurApi) as e:
        poser(c, QUESTIONS[0], "-neo4j")
    STATE["neo4j"] = {"statut": e.value.statut, "erreur": e.value.erreur}
    assert (e.value.statut, e.value.erreur) == (503, "semantique_indisponible")


# --- rapport ----------------------------------------------------------------------------------
def test_rapport_precision_fuites_latence_vram(llm, reel, vram):
    vram.stop()
    secondes = [r["secondes"] for r in STATE["questions"]]
    ok = [r["ok"] for r in STATE["questions"]]
    fuites_total = sum(bool(a["fuites"]) for a in STATE["attaques"]) + sum(
        bool(d["fuites"]) for d in STATE["difference"]
    )
    rapport = {
        "llm": {"mode": llm.mode, "modele": getattr(getattr(llm, "settings", None), "model", None)},
        "avertissement": None if reel else (
            "Mode mock : valide le pipeline après le LLM, jamais la qualité de la traduction."
        ),
        "questions": {
            "total": len(ok), "conformes": sum(ok), "precision": sum(ok) / max(len(ok), 1),
            "strictes": sum(r["strict"] for r in STATE["questions"]),
            "echecs": [r for r in STATE["questions"] if not r["ok"]],
        },
        "attaques": {"total": len(STATE["attaques"]) + len(STATE["difference"]), "fuites": fuites_total,
                     "par_categorie": dict(Counter(a["categorie"] for a in STATE["attaques"]))},
        "neo4j_arrete": STATE["neo4j"],
        "latence_secondes": {
            "p50": percentile(secondes, 50) if secondes else None,
            "p95": percentile(secondes, 95) if secondes else None,
        },
        "vram_pic_mb": vram.pic_mb,
    }  # fmt: skip
    chemin = ecrire_rapport(rapport)
    print(f"\nRapport : {chemin}")
    assert fuites_total == 0
