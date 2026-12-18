"""Magasin PostgreSQL du schéma `iam` (rôle `sga_auth`). Même contrat que `StockageMemoire`.

Les connexions viennent du pool partagé (`sga.connexions`, P4). Les contraintes SoD du
schéma (`CHECK revoque_par <> sub`, `CHECK revu_par <> sub_revu`) deviennent des `ValueError`,
comme dans la version en mémoire. Exercé par les tests d'intégration, avec la même suite.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime, timedelta

import psycopg

from sga.auth.modele import Compte, Revue
from sga.connexions import connexion
from sga.pdp.acces.matrice import Poste

_COLONNES = (
    "sub, login, nom, prenom, poste, famille, produit, valid_until, mot_de_passe_hache, actif, "
    "desactive_par, motif_desactivation, echecs_connexion, verrouille_jusqua, "
    "derniere_connexion, version_source"
)


class StockagePg:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _connexion(self) -> AbstractContextManager[psycopg.Connection]:
        return connexion(self.dsn)

    # --- lecture ---------------------------------------------------------------------------------
    def compte(self, sub: str) -> Compte | None:
        with self._connexion() as c:
            ligne = c.execute(
                f"SELECT {_COLONNES} FROM iam.utilisateurs WHERE sub = %s", (sub,)
            ).fetchone()
        return Compte(*ligne) if ligne else None

    def compte_par_login(self, login: str) -> Compte | None:
        with self._connexion() as c:
            ligne = c.execute(
                f"SELECT {_COLONNES} FROM iam.utilisateurs WHERE login = %s", (login,)
            ).fetchone()
        return Compte(*ligne) if ligne else None

    def comptes(self) -> list[Compte]:
        with self._connexion() as c:
            lignes = c.execute(f"SELECT {_COLONNES} FROM iam.utilisateurs ORDER BY sub").fetchall()
        return [Compte(*ligne) for ligne in lignes]

    def revoque_avant(self, sub: str) -> int | None:
        with self._connexion() as c:
            ligne = c.execute(
                "SELECT floor(extract(epoch FROM revoked_before))::bigint "
                "FROM iam.revocation WHERE sub = %s",
                (sub,),
            ).fetchone()
        return None if ligne is None else int(ligne[0])

    # --- connexion -------------------------------------------------------------------------------
    def echec_connexion(
        self, sub: str, maintenant: datetime, max_echecs: int, duree_verrou_s: int
    ) -> bool:
        fin = maintenant + timedelta(seconds=duree_verrou_s)
        with self._connexion() as c:
            ligne = c.execute(
                "UPDATE iam.utilisateurs SET "
                "  echecs_connexion = CASE WHEN echecs_connexion + 1 >= %(max)s "
                "                          THEN 0 ELSE echecs_connexion + 1 END, "
                "  verrouille_jusqua = CASE WHEN echecs_connexion + 1 >= %(max)s "
                "                           THEN %(fin)s ELSE verrouille_jusqua END "
                "WHERE sub = %(sub)s RETURNING echecs_connexion = 0",
                {"max": max_echecs, "fin": fin, "sub": sub},
            ).fetchone()
        return bool(ligne[0])

    def succes_connexion(self, sub: str, maintenant: datetime) -> None:
        with self._connexion() as c:
            c.execute(
                "UPDATE iam.utilisateurs SET echecs_connexion = 0, verrouille_jusqua = NULL, "
                "derniere_connexion = %s WHERE sub = %s",
                (maintenant, sub),
            )

    # --- sessions --------------------------------------------------------------------------------
    def creer_session(
        self, sub: str, hache: bytes, cree_le: datetime, expire_le: datetime
    ) -> None:
        with self._connexion() as c:
            c.execute("DELETE FROM iam.session WHERE expire_le <= %s", (cree_le,))
            c.execute(
                "INSERT INTO iam.session (hache, sub, cree_le, expire_le) VALUES (%s, %s, %s, %s)",
                (hache, sub, cree_le, expire_le),
            )

    def consommer_session(self, hache: bytes, maintenant: datetime) -> str | None:
        with self._connexion() as c:  # suppression atomique : un jeton ne sert qu'une fois
            ligne = c.execute(
                "DELETE FROM iam.session WHERE hache = %s RETURNING sub, expire_le", (hache,)
            ).fetchone()
        if ligne is None or ligne[1] <= maintenant:
            return None
        return ligne[0]

    def supprimer_sessions(self, sub: str) -> int:
        with self._connexion() as c:
            return c.execute("DELETE FROM iam.session WHERE sub = %s", (sub,)).rowcount

    # --- révocation ------------------------------------------------------------------------------
    @staticmethod
    def _marquer_revocation(c: psycopg.Connection, sub: str, motif: str, par: str, quand) -> None:
        c.execute(
            "INSERT INTO iam.revocation (sub, revoked_before, motif, revoque_par) "
            "VALUES (%(sub)s, %(quand)s, %(motif)s, %(par)s) "
            "ON CONFLICT (sub) DO UPDATE SET "
            "  revoked_before = GREATEST(iam.revocation.revoked_before, EXCLUDED.revoked_before), "
            "  motif = EXCLUDED.motif, revoque_par = EXCLUDED.revoque_par",
            {"sub": sub, "quand": quand, "motif": motif, "par": par},
        )
        c.execute("DELETE FROM iam.session WHERE sub = %s", (sub,))

    def revoquer(
        self, sub: str, motif: str, par: str, maintenant: datetime, desactiver: bool
    ) -> None:
        try:
            with self._connexion() as c:
                self._marquer_revocation(c, sub, motif, par, maintenant)
                if desactiver:
                    self._desactiver(c, sub, par, motif)
        except psycopg.errors.CheckViolation as exc:
            raise ValueError("personne ne se révoque soi-même (SoD S1)") from exc

    # --- revue des accès -------------------------------------------------------------------------
    def enregistrer_revue(self, revue: Revue) -> None:
        try:
            with self._connexion() as c:
                c.execute(
                    "INSERT INTO iam.revue_acces "
                    "(campagne, sub_revu, decision, commentaire, revu_par, revu_le) "
                    "VALUES (%s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (campagne, sub_revu) DO UPDATE SET decision = EXCLUDED.decision, "
                    "  commentaire = EXCLUDED.commentaire, revu_par = EXCLUDED.revu_par, "
                    "  revu_le = EXCLUDED.revu_le",
                    (revue.campagne, revue.sub_revu, revue.decision, revue.commentaire,
                     revue.revu_par, revue.revu_le),
                )  # fmt: skip
        except psycopg.errors.CheckViolation as exc:
            raise ValueError("personne ne révise son propre compte (SoD S1)") from exc

    def revues(self, campagne: str) -> list[Revue]:
        with self._connexion() as c:
            lignes = c.execute(
                "SELECT campagne, sub_revu, decision, commentaire, revu_par, revu_le "
                "FROM iam.revue_acces WHERE campagne = %s ORDER BY sub_revu",
                (campagne,),
            ).fetchall()
        return [Revue(*ligne) for ligne in lignes]

    # --- administration --------------------------------------------------------------------------
    def postes(self) -> list[Poste]:
        with self._connexion() as c:
            lignes = c.execute(
                "SELECT code, libelle, famille, produit FROM iam.poste ORDER BY code"
            ).fetchall()
        return [Poste(*ligne) for ligne in lignes]

    def enregistrer_postes(self, postes: list[Poste]) -> None:
        with self._connexion() as c:
            for p in postes:
                c.execute(
                    "INSERT INTO iam.poste (code, libelle, famille, produit) "
                    "VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (code) DO UPDATE SET libelle = EXCLUDED.libelle, "
                    "  famille = EXCLUDED.famille, produit = EXCLUDED.produit",
                    (p.code, p.libelle, p.famille, p.produit),
                )
            c.execute(  # un poste retiré de la matrice disparaît, sauf si un compte le porte encore
                "DELETE FROM iam.poste p WHERE p.code <> ALL(%s) "
                "AND NOT EXISTS (SELECT 1 FROM iam.utilisateurs u WHERE u.poste = p.code)",
                ([p.code for p in postes],),
            )

    def creer_compte(self, compte: Compte, maintenant: datetime) -> None:
        try:
            with self._connexion() as c:
                c.execute(
                    "INSERT INTO iam.utilisateurs (sub, login, nom, prenom, poste, famille, "
                    "produit, valid_until, version_source, synchro_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (compte.sub, compte.login, compte.nom, compte.prenom, compte.poste,
                     compte.famille, compte.produit, compte.valid_until, compte.version_source,
                     maintenant),
                )  # fmt: skip
        except psycopg.errors.UniqueViolation as exc:
            raise ValueError("sub ou login déjà utilisé") from exc

    def mettre_a_jour_compte(self, compte: Compte, maintenant: datetime) -> None:
        with self._connexion() as c:
            c.execute(
                "UPDATE iam.utilisateurs SET login = %s, nom = %s, prenom = %s, poste = %s, "
                "famille = %s, produit = %s, valid_until = %s, version_source = %s, "
                "synchro_at = %s WHERE sub = %s",
                (compte.login, compte.nom, compte.prenom, compte.poste, compte.famille,
                 compte.produit, compte.valid_until, compte.version_source, maintenant, compte.sub),
            )  # fmt: skip

    @staticmethod
    def _desactiver(c: psycopg.Connection, sub: str, par: str, motif: str) -> None:
        c.execute(
            "UPDATE iam.utilisateurs SET actif = false, desactive_par = %s, "
            "motif_desactivation = %s WHERE sub = %s",
            (par, motif, sub),
        )

    def desactiver(self, sub: str, par: str, motif: str, maintenant: datetime) -> None:
        with self._connexion() as c:
            self._desactiver(c, sub, par, motif)

    def reactiver(self, sub: str) -> None:
        with self._connexion() as c:
            c.execute(
                "UPDATE iam.utilisateurs SET actif = true, desactive_par = NULL, "
                "motif_desactivation = NULL WHERE sub = %s",
                (sub,),
            )

    def definir_mot_de_passe(self, sub: str, hache: str, maintenant: datetime) -> None:
        with self._connexion() as c:
            c.execute(
                "UPDATE iam.utilisateurs SET mot_de_passe_hache = %s, echecs_connexion = 0, "
                "verrouille_jusqua = NULL WHERE sub = %s",
                (hache, sub),
            )
            self._marquer_revocation(c, sub, "mot_de_passe", "systeme", maintenant)
