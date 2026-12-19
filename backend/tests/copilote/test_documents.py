"""Outil `document` du Copilot (P8.4) : extraits cités, audit sans texte, échecs fermés."""

import json

import pytest

from sga.audit.chain import verify_chain
from sga.auth.erreurs import ErreurApi
from sga.pdp.acces import Principal
from sga.pep.copilote.documents import SYNTHESE_VIDE, contexte_de, references
from sga.pep.copilote.erreurs import ComposantIndisponible
from sga.rag.corpus import charger_corpus
from sga.rag.fusion import Contexte, Extrait, ExtraitNonVisible, ModeleIncompatible
from sga.rag.recherche import Resultat
from tests.copilote.conftest import DIR, NOW, QUESTION

CORPUS = {d.id: d for d in charger_corpus()}
DOC = {"outil": "document", "question_documentaire": "Comment fonctionne le k-anonymat ?"}


class LlmDocument:
    mode = "mock"

    def chat(self, *_):
        return json.dumps(DOC)

    def disponible(self):
        return True


class DocumentsFactices:
    seuil = 0.5
    corpus = CORPUS

    def __init__(self, resultat=None, erreur=None):
        self.resultat, self.erreur, self.appels = resultat, erreur, []

    def rechercher(self, question, contexte):
        self.appels.append((question, contexte))
        if self.erreur:
            raise self.erreur
        return self.resultat


def extrait(id_=1, doc="politique-k-anonymat", sim=0.8):
    return Extrait(id_, doc, 0, f"SECRET-TEXTE-{id_}", "m", sim, 0.03)


def construire(monde, fabriquer, documents):
    monde.llm = LlmDocument()
    copilote = fabriquer()
    copilote.documents = documents
    return copilote


def evenements(monde):
    return [e.event_type for e in monde.audit.entries()]


def charge(monde, evenement):
    return next(json.loads(e.payload) for e in monde.audit.entries() if e.event_type == evenement)


def test_reponse_documentaire_cite_les_extraits_sans_donnees(monde, fabriquer):
    docs = DocumentsFactices(Resultat((extrait(1), extrait(2)), True, 5))
    r = construire(monde, fabriquer, docs).ask(DIR, QUESTION)
    assert (r["statut"], r["outil"], r["mode_llm"], r["audit_seq"]) == ("ok", "document", "mock", 1)
    assert [e["texte"] for e in r["extraits"]] == ["SECRET-TEXTE-1", "SECRET-TEXTE-2"]
    assert r["extraits"][0]["titre"] == CORPUS["politique-k-anonymat"].titre
    assert r["extraits"][0]["categorie"] == "politique_acces"
    assert "2 extrait(s)" in r["synthese"] and "lignes" not in r
    assert monde.lecteur.appels == [] and monde.source.appels == []  # aucune donnée lue
    # le contexte vient du jeton et de la matrice, la question est celle du LLM
    question, contexte = docs.appels[0]
    assert question == DOC["question_documentaire"]
    assert contexte == Contexte("DIR", monde.moteur.matrice.familles["DIR"].habilitation, None)


def test_audit_garde_les_identifiants_jamais_le_texte(monde, fabriquer):
    docs = DocumentsFactices(Resultat((extrait(7),), True, 3))
    construire(monde, fabriquer, docs).ask(DIR, QUESTION)
    assert evenements(monde) == ["copilote_document"] and verify_chain(monde.audit.entries()).ok
    entree = charge(monde, "copilote_document")
    assert entree["extraits"] == [{"id": 7, "document": "politique-k-anonymat", "ordre": 0}]
    assert (entree["pertinent"], entree["candidats"], entree["seuil"]) == (True, 3, 0.5)
    assert entree["requete"] == DOC and entree["contexte"]["famille"] == "DIR"
    assert "SECRET-TEXTE" not in json.dumps([e.payload for e in monde.audit.entries()])


def test_aucun_document_pertinent_n_est_pas_un_refus(monde, fabriquer):
    docs = DocumentsFactices(Resultat((), False, 4))
    r = construire(monde, fabriquer, docs).ask(DIR, QUESTION)
    assert (r["statut"], r["extraits"], r["synthese"]) == ("ok", [], SYNTHESE_VIDE)
    assert charge(monde, "copilote_document")["pertinent"] is False


def test_sans_recherche_documentaire_503(monde, fabriquer):
    with pytest.raises(ErreurApi) as e:
        construire(monde, fabriquer, None).ask(DIR, QUESTION)
    assert (e.value.statut, e.value.erreur) == (503, "documents_indisponible")
    assert evenements(monde) == []


def test_composant_en_panne_donne_503(monde, fabriquer):
    docs = DocumentsFactices(erreur=ComposantIndisponible("documents"))
    with pytest.raises(ErreurApi) as e:
        construire(monde, fabriquer, docs).ask(DIR, QUESTION)
    assert (e.value.statut, e.value.erreur) == (503, "documents_indisponible")
    docs = DocumentsFactices(erreur=ComposantIndisponible("llm"))
    with pytest.raises(ErreurApi) as e:
        construire(monde, fabriquer, docs).ask(DIR, QUESTION)
    assert e.value.erreur == "llm_indisponible"


@pytest.mark.parametrize(
    "erreur, code",
    [
        (ExtraitNonVisible("extrait 9 : non visible"), "document:fuite"),
        (ModeleIncompatible("extrait 9 : autre modèle"), "document:modele"),
    ],
)
def test_resultat_inutilisable_journalise_sans_texte(monde, fabriquer, erreur, code):
    r = construire(monde, fabriquer, DocumentsFactices(erreur=erreur)).ask(DIR, QUESTION)
    assert r["statut"] == "erreur" and "extrait 9" not in json.dumps(r) and "extraits" not in r
    assert evenements(monde) == ["copilote_refus"]
    entree = charge(monde, "copilote_refus")
    assert entree["code"] == code and "extrait 9" in entree["detail"]
    assert entree["contexte"]["famille"] == "DIR"


