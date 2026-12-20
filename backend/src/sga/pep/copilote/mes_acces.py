"""« Mes accès » : ce que la matrice ouvre au profil, en clair. Aucune donnée client, pas de LLM.

Tout vient du PDP (matrice, catalogue, contexte sémantique) : rien n'est écrit à la main ici
hors des phrases d'explication.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sga.pdp.acces import Mode, Moteur, Principal
from sga.semantique.contexte import calculer_contexte
from sga.semantique.modele import ModeleSemantique

# Rang MLS du groupe -> mot affiché. Hors rang (l'identifiant) : le plus sensible.
SENSIBILITES = {1: "Faible", 2: "Moyenne", 3: "Restreinte", 4: "Sensible", None: "Sensible"}

EXPLICATIONS = {
    Mode.REFUSE: "Aucun accès.",
    Mode.AGREGE: "Totaux et moyennes seulement, sur au moins {k} clients.",
    Mode.GENERALISE: "Valeurs regroupées (tranches), sur au moins {k} clients.",
    Mode.PSEUDONYMISE: "Remplacé par un pseudonyme.",
    Mode.CLAIR: "Valeurs détaillées.",
    Mode.EXPORT_FINALISE: "Seulement dans un export de campagne validé par une seconde personne.",
}


def mes_acces(
    principal: Principal, moteur: Moteur, modele: ModeleSemantique, maintenant: datetime
) -> dict[str, Any]:
    matrice, catalogue = moteur.matrice, moteur.catalogue
    famille = matrice.familles[principal.famille]
    groupes = []
    for groupe in catalogue.groupes.values():
        regle = matrice.regle(principal.famille, groupe.nom)
        explication = EXPLICATIONS[regle.mode].format(k=matrice.k)
        if regle.portee == "produit_du_poste":
            explication += " Limité au produit de votre poste."
        groupes.append(
            {"groupe": groupe.nom, "libelle": groupe.libelle,
             "sensibilite": SENSIBILITES[groupe.rang], "mode": regle.mode.value,
             "export": regle.exportable, "portee": regle.portee, "explication": explication,
             "colonnes": [c.libelle for c in catalogue.du_groupe(groupe.nom)]}
        )  # fmt: skip
    contexte = calculer_contexte(modele, moteur, principal, maintenant)
    return {
        "famille": principal.famille,
        "famille_libelle": famille.libelle,
        "poste_libelle": matrice.postes[principal.poste].libelle,
        "produit": principal.produit,
        "habilitation": famille.habilitation,
        "finalites": sorted(famille.finalites),
        "k": matrice.k,
        "valid_until": principal.valid_until.isoformat() if principal.valid_until else None,
        "groupes": groupes,
        "indicateurs": [
            {"nom": nom, "libelle": modele.indicateurs[nom].libelle, "produits": list(produits)}
            for nom, produits in contexte.indicateurs.items()
        ],
        "dimensions": [
            {"nom": d.nom, "libelle": d.libelle}
            for d in modele.dimensions.values()
            if d.nom in contexte.dimensions
        ],
    }
