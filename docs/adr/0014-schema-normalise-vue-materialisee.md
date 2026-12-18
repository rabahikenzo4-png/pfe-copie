# ADR 0014 — Schéma normalisé, isolement de l'identifiant, vue matérialisée

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, partie 5.
**Remplace** l'ADR 0003 (schéma long + vue T1 des 39 variables).

## Décision
- Schémas PostgreSQL : `ref` (référentiels), `core` (données client normalisées), `copilot` (vue matérialisée), `iam` (postes, utilisateurs,
  sessions, registre de révocation, revue des accès ; ADR 0019), `securite` (historique anti-inférence, `client_index`), `mkt` (campagnes, exports), `audit` (journal chaîné).
- L'identifiant direct (`radical`) est **isolé** dans `core.client_identite` ; seule la fonction d'export et la fonction HMAC y accèdent.
- Produits, scores et mouvements en **format long** (`client_produit`, `client_score`, `mouvement_mensuel`).
  `top_client_actif` et `top_csm` sont **calculés** (plus stockés). `libelle_profil_sga` devient `categorie_client`.
- `copilot.client_360` : vue **matérialisée** (rafraîchie `CONCURRENTLY` après chaque chargement) qui remplace `v_clients_39_vars`
  (GROUP BY sur 600 000 lignes à chaque requête, défaut P1).
- Les données restent 100 % synthétiques, graine 42 ; le jeu doit garder le nombre de lignes et les distributions de l'ancien.

## À valider
La wilaya du client est-elle celle de son agence ? Règles de calcul de « client actif » et de CSM (nombre de mois).