def test_contexte_de_porte_l_habilitation_et_le_produit(moteur):
    prd = Principal("u-prd", "PRD", "PRD_PACK", produit="pack")
    c = contexte_de(prd, moteur)
    assert c == Contexte("PRD", moteur.matrice.familles["PRD"].habilitation, "pack")
    assert contexte_de(DIR, moteur).produit is None


def test_references_ne_contiennent_que_des_identifiants():
    assert references((extrait(3, "ctrl-x"),)) == [{"id": 3, "document": "ctrl-x", "ordre": 0}]


# --- profil sans donnée ouverte (AUD) : route directe vers les documents, sans LLM -------------
AUD = Principal("u-aud-01", "AUD", "AUD_CONFORMITE")
QUESTION_AUD = "Comment traiter une alerte d'inférence ?"


class LlmInterdit:
    mode = "mock"

    def chat(self, *_):
        raise AssertionError("le LLM ne doit pas être appelé pour un profil sans donnée")

    def disponible(self):
        return True


def construire_aud(monde, fabriquer, documents):
    monde.llm = LlmInterdit()
    copilote = fabriquer()
    copilote.documents = documents
    return copilote


def test_aud_interroge_les_documents_sans_appeler_le_llm(monde, fabriquer):
    docs = DocumentsFactices(Resultat((extrait(4, "ctrl-alerte-inference"),), True, 2))
    r = construire_aud(monde, fabriquer, docs).ask(AUD, QUESTION_AUD)
    assert (r["statut"], r["outil"]) == ("ok", "document") and len(r["extraits"]) == 1
    question, contexte = docs.appels[0]
    assert question == QUESTION_AUD and contexte == Contexte("AUD", 0, None)
    entree = charge(monde, "copilote_document")
    assert entree["requete"]["route"] == "contexte_vide" and entree["contexte"]["habilitation"] == 0
    assert monde.lecteur.appels == [] and monde.source.appels == []


def test_aud_sans_document_pertinent_garde_le_refus_rbac(monde, fabriquer):
    docs = DocumentsFactices(Resultat((), False, 3))
    r = construire_aud(monde, fabriquer, docs).ask(AUD, "Quel est le taux de détention ?")
    assert (r["statut"], r["motif"]) == ("refus", "rbac") and "extraits" not in r
    assert evenements(monde) == ["copilote_refus"]
    entree = charge(monde, "copilote_refus")
    assert entree["code"] == "contexte_vide" and entree["candidats"] == 3


def test_aud_sans_recherche_documentaire_garde_le_refus_rbac(monde, fabriquer):
    r = construire_aud(monde, fabriquer, None).ask(AUD, QUESTION_AUD)
    assert (r["statut"], r["motif"]) == ("refus", "rbac")
    assert charge(monde, "copilote_refus")["code"] == "contexte_vide"


# --- P8.5 : définitions dans le prompt, document de politique pour chaque refus ----------------
class LlmEspion(LlmDocument):
    def __init__(self, reponse):
        self.reponse, self.systemes = reponse, []

    def chat(self, system, user, schema=None):
        self.systemes.append(system)
        return json.dumps(self.reponse)


def test_le_prompt_du_llm_recoit_les_definitions_visibles(monde, fabriquer):
    monde.llm = LlmEspion({"outil": "hors_perimetre"})
    copilote = fabriquer()
    copilote.documents = DocumentsFactices()
    copilote.ask(DIR, QUESTION)
    system = monde.llm.systemes[0]
    assert "Définitions métier" in system and "part des clients" in system
    assert "Débit mensuel moyen :" in system  # DIR (habilitation 4) voit les flux


def test_sans_documents_le_prompt_n_a_pas_de_definitions(monde, fabriquer):
    monde.llm = LlmEspion({"outil": "hors_perimetre"})
    fabriquer().ask(DIR, QUESTION)
    assert "part des clients" not in monde.llm.systemes[0]


def test_un_refus_cite_son_document_de_politique(monde, fabriquer):
    monde.llm = LlmEspion({"outil": "hors_perimetre"})
    copilote = fabriquer()
    copilote.documents = DocumentsFactices(Resultat((), False, 0))
    expire = Principal("u-x", "DIR", "DIR_RETAIL", valid_until=NOW.replace(year=2020))
    r = copilote.ask(expire, QUESTION)  # contexte vide + aucun document -> refus rbac
    assert r["motif"] == "rbac" and r["reference"]["document"] == "politique-rbac"
    assert r["reference"]["titre"] and r["reference"]["texte"]
    assert charge(monde, "copilote_refus")["reference"] == "politique-rbac"
    assert r["reference"]["texte"][:40] not in json.dumps(charge(monde, "copilote_refus"))


def test_refus_sans_document_ou_en_erreur_n_a_pas_de_reference(monde, fabriquer):
    # hors périmètre : pas de document ; recherche non configurée : pas de référence non plus
    monde.llm = LlmEspion({"outil": "hors_perimetre"})
    copilote = fabriquer()
    copilote.documents = DocumentsFactices()
    r = copilote.ask(DIR, QUESTION)
    assert r["motif"] == "hors_perimetre" and "reference" not in r
    r = fabriquer().ask(Principal("u-x", "DIR", "DIR_RETAIL", valid_until=NOW.replace(year=2020)),
                        QUESTION)  # fmt: skip
    assert "reference" not in r
