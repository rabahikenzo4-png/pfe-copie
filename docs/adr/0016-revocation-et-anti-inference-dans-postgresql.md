# ADR 0016 — Révocation et historique anti-inférence dans PostgreSQL

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 5.5 et 12.1 (D5, D9).
**Modifie** les ADR 0010 (décision 2) et 0011.

## Décision
- `iam.revocation(sub, revoked_before)` et `securite.groupe_publie(sub, audit_seq, ord, bits, taille, publie_le)` sont dans PostgreSQL.
- La vérification anti-inférence et l'enregistrement du groupe libéré se font dans **une seule transaction** protégée par
  `pg_advisory_xact_lock(hashtext(sub))` : corrige la course entre `check` et `release` (D5, limite déjà notée dans l'ADR 0010).
- Index `(sub, publie_le)` pour la purge à 90 jours (D9).
- Une panne de Neo4j ne bloque plus l'authentification ni la révocation.
- Limite de débit par `sub` (D8) et file d'attente LLM bornée.

## Conséquences
Test de concurrence obligatoire (deux requêtes simultanées du même utilisateur ne peuvent pas se croiser).
