# ADR 0003 — Schéma hybride Long + Vue T1

**Statut :** accepté (Phase 0, implémenté en Phase 1)

## Décision
- `dim_clients` : 50 000 lignes, 27 variables fixes.
- `fact_flux_mensuels` : 600 000 lignes, format long (`mois` 1–12, `debit`, `freq_debit`, `credit`, `freq_credit`).
- `v_clients_39_vars` : vue exposant exactement les 39 colonnes (pivot de janvier–mars) pour le PDP et NSGA-II.
- Colonnes en `snake_case`, avec table de correspondance vers les libellés métiers français.

## Conséquences
Analyses temporelles sur 12 mois tout en respectant strictement les 39 variables.
