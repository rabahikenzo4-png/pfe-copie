"""Assemblage du Copilot depuis l'environnement (utilisé par l'API)."""

from __future__ import annotations

from functools import lru_cache

from sga.audit.contexte import AuditAvecContexte
from sga.audit.store import PgAuditStore
from sga.auth.wiring import get_matrice
from sga.graph.client import get_driver
from sga.graph.semantique import GrapheSemantique
from sga.llm.factory import build_embedder
from sga.llm.wiring import get_llm
from sga.pdp.acces import Moteur
from sga.pep.copilote.copilote import Copilote
from sga.pep.copilote.documents_pg import DocumentsPg
from sga.pep.copilote.lecteur_pg import LecteurPg
from sga.policy.catalogue import charger_catalogue
from sga.rag.corpus import charger_corpus
from sga.securite.admission import GardeInference
from sga.securite.historique_pg import HistoriquePg, SourceGroupesPg
from sga.semantique.modele import charger_modele
from sga.settings import get_settings


@lru_cache
def get_copilote() -> Copilote:
    settings = get_settings()  # lève SettingsError : pas de Copilot sans secrets valides
    catalogue = charger_catalogue()
    matrice = get_matrice()
    llm = get_llm()
    return Copilote(
        modele=charger_modele(catalogue=catalogue),
        moteur=Moteur(matrice, catalogue),
        graphe=GrapheSemantique(get_driver()),
        llm=llm,
        audit=AuditAvecContexte(PgAuditStore(settings.audit_writer_dsn), llm_mode=llm.mode),
        garde=GardeInference(
            SourceGroupesPg(settings.inference_dsn),
            HistoriquePg(settings.inference_dsn),
            k=matrice.k,
        ),
        lecteur=LecteurPg(settings.app_reader_dsn),
        documents=DocumentsPg(
            settings.rag_dsn, build_embedder(settings), {d.id: d for d in charger_corpus()}
        ),
    )
