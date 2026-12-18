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

## Mise en œuvre (P4, 2026-12-18)
- `securite.client_index` porte sur `core.client` ; `securite.rafraichir_client_index()` (SECURITY DEFINER, rôle chargeur) ajoute
  les nouveaux clients sans changer les rangs existants. Les groupes sont stockés en `bytea` (bitset petit-boutiste).
- `GardeInference.admettre` calcule les groupes hors verrou, puis, dans une transaction verrouillée par utilisateur, compare et
  enregistre. Un groupe admis est enregistré tout de suite : si l'exécution échoue ensuite, l'historique est plus strict que
  nécessaire, jamais plus laxiste. Toute panne (base, délai de verrou de 3 s) refuse sans rien écrire.
- Le rôle `sga_inference` lit rangs et vue, lit, écrit et purge l'historique ; il ne modifie ni les rangs ni les données.
- Limite de débit par `sub` en mémoire d'un seul processus (comme celle de la connexion) ; file d'attente LLM idem.
- Purge : `GardeInference.purger(now)` (tous utilisateurs, 90 jours). Aucun planificateur ne l'appelle encore : à brancher en P6.

## Conséquences
Test de concurrence obligatoire (deux requêtes simultanées du même utilisateur ne peuvent pas se croiser).
