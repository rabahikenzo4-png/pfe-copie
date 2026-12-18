"""Encodage Z3 des règles du PDP par famille : preuves d'invariants et équivalence (rapport 8.4).

Z3 ne décide **pas** à l'exécution (ADR 0013) : il sert (1) à prouver, en CI et sur chaque matrice
candidate de l'optimiseur (P7), des propriétés de sécurité valables pour **toutes** les demandes
possibles (famille, produit du poste, agrégé ou non, export, finalité, taille de groupe, limite,
expiration, verdict d'inférence) ; (2) à décider une demande concrète, pour vérifier que cet
encodage et le moteur Python (`Moteur`) disent la même chose.

Preuve par l'absurde : chaque propriété est niée (« il existe une demande qui la viole et qui est
pourtant accordée »), puis soumise à Z3 ; `True` = insatisfiable = prouvée. On raisonne sur une
demande à **une seule colonne** : une demande à plusieurs colonnes n'est accordée que si chacune de
ses colonnes, prise seule, l'est (la taille de groupe exigée ne fait que croître avec les colonnes),
donc la preuve couvre aussi les demandes multi-colonnes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import z3

from sga.pdp.acces.matrice import CONTRAINTES_METIER, HABILITATION_MAX, PORTEE_TOUTES, Matrice
from sga.pdp.acces.modele import (
    FINALITE_EXPORT,
    Decision,
    Demande,
    FaitsColonne,
    FaitsGlobaux,
    Mode,
)
from sga.pdp.acces.moteur import Moteur
from sga.policy.catalogue import Catalogue
from sga.synthetic.domains import PRODUIT_CODES

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MICRO = timedelta(microseconds=1)
INDEX = {mode: i for i, mode in enumerate(Mode)}
MODES = list(Mode)
AUCUN_PRODUIT, AUTRE_PRODUIT = "aucun", "autre"
AUCUNE_FINALITE, FINALITE_INCONNUE = "aucune", "inconnue"


def _micros(moment: datetime) -> int:
    return (moment - _EPOCH) // _MICRO  # entier exact, pas de flottant


@dataclass(frozen=True)
class ColonneZ3:
    mode: z3.ArithRef  # mode effectif dans la demande
    rbac: z3.BoolRef
    export: z3.BoolRef
    agregat: z3.BoolRef
    portee: z3.BoolRef
    mls: z3.BoolRef
    rang: z3.ArithRef  # rang effectif exigé
    habilitation: z3.ArithRef

    def regles(self) -> z3.BoolRef:
        return z3.And(self.rbac, self.export, self.agregat, self.portee, self.mls)


class Encodage:
    """Variables symboliques de la demande et formules de chaque règle."""

    def __init__(self, matrice: Matrice, catalogue: Catalogue) -> None:
        self.matrice, self.catalogue = matrice, catalogue
        self.ctx = z3.Context()
        self.codes = list(matrice.familles)
        self.famille_sort, constantes = z3.EnumSort("Famille", self.codes, ctx=self.ctx)
        self.famille_const = dict(zip(self.codes, constantes, strict=True))
        produits = [AUCUN_PRODUIT, *PRODUIT_CODES, AUTRE_PRODUIT]
        self.produit_sort, constantes = z3.EnumSort("Produit", produits, ctx=self.ctx)
        self.produit_const = dict(zip(produits, constantes, strict=True))
        connues = sorted({f for fam in matrice.familles.values() for f in fam.finalites})
        self.finalites_connues = {*connues, FINALITE_EXPORT}
        finalites = [AUCUNE_FINALITE, *sorted(self.finalites_connues), FINALITE_INCONNUE]
        self.finalite_sort, constantes = z3.EnumSort("Finalite", finalites, ctx=self.ctx)
        self.finalite_const = dict(zip(finalites, constantes, strict=True))

        ctx = self.ctx
        self.famille = z3.Const("famille", self.famille_sort)
        self.produit = z3.Const("produit", self.produit_sort)
        self.finalite = z3.Const("finalite", self.finalite_sort)
        self.agrege, self.export = z3.Bool("agrege", ctx), z3.Bool("export", ctx)
        self.inference = z3.Bool("inference_ok", ctx)
        self.taille_connue, self.taille = z3.Bool("taille_connue", ctx), z3.Int("taille", ctx)
        self.limite_connue, self.limite = z3.Bool("limite_connue", ctx), z3.Int("limite", ctx)
        self.maintenant = z3.Int("maintenant", ctx)
        self.a_fin, self.fin = z3.Bool("a_fin", ctx), z3.Int("fin", ctx)
        self._colonnes = {c.nom: c for c in catalogue.colonnes}
        self._memo: dict[tuple, Any] = {}  # les formules ne dépendent que de la matrice

    def _memorise(self, cle: tuple, construire: Callable[[], Any]) -> Any:
        if cle not in self._memo:
            self._memo[cle] = construire()
        return self._memo[cle]

    # --- constructeurs -------------------------------------------------------------------------
    def entier(self, valeur: int) -> z3.ArithRef:
        return z3.IntVal(valeur, self.ctx)

    def booleen(self, valeur: bool) -> z3.BoolRef:
        return z3.BoolVal(valeur, self.ctx)

    def vrai(self) -> z3.BoolRef:
        return self.booleen(True)

    def faux(self) -> z3.BoolRef:
        return self.booleen(False)

    def _par_famille(self, valeur: Callable[[str], int | bool]) -> z3.ExprRef:
        """Valeur dépendant de la famille (symbolique) : cascade de If."""
        creer = self.booleen if isinstance(valeur(self.codes[0]), bool) else self.entier
        expression = creer(valeur(self.codes[-1]))
        for code in reversed(self.codes[:-1]):
            est_code = self.famille == self.famille_const[code]
            expression = z3.If(est_code, creer(valeur(code)), expression)
        return expression

    def est(self, *familles: str) -> z3.BoolRef:
        """La famille est l'une de celles-ci (faux si la liste est vide)."""
        return z3.Or(*[self.famille == self.famille_const[f] for f in familles], self.faux())

    # --- règles par colonne --------------------------------------------------------------------
    def colonne(self, nom: str) -> ColonneZ3:
        return self._memorise(("colonne", nom), lambda: self._colonne(nom))

    def _colonne(self, nom: str) -> ColonneZ3:
        col = self._colonnes[nom]
        rang = self.catalogue.groupes[col.groupe].rang
        regle = self.matrice.regle
        mode_base = self._par_famille(lambda f: INDEX[regle(f, col.groupe).mode])
        exportable = self._par_famille(lambda f: regle(f, col.groupe).exportable)
        par_produit = self._par_famille(lambda f: regle(f, col.groupe).portee != PORTEE_TOUTES)
        habilitation = self._par_famille(lambda f: self.matrice.familles[f].habilitation)
        en_export = z3.If(
            exportable, self.entier(INDEX[Mode.EXPORT_FINALISE]), self.entier(INDEX[Mode.REFUSE])
        )
        mode = z3.If(self.export, en_export, mode_base)
        if col.produit is None:
            dans_la_portee = self.booleen(False)
        else:
            dans_la_portee = self.produit == self.produit_const[col.produit]
        if rang is None:
            exige = self.entier(1)
        else:
            declasse = z3.Or(mode == INDEX[Mode.AGREGE], mode == INDEX[Mode.PSEUDONYMISE])
            exige = z3.If(declasse, self.entier(max(1, rang - 1)), self.entier(rang))
        return ColonneZ3(
            mode=mode,
            rbac=mode_base != INDEX[Mode.REFUSE],
            export=z3.If(self.export, exportable, mode_base != INDEX[Mode.EXPORT_FINALISE]),
            agregat=z3.Or(mode != INDEX[Mode.AGREGE], self.agrege),
            portee=z3.Or(z3.Not(par_produit), dans_la_portee),
            mls=habilitation >= exige,
            rang=exige,
            habilitation=habilitation,
        )

    # --- règles de la demande ------------------------------------------------------------------
    def ucon(self) -> z3.BoolRef:
        return z3.Not(z3.And(self.a_fin, self.maintenant > self.fin))

    def k_anonymat(self, noms: list[str]) -> z3.BoolRef:
        return self._memorise(("k", *noms), lambda: self._k_anonymat(noms))

    def _k_anonymat(self, noms: list[str]) -> z3.BoolRef:
        avec_k = z3.Or(
            *[
                z3.Or(m == INDEX[Mode.AGREGE], m == INDEX[Mode.GENERALISE])
                for m in (self.colonne(n).mode for n in noms)
            ]
        )
        assez_grand = z3.And(self.taille_connue, self.taille >= self.entier(self.matrice.k))
        return z3.Or(z3.Not(avec_k), assez_grand)

    def finalite_ok(self) -> z3.BoolRef:
        return self._memorise(("finalite",), self._finalite_ok)

    def _finalite_ok(self) -> z3.BoolRef:
        autorisee = z3.Or(
            *[
                z3.And(
                    self.finalite == self.finalite_const[f],
                    self._par_famille(lambda c, f=f: f in self.matrice.familles[c].finalites),
                )
                for f in self.finalites_connues
            ]
        )
        facultative = z3.Or(self.finalite == self.finalite_const[AUCUNE_FINALITE], autorisee)
        pour_export = z3.Or(
            z3.Not(self.export), self.finalite == self.finalite_const[FINALITE_EXPORT]
        )
        return z3.And(z3.If(self.agrege, facultative, autorisee), pour_export)

    def plafond_export(self) -> z3.BoolRef:
        borne = z3.And(
            self.limite_connue,
            self.limite >= 1,
            self.limite <= self.entier(self.matrice.plafond_export),
        )
        return z3.Or(z3.Not(self.export), borne)

    def export_non_agrege(self) -> z3.BoolRef:
        return z3.Not(z3.And(self.export, self.agrege))

    def permis(self, nom: str) -> z3.BoolRef:
        """Demande à la seule colonne `nom` accordée."""
        return self._memorise(("permis", nom), lambda: self._permis(nom))

    def _permis(self, nom: str) -> z3.BoolRef:
        return z3.And(
            self.colonne(nom).regles(), self.ucon(), self.inference, self.k_anonymat([nom]),
            self.finalite_ok(), self.plafond_export(), self.export_non_agrege(),
        )  # fmt: skip

    # --- entrées concrètes d'une demande -------------------------------------------------------
    def entrees(self, demande: Demande) -> list[z3.BoolRef]:
        p = demande.principal
        produit = AUCUN_PRODUIT if p.produit is None else (
            p.produit if p.produit in PRODUIT_CODES else AUTRE_PRODUIT
        )  # fmt: skip
        if demande.finalite is None:
            finalite = AUCUNE_FINALITE
        elif demande.finalite in self.finalites_connues:
            finalite = demande.finalite
        else:
            finalite = FINALITE_INCONNUE
        return [
            self.famille == self.famille_const[p.famille],
            self.produit == self.produit_const[produit],
            self.finalite == self.finalite_const[finalite],
            self.agrege == self.booleen(demande.agrege),
            self.export == self.booleen(demande.export),
            self.inference == self.booleen(demande.inference_ok),
            self.taille_connue == self.booleen(demande.taille_groupe is not None),
            self.taille == self.entier(demande.taille_groupe or 0),
            self.limite_connue == self.booleen(demande.limite is not None),
            self.limite == self.entier(demande.limite or 0),
            self.maintenant == self.entier(_micros(demande.maintenant)),
            self.a_fin == self.booleen(p.valid_until is not None),
            self.fin == self.entier(0 if p.valid_until is None else _micros(p.valid_until)),
        ]


