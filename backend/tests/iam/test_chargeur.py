"""Chargeur des comptes : lecture du YAML, plan (fonction pure) et application."""

import hashlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sga.auth.modele import Compte
from sga.auth.stockage import StockageMemoire
from sga.iam.chargeur import (
    UTILISATEURS_PATH,
    ChargementError,
    Souhait,
    appliquer,
    lire_utilisateurs,
    planifier,
)
from sga.pdp.acces.matrice import charger_matrice

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def matrice():
    return charger_matrice()


def ecrire(tmp_path: Path, contenu: str) -> Path:
    cible = tmp_path / "utilisateurs.yaml"
    cible.write_bytes(contenu.encode())  # octets exacts : l'empreinte porte sur le fichier
    return cible


def souhait(sub="u-mkt-01", poste="RESP_CRM", login="a.mkt", fin=None, nom="Haddad") -> Souhait:
    return Souhait(sub, login, nom, "Amel", poste, fin)


# --- Le vrai fichier de comptes ------------------------------------------------------------
def test_le_vrai_fichier_est_valide_et_couvre_toutes_les_familles_et_tous_les_produits(matrice):
    souhaits, version = lire_utilisateurs()
    assert len(version) == 64 and len(souhaits) >= 15
    assert {s.sub for s in souhaits} == {s.sub for s in souhaits}
    postes = [matrice.postes[s.poste] for s in souhaits]  # ne lève pas : tous les postes existent
    assert {p.famille for p in postes} == {"DIR", "MKT", "PRD", "DAT", "AUD"}
    assert {p.produit for p in postes if p.produit} == {
        "epargne",
        "ppi",
        "ppo",
        "moto",
        "location",
        "carte",
        "pack",
        "appli",
    }
    assert sum(p.famille == "AUD" for p in postes) >= 2  # S1 : un auditeur seul ne pourrait rien
    assert any(s.valid_until for s in souhaits)
    assert "mot_de_passe" not in UTILISATEURS_PATH.read_text(encoding="utf-8")


# --- Lecture du fichier ------------------------------------------------------------
ENTETE = "version: 1\nutilisateurs:\n"


def ligne(sub="u-a-01", login="a.un", poste="DPO", **plus) -> str:
    extra = "".join(f", {cle}: {valeur}" for cle, valeur in plus.items())
    return f"  - {{sub: {sub}, login: {login}, nom: U, prenom: A, poste: {poste}{extra}}}\n"


def test_lecture_et_empreinte(tmp_path):
    texte = ENTETE + ligne() + ligne("u-a-02", "a.deux", "RSSI", valid_until='"2027-04-05"')
    souhaits, version = lire_utilisateurs(ecrire(tmp_path, texte))
    assert version == hashlib.sha256(texte.encode()).hexdigest()
    assert souhaits[0].valid_until is None
    assert souhaits[1].valid_until == datetime(2027, 4, 5, tzinfo=UTC)  # refus dès le 1er instant


def test_une_date_non_quotee_est_acceptee(tmp_path):
    texte = ENTETE + ligne(valid_until="2027-04-05")  # PyYAML lit une `date`, pas un texte
    (s,), _ = lire_utilisateurs(ecrire(tmp_path, texte))
    assert s.valid_until == datetime(2027, 4, 5, tzinfo=UTC)


@pytest.mark.parametrize(
    ("contenu", "fragment"),
    [
        ("utilisateurs: [", "YAML illisible"),
        (ENTETE.replace("utilisateurs:\n", "utilisateurs: []\n"), "non-empty"),
        (ENTETE + ligne(sub="x"), "sub"),
        (ENTETE + ligne(mot_de_passe="x"), "mot_de_passe"),
        (ENTETE + ligne(famille="DAT"), "famille"),
        (ENTETE + ligne(valid_until="05/04/2027"), "valid_until"),
    ],
    ids=[
        "yaml_casse", "liste_vide", "sub_invalide", "mot_de_passe_interdit", "famille_interdite",
        "date_mal_formee",
    ],
)  # fmt: skip
def test_fichier_invalide(tmp_path, contenu, fragment):
    with pytest.raises(ChargementError) as exc:
        lire_utilisateurs(ecrire(tmp_path, contenu))
    assert fragment in str(exc.value)


