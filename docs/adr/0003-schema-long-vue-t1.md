# ADR-0003 — Schéma hybride Long + Vue T1

**Statut :** accepté (Phase 0), implémenté en Phase 1

`dim_clients` (50 000 lignes, 27 variables fixes) + `fact_flux_mensuels` (600 000 lignes, format long, `mois` 1–12) + vue `v_clients_39_vars` (pivot du T1 : janv, fév, mars) exposant exactement les 39 colonnes du dictionnaire (cahier, section 5), en `snake_case`.
