"""Clé de signature RS256 : génération, chargement, JWKS, rotation."""

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from sga.auth.cles import ClesError, charger_cles, ecrire_publique, generer_cle_privee
from sga.iam.jwt import AuthError

from .conftest import KID, fabriquer_jeton


def test_generation_et_chargement(tmp_path):
    chemin = tmp_path / "sous" / "cle.pem"
    generer_cle_privee(chemin, bits=2048)
    cles = charger_cles(chemin, "kid-0001")
    assert cles.kid == "kid-0001" and list(cles.publiques) == ["kid-0001"]
    assert cles.privee.key_size == 2048
    assert b"BEGIN PRIVATE KEY" in chemin.read_bytes()


def test_la_generation_n_ecrase_jamais_une_cle(tmp_path):
    chemin = tmp_path / "cle.pem"
    generer_cle_privee(chemin, bits=2048)
    contenu = chemin.read_bytes()
    with pytest.raises(ClesError, match="existe déjà"):
        generer_cle_privee(chemin, bits=2048)
    assert chemin.read_bytes() == contenu


def test_jwks_conforme_a_la_rfc_7517(cles):
    jwks = cles.jwks()
    assert len(jwks["keys"]) == 1
    cle = jwks["keys"][0]
    assert {"kty", "n", "e", "kid", "use", "alg"} <= set(cle)
    assert (cle["kty"], cle["use"], cle["alg"], cle["kid"]) == ("RSA", "sig", "RS256", KID)
    assert "d" not in cle and "p" not in cle  # jamais d'élément privé


def test_fournisseur_choisit_la_cle_par_kid(cles):
    jeton = fabriquer_jeton(cles, {"sub": "x"})
    assert cles.fournisseur()(jeton).public_numbers() == cles.privee.public_key().public_numbers()


def test_fournisseur_refuse_un_kid_inconnu_absent_ou_un_jeton_illisible(cles):
    cle_de = cles.fournisseur()
    with pytest.raises(AuthError, match="unknown_signing_key"):
        cle_de(fabriquer_jeton(cles, {"sub": "x"}, kid="autre"))
    with pytest.raises(AuthError, match="unknown_signing_key"):
        cle_de(fabriquer_jeton(cles, {"sub": "x"}, kid=None))
    with pytest.raises(AuthError, match="malformed_token"):
        cle_de("pas.un.jeton")


def test_rotation_deux_cles_publiees_les_deux_acceptees(tmp_path, cles):
    ancienne = tmp_path / "ancienne.pem"
    generer_cle_privee(ancienne, bits=2048)
    vieille = charger_cles(ancienne, "ancien-kid")
    publique = tmp_path / "ancienne.pub"
    ecrire_publique(vieille, publique)
    nouvelle = tmp_path / "nouvelle.pem"
    generer_cle_privee(nouvelle, bits=2048)
    en_rotation = charger_cles(nouvelle, "nouveau-kid", publique, "ancien-kid")
    assert {k["kid"] for k in en_rotation.jwks()["keys"]} == {"nouveau-kid", "ancien-kid"}
    jeton_ancien = fabriquer_jeton(vieille, {"sub": "x"}, kid="ancien-kid")
    cle = en_rotation.fournisseur()(jeton_ancien)
    assert pyjwt.decode(jeton_ancien, cle, algorithms=["RS256"]) == {"sub": "x"}


@pytest.mark.parametrize(
    ("publique", "kid"),
    [("fichier", None), (None, "kid-precedent")],
    ids=["sans_kid", "sans_fichier"],
)
def test_cle_precedente_fichier_et_kid_vont_ensemble(tmp_path, cles, publique, kid):
    chemin = tmp_path / "cle.pem"
    generer_cle_privee(chemin, bits=2048)
    with pytest.raises(ClesError, match="vont ensemble"):
        charger_cles(chemin, "kid-0001", None if publique is None else tmp_path / "p.pub", kid)


def test_cle_precedente_au_meme_kid_refusee(tmp_path):
    chemin = tmp_path / "cle.pem"
    generer_cle_privee(chemin, bits=2048)
    cles = charger_cles(chemin, "meme-kid")
    ecrire_publique(cles, tmp_path / "p.pub")
    with pytest.raises(ClesError, match="doit différer"):
        charger_cles(chemin, "meme-kid", tmp_path / "p.pub", "meme-kid")


def test_cle_precedente_illisible_ou_invalide(tmp_path):
    chemin = tmp_path / "cle.pem"
    generer_cle_privee(chemin, bits=2048)
    with pytest.raises(ClesError, match="publique précédente illisible"):
        charger_cles(chemin, "kid-0001", tmp_path / "absente.pub", "kid-0000")
    (tmp_path / "mauvaise.pub").write_text("pas une clé", encoding="utf-8")
    with pytest.raises(ClesError, match="publique précédente invalide"):
        charger_cles(chemin, "kid-0001", tmp_path / "mauvaise.pub", "kid-0000")


def test_cle_privee_absente_ou_invalide(tmp_path):
    with pytest.raises(ClesError, match="clé privée illisible"):
        charger_cles(tmp_path / "absente.pem", "kid-0001")
    (tmp_path / "mauvaise.pem").write_text("pas une clé", encoding="utf-8")
    with pytest.raises(ClesError, match="clé privée invalide"):
        charger_cles(tmp_path / "mauvaise.pem", "kid-0001")


def test_seule_une_cle_rsa_d_au_moins_2048_bits_est_acceptee(tmp_path):
    def ecrire(cle, nom):
        chemin = tmp_path / nom
        chemin.write_bytes(
            cle.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        return chemin

    with pytest.raises(ClesError, match="clé RSA"):
        charger_cles(ecrire(ec.generate_private_key(ec.SECP256R1()), "ec.pem"), "kid-0001")
    petite = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    with pytest.raises(ClesError, match="1024 bits"):
        charger_cles(ecrire(petite, "petite.pem"), "kid-0001")
