"""Mots de passe : argon2id, robustesse minimale, vérification à temps uniforme."""

import pytest

from sga.auth import motdepasse
from sga.auth.motdepasse import (
    MotDePasseFaible,
    faux_hache,
    hacher,
    valider_robustesse,
    verifier,
    verifier_a_temps_uniforme,
)

from .conftest import MOT_DE_PASSE


def test_le_hache_est_argon2id_et_sale(hache):
    assert hache.startswith("$argon2id$")
    assert hacher(MOT_DE_PASSE) != hache  # sel aléatoire


def test_verification(hache):
    assert verifier(hache, MOT_DE_PASSE)
    assert not verifier(hache, MOT_DE_PASSE + "x")
    assert not verifier(hache, "")


def test_un_hache_illisible_ne_leve_pas_et_ne_valide_rien():
    assert verifier("pas-un-hache", MOT_DE_PASSE) is False
    assert verifier("", MOT_DE_PASSE) is False


@pytest.mark.parametrize(
    ("mot_de_passe", "attendu"),
    [
        ("court", "entre 12 et 256"),
        ("x" * 257, "entre 12 et 256"),
        ("aaaaaaaaaaaaaaaa", "répétitif"),
        ("abababababababab", "répétitif"),
        ("monLoginEstIci!", "identifiant"),
    ],
)
def test_robustesse_refusee(mot_de_passe, attendu):
    with pytest.raises(MotDePasseFaible, match=attendu):
        valider_robustesse(mot_de_passe, "monlogin")


def test_robustesse_acceptee():
    valider_robustesse(MOT_DE_PASSE, "a.mkt")
    valider_robustesse("x" * 12 + "ABCD")  # sans login : pas de contrôle d'inclusion


def test_un_login_inconnu_coute_un_calcul_argon2_comme_un_vrai_compte(monkeypatch, hache):
    appels = []
    reel = motdepasse.verifier
    monkeypatch.setattr(motdepasse, "verifier", lambda h, m: appels.append(h) or reel(h, m))
    assert verifier_a_temps_uniforme(hache, MOT_DE_PASSE) is True
    assert verifier_a_temps_uniforme(hache, "faux mot de passe") is False
    assert verifier_a_temps_uniforme(None, MOT_DE_PASSE) is False  # login inconnu
    assert appels == [hache, hache, faux_hache()]  # toujours exactement un calcul


def test_un_compte_sans_mot_de_passe_ne_reussit_jamais():
    assert verifier_a_temps_uniforme(None, "") is False
    assert (
        verifier_a_temps_uniforme(
            None, "\x00 secret jete, jamais comparé à un vrai mot de passe \x00"
        )
        is False
    )


def test_le_faux_hache_est_calcule_une_fois():
    assert faux_hache() is faux_hache()
