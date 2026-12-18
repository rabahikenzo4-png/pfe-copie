"""Générateur synthétique déterministe (seed=42) et chargement PostgreSQL.

Usage : python -m sga.synthetic.generate --seed 42 --n 50000 [--dry-run] [--truncate]
Le DSN du chargeur se lit dans `--dsn` ou la variable `SGA_LOADER_DSN`.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from dataclasses import dataclass

import numpy as np

from sga.synthetic import SEED
from sga.synthetic.columns import DIM_NAMES, DIM_TABLE, FLUX_TABLE, FLUX_TABLE_COLUMNS
from sga.synthetic.domains import (
    AGE_MAX,
    AGE_MIN,
    AGENCE_CODES,
    AGENCE_WILAYAS,
    PROFILS,
    SEGMENTS,
    SEGMENTS_P,
)

N_CLIENTS = 50_000
N_MOIS = 12
REF_DATE = np.datetime64("2025-12-31")

_AGENCE_CODES = np.array(AGENCE_CODES)
_AGENCE_WILAYAS = np.array(AGENCE_WILAYAS)


@dataclass(frozen=True)
class Dataset:
    clients: dict[str, np.ndarray]  # dim_clients (27 colonnes)
    flux: dict[str, np.ndarray]  # fact_flux_mensuels (format long, n * 12 lignes)


def _bern(rng: np.random.Generator, p, n: int) -> np.ndarray:
    return (rng.random(n) < p).astype(np.int16)


def _score(rng: np.random.Generator, owner: np.ndarray, not_owner, owner_ab) -> np.ndarray:
    a = np.where(owner == 1, owner_ab[0], not_owner[0])
    b = np.where(owner == 1, owner_ab[1], not_owner[1])
    return np.round(rng.beta(a, b), 4)


def generate(n: int = N_CLIENTS, seed: int = SEED) -> Dataset:
    rng = np.random.default_rng(seed)

    # --- Identification & profil ---
    radical = np.sort(10_000_000 + rng.choice(90_000_000, size=n, replace=False))
    age = np.clip(np.rint(rng.normal(42, 13, n)), AGE_MIN, AGE_MAX).astype(np.int16)
    tenure_max = np.minimum(age - AGE_MIN, 25) * 365 + 1
    tenure = np.floor(rng.random(n) * tenure_max).astype(np.int64)
    date_entree = REF_DATE - tenure.astype("timedelta64[D]")

    agence_idx = rng.integers(0, len(_AGENCE_CODES), n)
    u = rng.random(n)
    mid = np.where(u < 0.40, "Famille", np.where(u < 0.65, "Cadre supérieur", "Professionnel"))
    profil = np.where(
        age >= 62,
        np.where(u < 0.8, "Retraité", "Famille"),
        np.where(age < 30, np.where(u < 0.75, "Jeune actif", "Professionnel"), mid),
    )
    segment = rng.choice(SEGMENTS, size=n, p=SEGMENTS_P)
    assert set(profil.tolist()) <= set(PROFILS)

    actif = _bern(rng, 0.8, n)
    attrition = np.round(rng.beta(np.where(actif == 1, 2, 5), np.where(actif == 1, 6, 3)), 4)

    # --- Équipement ---
    cheque = _bern(rng, 0.90, n)
    devise = _bern(rng, 0.12, n)
    ccp = _bern(rng, 0.35, n)
    epargne = _bern(rng, 0.25, n)
    carte = _bern(rng, 0.55, n)
    pack = _bern(rng, 0.30, n) * cheque
    appli = _bern(rng, np.clip(0.8 - (age - AGE_MIN) / 100, 0.1, 0.9), n)
    sc_epargne = _score(rng, epargne, (4, 2), (2, 5))
    sc_carte = _score(rng, carte, (4, 2), (2, 5))
    sc_appli = _score(rng, appli, (4, 2), (2, 5))

    # --- Crédits ---
    ppi, ppo = _bern(rng, 0.04, n), _bern(rng, 0.12, n)
    moto, location = _bern(rng, 0.03, n), _bern(rng, 0.03, n)
    engagement = np.maximum.reduce([ppi, ppo, moto, location])
    sc_ppi = _score(rng, ppi, (2, 3), (2, 6))
    sc_ppo = _score(rng, ppo, (2, 3), (2, 6))

    # --- Flux mensuels (format long, 12 mois) ---
    level = rng.normal(0, 0.6, n)[:, None]
    p_deb = np.where(actif == 1, 0.92, 0.08)[:, None]
    p_cre = np.where(actif == 1, 0.85, 0.06)[:, None]
    has_deb = rng.random((n, N_MOIS)) < p_deb
    has_cre = rng.random((n, N_MOIS)) < p_cre
    debit = np.round(np.exp(np.log(40_000) + level + rng.normal(0, 0.8, (n, N_MOIS))) * has_deb, 2)
    credit = np.round(np.exp(np.log(55_000) + level + rng.normal(0, 0.8, (n, N_MOIS))) * has_cre, 2)
    freq_deb = np.where(has_deb, 1 + rng.poisson(5, (n, N_MOIS)), 0).astype(np.int16)
    freq_cre = np.where(has_cre, 1 + rng.poisson(3, (n, N_MOIS)), 0).astype(np.int16)
    csm = (~(has_deb[:, :3].any(axis=1) | has_cre[:, :3].any(axis=1))).astype(np.int16)

    rad_str = radical.astype("U8")
    clients = {
        "radical": rad_str,
        "date_entree_relation": date_entree.astype("datetime64[D]"),
        "age": age,
        "libelle_profil_sga": profil.astype("U"),
        "wilaya": _AGENCE_WILAYAS[agence_idx],
        "code_agence": _AGENCE_CODES[agence_idx],
        "libelle_segment": segment.astype("U"),
        "top_client_actif": actif,
        "score_attrition": attrition,
        "top_csm": csm,
        "cpt_cheque_dinars_115": cheque,
        "cpt_devise_122": devise,
        "cpt_ccp_128": ccp,
        "top_epargne": epargne,
        "score_appetence_epargne": sc_epargne,
        "top_carte": carte,
        "score_appetence_carte": sc_carte,
        "pack": pack,
        "appli": appli,
        "score_appetence_appli": sc_appli,
        "top_engagement": engagement,
        "top_credit_ppi": ppi,
        "score_appetence_ppi": sc_ppi,
        "top_credit_ppo": ppo,
        "score_appetence_ppo": sc_ppo,
        "credit_moto": moto,
        "credit_location": location,
    }
    assert list(clients) == DIM_NAMES

    flux = {
        "radical": np.repeat(rad_str, N_MOIS),
        "mois": np.tile(np.arange(1, N_MOIS + 1, dtype=np.int16), n),
        "debit": debit.ravel(),
        "freq_debit": freq_deb.ravel(),
        "credit": credit.ravel(),
        "freq_credit": freq_cre.ravel(),
    }
    assert list(flux) == FLUX_TABLE_COLUMNS
    return Dataset(clients, flux)


def dataset_hash(ds: Dataset) -> str:
    """SHA-256 canonique (noms de colonnes + contenu), pour la reproductibilité."""
    h = hashlib.sha256()
    for table in (ds.clients, ds.flux):
        for name, arr in table.items():
            h.update(name.encode())
            if arr.dtype.kind == "U":
                h.update("\x1f".join(arr.tolist()).encode())
            else:
                h.update(np.ascontiguousarray(arr).tobytes())
    return h.hexdigest()


def copy_rows(cur, table: str, data: dict[str, np.ndarray]) -> None:
    cols = list(data)
    rows = zip(*(data[c].tolist() for c in cols), strict=True)
    with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def load(ds: Dataset, dsn: str, truncate: bool = False) -> bool:
    """Charge PostgreSQL. Retourne False si la base est déjà peuplée."""
    import psycopg

    with psycopg.connect(dsn) as conn:
        try:
            with conn.cursor() as cur:
                if truncate:
                    cur.execute(f"TRUNCATE {FLUX_TABLE}, {DIM_TABLE}")
                copy_rows(cur, DIM_TABLE, ds.clients)
                copy_rows(cur, FLUX_TABLE, ds.flux)
        except psycopg.errors.UniqueViolation:
            conn.rollback()
            loaded = False
        else:
            loaded = True
        # Index dense des clients (anti-inférence, ADR 0010) : idempotent, appelé dans les deux cas.
        conn.execute("SELECT refresh_client_index()")
    return loaded


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sga.synthetic.generate")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--n", type=int, default=N_CLIENTS)
    ap.add_argument("--dsn", default=os.environ.get("SGA_LOADER_DSN"))
    ap.add_argument("--dry-run", action="store_true", help="génère et affiche le hash, sans DB")
    ap.add_argument("--truncate", action="store_true", help="vide les tables avant chargement")
    ap.add_argument(
        "--schema", choices=["ancien", "normalise", "tous"], default="tous",
        help="schéma à charger : l'ancien (jusqu'à P6), le normalisé (core) ou les deux",
    )  # fmt: skip
    args = ap.parse_args(argv)
    from sga.synthetic.normalise import load_normalise, normalise_hash, normaliser

    ds = generate(args.n, args.seed)
    ds_n = normaliser(ds, args.seed)
    print(f"seed={args.seed} clients={args.n} flux={args.n * N_MOIS} sha256={dataset_hash(ds)}")
    print(f"normalisé sha256={normalise_hash(ds_n)}")
    if args.dry_run:
        return 0
    if not args.dsn:
        print("DSN manquant : --dsn ou SGA_LOADER_DSN", file=sys.stderr)
        return 2
    for schema, charger, jeu in (
        ("ancien", load, ds), ("normalise", load_normalise, ds_n)
    ):  # fmt: skip
        if args.schema not in (schema, "tous"):
            continue
        if charger(jeu, args.dsn, args.truncate):
            print(f"chargement terminé ({schema})")
        else:
            print(f"base déjà peuplée ({schema} ; utiliser --truncate pour recharger)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