class Prouveur:
    """Décide une demande concrète et prouve les invariants d'une matrice, par Z3."""

    def __init__(self, matrice: Matrice, catalogue: Catalogue) -> None:
        self.matrice, self.catalogue = matrice, catalogue
        self.moteur = Moteur(matrice, catalogue)
        self.enc = Encodage(matrice, catalogue)

    # --- décision concrète (équivalence avec le moteur Python) ----------------------------------
    def decider(self, demande: Demande) -> Decision:
        refus = self.moteur.refus_prealable(demande)
        if refus is not None:
            return refus
        enc = self.enc
        solveur = z3.Solver(ctx=enc.ctx)
        solveur.add(*enc.entrees(demande))
        assert solveur.check() == z3.sat  # noqa: S101 - les entrées concrètes sont toujours cohérentes
        modele = solveur.model()

        def vrai(expression: z3.BoolRef) -> bool:
            return z3.is_true(modele.eval(expression, model_completion=True))

        faits = []
        for nom in demande.colonnes:
            e = enc.colonne(nom)
            mode = MODES[modele.eval(e.mode, model_completion=True).as_long()]
            faits.append(FaitsColonne(mode, vrai(e.rbac), vrai(e.export), vrai(e.agregat),
                                      vrai(e.portee), vrai(e.mls)))  # fmt: skip
        globaux = FaitsGlobaux(
            ucon=vrai(enc.ucon()),
            inference=vrai(enc.inference),
            k_anonymat=vrai(enc.k_anonymat(list(demande.colonnes))),
            finalite=vrai(enc.finalite_ok()),
            plafond_export=vrai(enc.plafond_export()),
            export=vrai(enc.export_non_agrege()),
        )
        return self.moteur.assembler(demande, faits, globaux)

    # --- preuves ------------------------------------------------------------------------------
    def _prouvee(self, violation: z3.BoolRef) -> bool:
        solveur = z3.Solver(ctx=self.enc.ctx)
        solveur.add(violation)
        return solveur.check() == z3.unsat

    def invariants(self) -> dict[str, bool]:
        """Chaque entrée vaut `True` si la propriété est prouvée pour toutes les demandes."""
        return {nom: self._prouvee(v) for nom, v in self._violations().items()}

    def _violations(self) -> dict[str, z3.BoolRef]:
        """Pour chaque propriété, la formule de sa violation : une demande pourtant accordée."""
        e, m, c = self.enc, self.matrice, self.catalogue
        noms = [col.nom for col in c.colonnes]

        def mode(nom: str) -> z3.ArithRef:
            return e.colonne(nom).mode

        def accordee_avec(
            condition: Callable[[str], z3.BoolRef], colonnes: list[str]
        ) -> z3.BoolRef:
            return z3.Or(*[z3.And(e.permis(n), condition(n)) for n in colonnes], e.faux())

        def partout(condition: z3.BoolRef) -> z3.BoolRef:
            return accordee_avec(lambda _n: condition, noms)

        k_atteint = z3.And(e.taille_connue, e.taille >= e.entier(m.k))
        limite_valide = z3.And(
            e.limite_connue, e.limite >= 1, e.limite <= e.entier(m.plafond_export)
        )
        sans_donnee = [f for f, fam in m.familles.items() if fam.habilitation == 0]
        sans_export = [f for f, fam in m.familles.items() if fam.habilitation >= HABILITATION_MAX]
        par_produit = [col.nom for col in c.colonnes if col.produit and col.groupe != "PRODUITS"]

        def avec_k(nom: str) -> z3.BoolRef:
            return z3.Or(mode(nom) == INDEX[Mode.AGREGE], mode(nom) == INDEX[Mode.GENERALISE])

        def prd_hors_produit(nom: str) -> z3.BoolRef:
            """Un poste PRD obtient le score d'un produit qui n'est pas le sien."""
            produit = c.colonne(nom).produit
            assert produit is not None  # noqa: S101 - filtré par `par_produit`
            return z3.And(e.est("PRD"), e.produit != e.produit_const[produit])

        sans_montants = [
            z3.And(e.est(f), accordee_avec(lambda _n: e.vrai(), [x.nom for x in c.du_groupe(g)]))
            for (f, g) in CONTRAINTES_METIER
        ]
        identifiants = [x.nom for x in c.du_groupe("IDENTIFIANT")]
        return {
            "habilitation_0_aucun_acces": z3.And(e.est(*sans_donnee), partout(e.vrai())),
            "identifiant_jamais_en_clair": accordee_avec(
                lambda n: mode(n) == INDEX[Mode.CLAIR], identifiants
            ),
            "expiration_bloque_tout": z3.And(z3.Not(e.ucon()), partout(e.vrai())),
            "inference_bloque_tout": z3.And(z3.Not(e.inference), partout(e.vrai())),
            "k_anonymat_bloque_agregats_et_generalises": accordee_avec(
                lambda n: z3.And(avec_k(n), z3.Not(k_atteint)), noms
            ),
            "agregat_jamais_hors_requete_agregee": accordee_avec(
                lambda n: z3.And(mode(n) == INDEX[Mode.AGREGE], z3.Not(e.agrege)), noms
            ),
            "nominatif_exige_une_finalite": partout(
                z3.And(z3.Not(e.agrege), e.finalite == e.finalite_const[AUCUNE_FINALITE])
            ),
            "export_exige_la_finalite_campagne": partout(
                z3.And(e.export, e.finalite != e.finalite_const[FINALITE_EXPORT])
            ),
            "export_plafonne": partout(z3.And(e.export, z3.Not(limite_valide))),
            "export_jamais_dans_le_chat": accordee_avec(
                lambda n: z3.And(mode(n) == INDEX[Mode.EXPORT_FINALISE], z3.Not(e.export)), noms
            ),
            "export_n_est_pas_agrege": partout(z3.And(e.export, e.agrege)),
            "habilitation_maximale_sans_export": z3.And(e.est(*sans_export), partout(e.export)),
            "mls_jamais_au_dessus_de_l_habilitation": accordee_avec(
                lambda n: e.colonne(n).rang > e.colonne(n).habilitation, noms
            ),
            "score_par_produit_limite_au_produit_du_poste": accordee_avec(
                prd_hors_produit, par_produit
            ),
            "exigence_metier_sans_montants": z3.Or(*sans_montants, e.faux()),
        }


def prouver_invariants(matrice: Matrice, catalogue: Catalogue) -> dict[str, bool]:
    """Raccourci pour l'optimiseur (P7) : une matrice candidate n'est proposée que si tout passe."""
    return Prouveur(matrice, catalogue).invariants()
