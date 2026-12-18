"""Valeurs par défaut des composants : horloge réelle, branches rares du magasin et du contrôle."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sga.auth.comptes import GestionComptes
from sga.auth.controle import Controleur
from sga.auth.modele import Compte
from sga.auth.service import AuthService
from sga.auth.stockage import StockageMemoire
from sga.iam.chargeur import Plan, appliquer
from sga.pdp.acces.matrice import Poste
from sga.pdp.acces.modele import Principal

from .conftest import compte


def maintenant_reel(horloge) -> bool:
    return (
        abs(horloge() - datetime.now(UTC)) < timedelta(seconds=5) and horloge().tzinfo is not None
    )


def test_les_composants_utilisent_l_horloge_reelle_par_defaut(
    stockage, emetteur, journal, verifier
):
    assert maintenant_reel(AuthService(stockage, emetteur, journal).horloge)
    assert maintenant_reel(Controleur(verifier, stockage, {"MKT"}).horloge)
    gestion = GestionComptes(stockage, journal)
    assert maintenant_reel(gestion.horloge)
    assert len(gestion.lister(Principal("u-aud-01", "AUD", "DPO"))) == 4


def test_un_compte_supprime_n_est_pas_mis_en_cache(controleur, emetteur, stockage, horloge):
    import pytest

    from sga.auth.erreurs import ErreurApi

    jeton = emetteur.jetons(stockage.compte("u-mkt-01"), horloge())[0].acces
    del stockage._comptes["u-mkt-01"]
    for _ in range(2):  # deux requêtes : la seconde ne lit pas un « absent » en cache
        with pytest.raises(ErreurApi) as exc:
            controleur.authentifier(jeton)
        assert exc.value.erreur == "compte_inactif"
    assert "u-mkt-01" not in controleur._cache


def test_modification_d_identite_sans_revocation_appliquee(stockage, horloge):
    actuel = stockage.compte("u-mkt-01")
    from sga.iam.chargeur import Action

    plan = Plan((), (Action("modifier", "u-mkt-01", replace(actuel, nom="Nouveau")),), "v2")
    appliquer(plan, stockage, horloge())
    assert stockage.compte("u-mkt-01").nom == "Nouveau"
    assert stockage.revoque_avant("u-mkt-01") is None  # un simple changement de nom ne révoque rien


def test_un_poste_porte_mais_jamais_enregistre_n_est_pas_conserve():
    s = StockageMemoire()
    s.creer_compte(compte(None), datetime.now(UTC))  # poste RESP_CRM, absent du registre
    s.enregistrer_postes([Poste("DPO", "Délégué", "AUD", None)])
    assert [p.code for p in s.postes()] == ["DPO"]
    assert isinstance(s.compte("u-mkt-01"), Compte)
