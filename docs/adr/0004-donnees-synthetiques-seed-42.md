# ADR-0004 — Données 100 % synthétiques, seed=42

**Statut :** accepté (Phase 0)

Aucune donnée client réelle. Le générateur (`sga.synthetic`) est déterministe (`seed=42`) ; la reproductibilité est vérifiée par hash (Phase 1). Les fichiers générés ne sont pas versionnés.
