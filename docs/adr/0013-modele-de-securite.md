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

## Mise en œuvre du PDP par famille (phase P2, 2026-12-18)
**Où.** `sga.pdp.acces`, écrit **à côté** de l'ancien PDP par rôle (comme le schéma en P1) : P6 bascule le pipeline,
`sql_guard`, le RAG et le graphe sur lui, puis supprime l'ancien. Aucun import LLM (test d'architecture et import-linter).

**Décision d'accès.** `Moteur.decider(Demande)` renvoie, par colonne, un mode effectif (`AGREGE`, `GENERALISE`,
`PSEUDONYMISE`, `CLAIR`, `EXPORT_FINALISE`) ou `REFUSE`, avec les règles violées. Une colonne est accordée si toutes ses règles
passent : `rbac`, `export`, `agregat`, `portee` (ABAC : produit du poste), `mls`. La demande l'est si aucune règle globale
n'échoue : `ucon`, `inference`, `k_anonymat`, `finalite`, `plafond_export`, `export`. Une violation globale refuse toutes les colonnes.

**Choix d'interprétation** (le rapport ne les tranchait pas ; le plus restrictif a été retenu) :
- k-anonymat : exigé seulement si une colonne est servie en `AGREGE` ou `GENERALISE`, sur le plus petit groupe de clients
  **distincts** (D2). Jamais pour `CLAIR`, `PSEUDONYMISE` ni l'export (rapport, partie 4). Taille inconnue : refus.
- Rang MLS : l'identifiant (hors rang) exige une habilitation d'au moins 1 ; agréger ou pseudonymiser abaisse le rang d'un niveau ;
  `GENERALISE` n'abaisse rien, conformément au rapport qui ne cite que l'agrégation et la pseudonymisation.
- Finalité : obligatoire pour tout accès non agrégé et autorisée pour la famille ; facultative mais valide en requête agrégée ;
  l'export exige `campagne`. Le « contexte » (heure, canal) cité à la partie 4 n'est pas implémenté : aucun besoin n'est défini.
- Export : une colonne y figure si sa règle porte `export: true` ou le mode `EXPORT_FINALISE`, en sortie **comme en filtre**.
  Plafond 5000 lignes (`plafond_export`, champ ajouté au contrat). Pas d'export pour l'habilitation 4 (écriture vers le bas).
- Séparation des tâches dynamique : `decider_action`, table `ACTIONS` en code. S1 (ni révoquer ni réviser son propre compte) et
  S2 (ne pas valider son propre export). S3 et S4 restent des règles de revue de code.

**Invariants durs de la matrice** (`verifier_matrice`, à chaque chargement et pour les candidates de P7) : AUD à habilitation 0 et
tout `REFUSE`, `FLUX` refusé à MKT et PRD, identifiant jamais en clair, MLS respecté, pas d'export à l'habilitation 4, modes
applicables au groupe, portée par produit exigée pour les scores d'appétence de PRD.

**Z3** (`z3_preuves`) : en CI, 15 invariants sont prouvés pour **toutes** les demandes possibles (expiration, inférence, k, agrégat,
finalité, export, MLS, portée par produit, « sans montants »…), et un test vérifie l'équivalence avec le moteur Python sur plus de
8 000 décisions. Z3 ne décide pas à l'exécution (question 9 du rapport). Limite : certaines preuves portent sur la procédure
elle-même (elles ne peuvent pas être mises en défaut en modifiant la matrice) ; seules quatre dépendent de la matrice.

**Question ouverte pour l'encadrante.** Un ciblage marketing peut-il filtrer sur une colonne « agrégat seul » (exemple du rapport :
non-détenteurs d'épargne) ? Avec la matrice actuelle, non : l'export est nominatif, donc `PRODUITS` ne peut y figurer. Pour
l'autoriser, il faut `export: true` sur `PRODUITS` pour MKT, ce qui expose la détention individuelle dans l'export.

## Reste à faire (étapes suivantes)
D5 (verrou entre `check` et `release`) : phase P4. D8 (limite de débit) : phase P4. Branchement du nouveau PDP : phase P6.

## Limites connues
Le HMAC protège contre le dictionnaire hors ligne si la clé reste secrète ; quiconque lit le SQL exécuté (journaux PostgreSQL
avec `log_statement`, `pg_stat_activity`) voit la clé : ne pas activer `log_statement = all` en production.