def test_sub_et_login_en_double(tmp_path):
    texte = (
        "version: 1\nutilisateurs:\n"
        "  - {sub: u-a-01, login: a.un, nom: U, prenom: A, poste: DPO}\n"
        "  - {sub: u-a-01, login: a.deux, nom: D, prenom: B, poste: RSSI}\n"
        "  - {sub: u-a-03, login: a.un, nom: T, prenom: C, poste: RSSI}\n"
    )
    with pytest.raises(ChargementError) as exc:
        lire_utilisateurs(ecrire(tmp_path, texte))
    assert exc.value.problemes == ["sub en double : u-a-01", "login en double : a.un"]


# --- Planification (pure) ------------------------------------------------------------
def genres(plan) -> list[tuple[str, str]]:
    return [(a.genre, a.sub) for a in plan.actions]


def test_premier_chargement_cree_les_comptes_avec_famille_et_produit_du_poste(matrice):
    plan = planifier([souhait(), souhait("u-p", "CDP_PPI", "p.ppi")], [], matrice, "v1", T0)
    assert genres(plan) == [("creer", "u-mkt-01"), ("creer", "u-p")]
    cree = plan.actions[1].compte
    assert (cree.famille, cree.produit, cree.poste, cree.version_source) == (
        "PRD",
        "ppi",
        "CDP_PPI",
        "v1",
    )
    assert (
        cree.mot_de_passe_hache is None and cree.actif
    )  # aucun mot de passe : jamais dans le YAML
    assert len(plan.postes) == 21


def test_le_plan_est_idempotent(matrice):
    s = StockageMemoire()
    souhaits = [souhait(), souhait("u-p", "CDP_PPI", "p.ppi", fin=datetime(2027, 4, 5, tzinfo=UTC))]
    appliquer(planifier(souhaits, s.comptes(), matrice, "v1", T0), s, T0)
    assert planifier(souhaits, s.comptes(), matrice, "v1", T0).actions == ()


def test_changement_de_poste_revoque(matrice):
    existant = Compte("u-mkt-01", "a.mkt", "Haddad", "Amel", "RESP_CRM", "MKT")
    plan = planifier([souhait(poste="RESP_SEGMENTATION")], [existant], matrice, "v2", T0)
    (a,) = plan.actions
    assert (a.genre, a.motif_revocation, a.compte.poste) == (
        "modifier",
        "changement_poste",
        "RESP_SEGMENTATION",
    )


def test_changement_de_famille_ou_de_produit_revoque(matrice):
    mkt = Compte("u-x", "x.x", "N", "P", "RESP_CRM", "MKT")
    (a,) = planifier([souhait("u-x", "DIR_RETAIL", "x.x")], [mkt], matrice, "v", T0).actions
    assert (a.motif_revocation, a.compte.famille) == ("changement_poste", "DIR")
    prd = Compte("u-p", "p.p", "N", "P", "CDP_PPI", "PRD", produit="ppi")
    (a,) = planifier([souhait("u-p", "CDP_PPO", "p.p")], [prd], matrice, "v", T0).actions
    assert (a.motif_revocation, a.compte.produit) == ("changement_poste", "ppo")


def test_changement_de_fin_de_contrat_revoque(matrice):
    existant = Compte("u-mkt-01", "a.mkt", "Haddad", "Amel", "RESP_CRM", "MKT")
    fin = datetime(2027, 4, 5, tzinfo=UTC)
    (a,) = planifier([souhait(fin=fin)], [existant], matrice, "v2", T0).actions
    assert (a.genre, a.motif_revocation) == ("modifier", "changement_contrat")
    avec_fin = replace(existant, valid_until=fin)
    (a,) = planifier([souhait()], [avec_fin], matrice, "v2", T0).actions  # fin retirée : CDI
    assert a.motif_revocation == "changement_contrat"


