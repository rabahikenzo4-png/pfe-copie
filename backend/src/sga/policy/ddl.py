"""Génère les scripts SQL du schéma normalisé depuis le catalogue et les référentiels.

    python -m sga.policy.ddl          # écrit 10_ref_donnees.sql et 11_client_360.sql

- `10_ref_donnees.sql` : contenu des tables `ref.*`, depuis `sga.synthetic.domains` ;
- `11_client_360.sql`  : vue matérialisée `copilot.client_360` depuis `policy/catalogue.yaml`.
Plus aucun nombre de colonnes n'est écrit en dur (incohérence I3) : ajouter une colonne au
catalogue suffit, un test vérifie que les fichiers commités sont à jour.
"""

from __future__ import annotations

from sga.policy.catalogue import RACINE, Catalogue, Colonne, charger_catalogue
from sga.synthetic.domains import (
    AGENCE_CODES,
    AGENCE_WILAYAS,
    MODELES_SCORE,
    PRODUITS,
    PROFILS,
    SEGMENTS,
    WILAYAS,
)

INIT = RACINE / "infra" / "postgres" / "init"
REF_SQL = INIT / "10_ref_donnees.sql"
VUE_SQL = INIT / "11_client_360.sql"
ENTETE = "-- GÉNÉRÉ par `python -m sga.policy.ddl` : ne pas éditer."


def _q(valeur: str | None) -> str:
    return "NULL" if valeur is None else "'" + valeur.replace("'", "''") + "'"


def _insert(table: str, colonnes: str, lignes: list[str]) -> str:
    return f"INSERT INTO {table} ({colonnes}) VALUES\n" + ",\n".join(lignes) + ";\n"


def ref_donnees_sql() -> str:
    code_wilaya = {nom: i for i, nom in enumerate(WILAYAS, start=1)}
    blocs = [
        f"{ENTETE}\n-- Source : sga.synthetic.domains (référentiels fictifs, rapport v2, 5.2).\n",
        _insert("ref.wilaya", "code_wilaya, libelle",
                [f"  ({i}, {_q(n)})" for n, i in code_wilaya.items()]),
        _insert("ref.agence", "code_agence, libelle, code_wilaya",
                [f"  ({_q(c)}, {_q(f'Agence {c} ({w})')}, {code_wilaya[w]})"
                 for c, w in zip(AGENCE_CODES, AGENCE_WILAYAS, strict=True)]),
        _insert("ref.segment", "id_segment, libelle",
                [f"  ({i}, {_q(n)})" for i, n in enumerate(SEGMENTS, start=1)]),
        _insert("ref.categorie_client", "id_categorie, libelle",
                [f"  ({i}, {_q(n)})" for i, n in enumerate(PROFILS, start=1)]),
        _insert("ref.produit", "code_produit, libelle, famille_produit",
                [f"  ({_q(c)}, {_q(lib)}, {_q(fam)})" for c, lib, fam in PRODUITS]),
        _insert("ref.modele_score", "code_modele, libelle, type, code_produit",
                [f"  ({_q(c)}, {_q(lib)}, {_q(t)}, {_q(p)})" for c, lib, t, p in MODELES_SCORE]),
    ]  # fmt: skip
    return "\n".join(blocs)


# --- Vue matérialisée ----------------------------------------------------------------------------
_EXPR_REF = {
    "ref.wilaya": "w.libelle",
    "ref.segment": "seg.libelle",
    "ref.categorie_client": "cat.libelle",
}
_DERIVEES = {
    "tranche_age": "((c.age / 10) * 10)::text || '-' || ((c.age / 10) * 10 + 9)::text",
    "annee_entree": "EXTRACT(YEAR FROM c.date_entree_relation)::smallint",
}


def _modele(c: Colonne) -> str:
    return "attrition" if c.groupe == "SCORE_ATTRITION" else f"app_{c.produit}"


def _selection(c: Colonne) -> list[str]:
    if c.source == "core.client":
        lignes = [f"c.{c.nom}"]
    elif c.source in _EXPR_REF:
        lignes = [f"{_EXPR_REF[c.source]} AS {c.nom}"]
    elif c.source == "core.client_produit":
        lignes = [f"COALESCE(p.{c.nom}, false) AS {c.nom}"]
    elif c.source == "core.client_score":
        lignes = [f"s.{c.nom}"]
    else:
        lignes = [f"f.{c.nom}"]
    if c.colonne_derivee:
        lignes.append(f"{_DERIVEES[c.colonne_derivee]} AS {c.colonne_derivee}")
    return lignes


