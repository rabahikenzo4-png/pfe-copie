# ADR 0004 — Données 100 % synthétiques, seed=42

**Statut :** accepté (Phase 0)

## Décision
Aucune donnée client réelle. Le générateur est déterministe (`seed=42`) ; la reproductibilité est vérifiée par hash en Phase 1. Aucune donnée ne quitte l'infrastructure locale (secret bancaire).
