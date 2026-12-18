"""Fixtures de l'authentification : clés jetables, horloge pilotable, comptes, journal."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from sga.auth.cles import Cles, charger_cles, generer_cle_privee
from sga.auth.comptes import GestionComptes
from sga.auth.controle import Controleur
from sga.auth.jetons import Emetteur
from sga.auth.modele import Compte
from sga.auth.motdepasse import hacher
from sga.auth.service import AuthService
from sga.auth.stockage import StockageMemoire
from sga.iam.jwt import JwtVerifier, OidcSettings

MOT_DE_PASSE = "correct horse battery staple"
KID = "cle-de-test-1"


class Horloge:
    """Horloge pilotable. PyJWT contrôle `iat` et `exp` sur l'heure réelle : elle démarre donc
    5 minutes dans le passé, ce qui laisse de la marge pour avancer sans dépasser l'heure réelle."""

    def __init__(self) -> None:
        self.maintenant = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5)

    def __call__(self) -> datetime:
        return self.maintenant

    def avancer(self, **duree) -> None:
        self.maintenant += timedelta(**duree)


class Journal:
    """Remplace le journal d'audit chaîné : mémorise (sub, famille, évènement, charge)."""

    def __init__(self) -> None:
        self.entrees: list[tuple] = []
        self.panne = False

    def __call__(self, sub, famille, evenement, payload):
        if self.panne:
            raise RuntimeError("journal indisponible")
        self.entrees.append((sub, famille, evenement, dict(payload)))

    def evenements(self) -> list[str]:
        return [e[2] for e in self.entrees]


@pytest.fixture(scope="session")
def cles(tmp_path_factory) -> Cles:
    chemin = tmp_path_factory.mktemp("cles") / "jwt.pem"
    generer_cle_privee(chemin, bits=2048)
    return charger_cles(chemin, KID)


@pytest.fixture(scope="session")
def hache() -> str:
    return hacher(MOT_DE_PASSE)  # un seul calcul argon2 pour toute la session


def compte(hache_mdp: str | None, **kw) -> Compte:
    base = {
        "sub": "u-mkt-01", "login": "a.mkt", "nom": "Haddad", "prenom": "Amel",
        "poste": "RESP_CRM", "famille": "MKT", "mot_de_passe_hache": hache_mdp,
    }  # fmt: skip
    return Compte(**{**base, **kw})


@pytest.fixture
def horloge() -> Horloge:
    return Horloge()


@pytest.fixture
def journal() -> Journal:
    return Journal()


@pytest.fixture
def stockage(hache) -> StockageMemoire:
    s = StockageMemoire()
    s.creer_compte(compte(hache), datetime.now(UTC))
    s.creer_compte(
        compte(hache, sub="u-aud-01", login="d.aud", nom="Benali", prenom="Karim",
               poste="DPO", famille="AUD"), datetime.now(UTC),
    )  # fmt: skip
    s.creer_compte(
        compte(hache, sub="u-aud-02", login="r.aud", nom="Amrani", prenom="Sarah",
               poste="RSSI", famille="AUD"), datetime.now(UTC),
    )  # fmt: skip
    s.creer_compte(
        compte(hache, sub="u-prd-01", login="k.prd", nom="Saidi", prenom="Karim",
               poste="CDP_EPARGNE", famille="PRD", produit="epargne"), datetime.now(UTC),
    )  # fmt: skip
    return s


@pytest.fixture
def emetteur(cles) -> Emetteur:
    return Emetteur(cles, "sga-api", "sga")


@pytest.fixture
def service(stockage, emetteur, journal, horloge) -> AuthService:
    return AuthService(stockage, emetteur, journal, horloge=horloge)


@pytest.fixture
def verifier(cles) -> JwtVerifier:
    return JwtVerifier(OidcSettings("sga-api", "sga"), cles.fournisseur())


@pytest.fixture
def controleur(verifier, stockage, horloge) -> Controleur:
    return Controleur(verifier, stockage, {"DIR", "MKT", "PRD", "DAT", "AUD"}, horloge=horloge)


@pytest.fixture
def gestion(stockage, journal, horloge) -> GestionComptes:
    return GestionComptes(stockage, journal, horloge)


def fabriquer_jeton(cles: Cles, claims: dict, *, kid: str | None = KID, cle=None, alg="RS256"):
    """Jeton signé à la main, pour tester des jetons que l'émetteur n'émettrait jamais."""
    en_tete = {"kid": kid} if kid else {}
    return pyjwt.encode(claims, cle or cles.privee, algorithm=alg, headers=en_tete)


def claims_valides(emetteur: Emetteur, c: Compte, horloge: Horloge, **surcharge) -> dict:
    claims = emetteur.claims(c, horloge())
    claims.update(surcharge)
    return {k: v for k, v in claims.items() if v is not ...}


def autre_cle():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


__all__ = ["replace"]