_SQL_PRODUITS = """    SELECT id_client,
{corps}
      FROM core.client_produit
     GROUP BY id_client"""
_SQL_SCORES = """    SELECT id_client,
{corps}
      FROM (SELECT DISTINCT ON (id_client, code_modele)
                   id_client, code_modele, valeur
              FROM core.client_score
             ORDER BY id_client, code_modele, date_calcul DESC) dernier
     GROUP BY id_client"""
_SQL_FLUX = """    SELECT id_client,
{corps}
      FROM core.mouvement_mensuel
     GROUP BY id_client"""
_MARGE = "           "


def _cte(nom: str, corps: list[str], modele: str) -> str:
    return nom + " AS (\n" + modele.format(corps=",\n".join(corps)) + "\n)"


def client_360_sql(cat: Catalogue | None = None) -> str:
    cat = cat or charger_catalogue()
    cols = cat.colonnes_de_la_vue
    ctes = []

    produits = [c for c in cols if c.source == "core.client_produit"]
    if produits:
        corps = [f"{_MARGE}bool_or(code_produit = {_q(c.produit)}) AS {c.nom}" for c in produits]
        ctes.append(_cte("produits", corps, _SQL_PRODUITS))

    scores = [c for c in cols if c.source == "core.client_score"]
    if scores:
        corps = [
            f"{_MARGE}MAX(valeur) FILTER (WHERE code_modele = {_q(_modele(c))}) AS {c.nom}"
            for c in scores
        ]
        ctes.append(_cte("scores", corps, _SQL_SCORES))

    flux = [c for c in cols if c.source == "core.mouvement_mensuel"]
    if flux:
        corps = [
            f"{_MARGE}MAX({c.mesure}) FILTER (WHERE EXTRACT(MONTH FROM mois) = {c.mois})"
            f" AS {c.nom}"
            for c in flux
        ]
        ctes.append(_cte("flux", corps, _SQL_FLUX))

    selection = ["c.id_client"]
    for c in cols:
        selection += _selection(c)
    jointures = [
        "  JOIN ref.segment seg ON seg.id_segment = c.id_segment",
        "  JOIN ref.categorie_client cat ON cat.id_categorie = c.id_categorie",
        "  JOIN ref.wilaya w ON w.code_wilaya = c.code_wilaya",
    ]
    if produits:
        jointures.append("  LEFT JOIN produits p ON p.id_client = c.id_client")
    if scores:
        jointures.append("  LEFT JOIN scores s ON s.id_client = c.id_client")
    if flux:
        jointures.append("  LEFT JOIN flux f ON f.id_client = c.id_client")

    avec = ",\n".join(ctes)
    liste = ",\n       ".join(selection)
    joints = "\n".join(jointures)
    return f"""{ENTETE}
-- Source : policy/catalogue.yaml (colonnes de la vue : {len(selection)}, clé technique comprise).
-- Une ligne par client, dénormalisée : lue par sga_app_reader, rafraîchie après chaque chargement.
CREATE MATERIALIZED VIEW copilot.client_360 AS
WITH {avec}
SELECT {liste}
  FROM core.client c
{joints};

-- Index unique : obligatoire pour REFRESH MATERIALIZED VIEW CONCURRENTLY.
CREATE UNIQUE INDEX client_360_id_client ON copilot.client_360 (id_client);
CREATE INDEX client_360_wilaya ON copilot.client_360 (wilaya);
CREATE INDEX client_360_segment ON copilot.client_360 (segment);
CREATE INDEX client_360_agence ON copilot.client_360 (code_agence);

-- Le chargeur n'a aucun droit de lecture ni sur la vue ni sur core : il ne peut que la rafraîchir.
CREATE FUNCTION copilot.rafraichir_client_360() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, copilot
AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY copilot.client_360;
END;
$$;

REVOKE ALL ON FUNCTION copilot.rafraichir_client_360() FROM PUBLIC;
GRANT USAGE ON SCHEMA copilot TO sga_app_reader, sga_loader;
GRANT SELECT ON copilot.client_360 TO sga_app_reader;
GRANT EXECUTE ON FUNCTION copilot.rafraichir_client_360() TO sga_loader;
"""


def main() -> int:
    for cible, contenu in ((REF_SQL, ref_donnees_sql()), (VUE_SQL, client_360_sql())):
        cible.write_text(contenu, encoding="utf-8", newline="\n")
        print(f"écrit : {cible}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