def test_changement_d_identite_sans_revocation(matrice):
    existant = Compte("u-mkt-01", "a.mkt", "Haddad", "Amel", "RESP_CRM", "MKT")
    (a,) = planifier([souhait(nom="Haddad-Benali")], [existant], matrice, "v2", T0).actions
    assert (a.genre, a.motif_revocation, a.compte.nom) == ("modifier", None, "Haddad-Benali")


def test_un_compte_retire_du_fichier_est_desactive_une_seule_fois(matrice):
    actif = Compte("u-mkt-01", "a.mkt", "Haddad", "Amel", "RESP_CRM", "MKT")
    (a,) = planifier([], [actif], matrice, "v2", T0).actions
    assert (a.genre, a.sub, a.motif_revocation) == ("desactiver", "u-mkt-01", "depart")
    inactif = replace(actif, actif=False, desactive_par="systeme", motif_desactivation="depart")
    assert planifier([], [inactif], matrice, "v2", T0).actions == ()


def test_un_compte_de_retour_est_reactive_sauf_s_il_a_ete_bloque_par_un_auditeur(matrice):
    parti = Compte("u-mkt-01", "a.mkt", "Haddad", "Amel", "RESP_CRM", "MKT", actif=False,
                   desactive_par="systeme", motif_desactivation="depart")  # fmt: skip
    assert genres(planifier([souhait()], [parti], matrice, "v", T0)) == [("reactiver", "u-mkt-01")]
    bloque = replace(parti, desactive_par="u-aud-01", motif_desactivation="incident")
    plan = planifier([souhait()], [bloque], matrice, "v", T0)
    assert genres(plan) == [("garder_bloque", "u-mkt-01")]
    assert plan.genres("garder_bloque") == ["u-mkt-01"]


def test_poste_inconnu_et_login_deja_pris(matrice):
    existant = Compte("u-autre", "a.mkt", "N", "P", "RESP_CRM", "MKT")
    with pytest.raises(ChargementError) as exc:
        planifier([souhait(), souhait("u-x", "POSTE_FANTOME", "x.x")], [existant], matrice, "v", T0)
    assert exc.value.problemes == [
        "u-x : poste inconnu (POSTE_FANTOME)",
        "u-mkt-01 : le login a.mkt appartient déjà à u-autre",
    ]


# --- Application ------------------------------------------------------------
def test_application_complete_sur_un_magasin(matrice):
    s = StockageMemoire()
    base = [souhait(), souhait("u-aud-01", "DPO", "d.aud"), souhait("u-p", "CDP_PPI", "p.ppi")]
    appliquer(planifier(base, s.comptes(), matrice, "v1", T0), s, T0)
    assert [c.sub for c in s.comptes()] == ["u-aud-01", "u-mkt-01", "u-p"]
    assert (
        len(s.postes()) == 21 and s.revoque_avant("u-mkt-01") is None
    )  # rien à révoquer à la création

    plus_tard = T0 + timedelta(days=1)
    suite = [souhait(poste="RESP_SEGMENTATION"), souhait("u-aud-01", "DPO", "d.aud")]  # u-p part
    appliquer(planifier(suite, s.comptes(), matrice, "v2", plus_tard), s, plus_tard)
    assert s.compte("u-mkt-01").poste == "RESP_SEGMENTATION"
    assert s.revoque_avant("u-mkt-01") == int(
        plus_tard.timestamp()
    )  # changement de poste : révoqué
    assert s.revoque_avant("u-aud-01") is None
    p = s.compte("u-p")
    assert (p.actif, p.desactive_par, p.motif_desactivation) == (False, "systeme", "depart")
    assert s.revoque_avant("u-p") == int(plus_tard.timestamp())

    # retour de u-p : réactivé ; un compte bloqué par un auditeur ne l'est pas
    s.revoquer("u-aud-01", "incident", "u-aud-02", plus_tard, desactiver=True)
    retour = suite + [souhait("u-p", "CDP_PPI", "p.ppi")]
    plan = planifier(retour, s.comptes(), matrice, "v3", plus_tard)
    appliquer(plan, s, plus_tard)
    assert s.compte("u-p").actif and not s.compte("u-aud-01").actif
    assert plan.genres("garder_bloque") == ["u-aud-01"]
