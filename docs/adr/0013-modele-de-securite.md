# ADR 0013 — Modèle de sécurité : RBAC, ABAC, MLS, UCON, SoD, k-anonymat, anti-inférence

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 4 et 12.1 (D1, D2, D3, D4).
**Complète** l'ADR 0006.

## Décision
Chaque modèle s'appuie sur une information différente :
| Modèle | S'appuie sur |
|---|---|
| RBAC | la famille |
| ABAC | le poste (`produit`), la finalité de la demande, le contexte |
| MLS | habilitation de la famille ≥ rang effectif de la colonne (pas de lecture vers le haut) |
| UCON | `valid_until` et l'état de la session |
| SoD | combinaison des postes d'une personne |
| k-anonymat | `COUNT(DISTINCT id_client) >= 15` (mode AGREGE) ; classes d'équivalence ≥ 15 (mode GENERALISE) |
| Anti-inférence | historique des groupes publiés : `0 < |A Δ B| < 15` → refus |

## Correctifs de sécurité appliqués dès l'étape 0
- **D1** : `MIN` et `MAX` sont **interdits** sur toute colonne « agrégat seul » (code `extremum_not_allowed`). Sur un groupe de
  15 clients, `MIN(x)` est la valeur exacte de l'un d'eux : le k-anonymat ne protège pas de cela. `SUM`, `AVG` et `COUNT` restent admis.
  Tests d'attaque dans `tests/tools/test_sql_guard_attacks.py`.
- **D3** : aucune valeur par défaut pour un secret. `sga.settings` refuse de démarrer l'API si un secret est absent, court
  (< 16 caractères) ou d'allure de gabarit ; le compose utilise `${VAR:?}` ; `python -m sga.settings init` génère un `.env`.
- **D4** : pseudonyme du radical = `HMAC-SHA256(clé secrète, radical)` tronqué à 16 caractères hexadécimaux (extension `pgcrypto`),
  clé `SGA_PSEUDO_HMAC_KEY` (≥ 32 caractères), jamais présente dans `display_sql`, `cohort_sql` ni `groups_sql`. Rotation : changer la
  clé change tous les pseudonymes ; ils ne sont stockés nulle part, donc aucune migration.
- **D6** : ports publiés sur `127.0.0.1` seulement ; conteneur de l'API non-root (`USER app`) avec une vraie commande `uvicorn`.
- **D7** (adapté en v2) : Keycloak est supprimé (ADR 0019). Le risque devient un accès de démonstration actif hors
  développement : le sélecteur de profils n'existe que si `SGA_ENV=dev` (phase P3).

## Reste à faire (étapes suivantes)
D2 (k sur les clients distincts, généralisation) et D5 (verrou entre `check` et `release`) : étape 2. D8 (limite de débit) : étape 2.

## Limites connues
Le HMAC protège contre le dictionnaire hors ligne si la clé reste secrète ; quiconque lit le SQL exécuté (journaux PostgreSQL
avec `log_statement`, `pg_stat_activity`) voit la clé : ne pas activer `log_statement = all` en production.
