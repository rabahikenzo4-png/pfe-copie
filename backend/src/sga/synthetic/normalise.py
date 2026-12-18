"""Jeu normalisé (schéma `core`, refonte v2) dérivé du jeu synthétique historique.

`generate()` reste inchangé (son hash est stable, l'ancien schéma continue de le charger jusqu'à la
phase P6) ; le format long en est dérivé de façon **déterministe**. Deux informations n'existent pas
dans l'ancien jeu et viennent d'un second générateur aléatoire, indépendant du premier :
  - la wilaya du client, qui diffère de celle de son agence pour une part des clients (Q3) ;
  - la date de souscription des produits.
Identifiants : `id_client` = rang du radical (les radicaux sont triés), de 1 à n.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

from sga.synthetic import SEED
from sga.synthetic.domains import (
    MODELES_SCORE,
    PART_WILAYA_DIFFERENTE,
    PRODUIT_CODES,
    PROFILS,
    SEGMENTS,
    WILAYAS,
)
from sga.synthetic.generate import N_MOIS, REF_DATE, Dataset, copy_rows

# Produit (ref.produit) -> colonne booléenne de l'ancien jeu.
PRODUIT_COLONNE = {
    "cheque_115": "cpt_cheque_dinars_115", "devise_122": "cpt_devise_122", "ccp_128": "cpt_ccp_128",
    "pack": "pack", "epargne": "top_epargne", "carte": "top_carte", "appli": "appli",
    "ppi": "top_credit_ppi", "ppo": "top_credit_ppo", "moto": "credit_moto",
    "location": "credit_location",
}  # fmt: skip
# Modèle de score (ref.modele_score) -> colonne numérique de l'ancien jeu.
SCORE_COLONNE = {
    "attrition": "score_attrition",
    **{code: f"score_appetence_{produit}" for code, _, _, produit in MODELES_SCORE if produit},
}
# Ordre de chargement (clés étrangères) et nom de table de chaque jeu de colonnes.
TABLES = {
    "identite": "core.client_identite",
    "client": "core.client",
    "client_produit": "core.client_produit",
    "client_score": "core.client_score",
    "mouvement": "core.mouvement_mensuel",
}
assert set(PRODUIT_COLONNE) == set(PRODUIT_CODES)


@dataclass(frozen=True)
class DatasetNormalise:
    identite: dict[str, np.ndarray]
    client: dict[str, np.ndarray]
    client_produit: dict[str, np.ndarray]
    client_score: dict[str, np.ndarray]
    mouvement: dict[str, np.ndarray]

    def tables(self) -> dict[str, dict[str, np.ndarray]]:
        return {TABLES[nom]: getattr(self, nom) for nom in TABLES}


def _codes(valeurs: np.ndarray, ordre: list[str]) -> np.ndarray:
    index = {nom: i for i, nom in enumerate(ordre, start=1)}
    return np.fromiter((index[v] for v in valeurs.tolist()), dtype=np.int16, count=len(valeurs))


def normaliser(ds: Dataset, seed: int = SEED) -> DatasetNormalise:
    c = ds.clients
    n = len(c["radical"])
    assert (c["radical"][:-1] < c["radical"][1:]).all(), "radicaux supposés triés"
    rng = np.random.default_rng([seed, 1])  # indépendant du générateur de `generate()`
    id_client = np.arange(1, n + 1, dtype=np.int64)

    # Wilaya du client (Q3) : celle de l'agence, sauf pour une part des clients.
    wilaya_agence = _codes(c["wilaya"], WILAYAS)
    autre = rng.random(n) < PART_WILAYA_DIFFERENTE
    tirage = rng.integers(1, len(WILAYAS) + 1, n).astype(np.int16)
    code_wilaya = np.where(autre & (tirage != wilaya_agence), tirage, wilaya_agence)

    identite = {"id_client": id_client, "radical": c["radical"]}
    client = {
        "id_client": id_client,
        "age": c["age"],
        "date_entree_relation": c["date_entree_relation"],
        "id_categorie": _codes(c["libelle_profil_sga"], PROFILS),
        "id_segment": _codes(c["libelle_segment"], SEGMENTS),
        "code_agence": c["code_agence"],
        "code_wilaya": code_wilaya.astype(np.int16),
        "top_client_actif": c["top_client_actif"].astype(bool),
        "top_csm": c["top_csm"].astype(bool),
        "top_engagement": c["top_engagement"].astype(bool),
    }

    # Produits détenus : une ligne par (client, produit), triées par clé primaire.
    ids = np.concatenate([id_client[c[col] == 1] for col in PRODUIT_COLONNE.values()])
    codes = np.concatenate(
        [np.full(int((c[col] == 1).sum()), code) for code, col in PRODUIT_COLONNE.items()]
    )
    ordre = np.lexsort((codes, ids))
    ids, codes = ids[ordre], codes[ordre]
    jours = (REF_DATE - c["date_entree_relation"][ids - 1]).astype(np.int64)
    souscription = c["date_entree_relation"][ids - 1] + np.floor(
        rng.random(len(ids)) * (jours + 1)
    ).astype(np.int64).astype("timedelta64[D]")
    client_produit = {"id_client": ids, "code_produit": codes, "date_souscription": souscription}

    # Scores : un instantané daté de la date de référence, une ligne par (client, modèle).
    ids = np.concatenate([id_client] * len(SCORE_COLONNE))
    codes = np.concatenate([np.full(n, code) for code in SCORE_COLONNE])
    valeurs = np.concatenate([c[col] for col in SCORE_COLONNE.values()])
    ordre = np.lexsort((codes, ids))
    client_score = {
        "id_client": ids[ordre],
        "code_modele": codes[ordre],
        "date_calcul": np.full(len(ids), REF_DATE, dtype="datetime64[D]"),
        "valeur": valeurs[ordre],
    }

    # Mouvements : mois 1 à 12 de l'année de référence (premier jour du mois).
    f = ds.flux
    assert (f["radical"] == np.repeat(c["radical"], N_MOIS)).all()
    premier = REF_DATE.astype("datetime64[Y]").astype("datetime64[M]")
    mouvement = {
        "id_client": np.repeat(id_client, N_MOIS),
        "mois": (premier + (f["mois"].astype(np.int64) - 1)).astype("datetime64[D]"),
        "debit_montant": f["debit"],
        "debit_freq": f["freq_debit"].astype(np.int32),
        "credit_montant": f["credit"],
        "credit_freq": f["freq_credit"].astype(np.int32),
    }
    return DatasetNormalise(identite, client, client_produit, client_score, mouvement)


def normalise_hash(ds: DatasetNormalise) -> str:
    """SHA-256 canonique du jeu normalisé (noms de table, de colonne et contenu)."""
    h = hashlib.sha256()
    for table, data in ds.tables().items():
        h.update(table.encode())
        for name, arr in data.items():
            h.update(name.encode())
            if arr.dtype.kind == "U":
                h.update("\x1f".join(arr.tolist()).encode())
            else:
                h.update(np.ascontiguousarray(arr).tobytes())
    return h.hexdigest()


def load_normalise(ds: DatasetNormalise, dsn: str, truncate: bool = False) -> bool:
    """Charge `core.*`, rafraîchit `copilot.client_360` et `securite.client_index`.

    Retourne False si la base est déjà peuplée.
    """
    import psycopg

    with psycopg.connect(dsn) as conn:
        try:
            with conn.cursor() as cur:
                if truncate:
                    cur.execute("TRUNCATE " + ", ".join(reversed(list(TABLES.values()))))
                for table, data in ds.tables().items():
                    copy_rows(cur, table, data)
        except psycopg.errors.UniqueViolation:
            conn.rollback()
            loaded = False
        else:
            loaded = True
        conn.execute("SELECT copilot.rafraichir_client_360()")
        conn.execute("SELECT securite.rafraichir_client_index()")  # rangs anti-inférence (P4)
    return loaded
