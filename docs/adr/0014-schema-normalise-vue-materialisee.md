# ADR 0014 — Schéma normalisé, isolement de l'identifiant, vue matérialisée

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, partie 5.
**Remplace** l'ADR 0003 (schéma long + vue T1 des 39 variables).

## Décision
- Schémas PostgreSQL : `ref` (référentiels), `core` (données client normalisées), `copilot` (vue matérialisée), `iam` (postes, utilisateurs,
  sessions, registre de révocation, revue des accès ; ADR 0019), `securite` (historique anti-inférence, `client_index`), `mkt` (campagnes, exports), `audit` (journal chaîné).
- L'identifiant direct (`radical`) est **isolé** dans `core.client_identite` ; seule la fonction d'export et la fonction HMAC y accèdent.
- Produits, scores et mouvements en **format long** (`client_produit`, `client_score`, `mouvement_mensuel`).
  `top_client_actif`, `top_csm` et `top_engagement` restent des **indicateurs fournis par la source** (colonnes de
  `core.client`), car le dictionnaire ne donne aucune règle de calcul. `libelle_profil_sga` devient `categorie_client`.
- La wilaya du client (`core.client.code_wilaya`) est stockée à part de son agence : elles coïncident le plus souvent,
  pas toujours.
- `copilot.client_360` : vue **matérialisée** (rafraîchie `CONCURRENTLY` après chaque chargement) qui remplace `v_clients_39_vars`
  (GROUP BY sur 600 000 lignes à chaque requête, défaut P1).
- Les données restent 100 % synthétiques, graine 42 ; le jeu doit garder le nombre de lignes et les distributions de l'ancien.

## Mise en œuvre (phase P1, 2026-12-18)
- Scripts : `09_schema_normalise.sql` (structure et droits, écrit à la main), `10_ref_donnees.sql` et `11_client_360.sql`
  **générés** par `python -m sga.policy.ddl` depuis `sga.synthetic.domains` et `policy/catalogue.yaml` ; un test vérifie que
  les fichiers commités sont à jour. Plus aucun nombre de colonnes n'est écrit en dur dans le nouveau schéma (I3).
- **Coexistence** : l'ancien schéma (`dim_clients`, `v_clients_39_vars`) reste en place jusqu'à la phase P6, qui bascule le
  pipeline puis le supprime. Le générateur charge les deux à partir de la même graine : le nouveau schéma reproduit l'ancien
  ligne à ligne (testé), à l'exception de la wilaya du client (Q3).
- `core.mouvement_mensuel` garde les **12 mois** du jeu ; le catalogue n'expose dans la vue que janvier à mars, comme le
  dictionnaire des données. Les mois suivants servent aux tendances (tableau de bord DIR).
- `copilot.client_360` (41 colonnes) expose l'âge exact **et** la tranche d'âge, la date d'entrée **et** l'année : le choix
  de la forme autorisée relève du PDP et du compilateur (P2, P6), pas de la vue.
  Limite connue : `sga_app_reader` voit donc les quasi-identifiants exacts ; une vue par famille pourra les retirer si P6
  montre qu'une défense au niveau de la base est préférable.
- Droits : (P1) `sga_app_reader` ne lisait que la vue ; **modifié en P6.4**, voir la fin de ce document ; `sga_loader` écrit sans lire et ne peut que
  rafraîchir la vue, par une fonction `SECURITY DEFINER` (`copilot.rafraichir_client_360()`).

## Questions tranchées (2026-12-18)
Q3 : wilaya du client le plus souvent égale à celle de l'agence, pas toujours. Q4 : Engagement binaire.
Q5 : client actif et CSM sans règle de calcul connue, stockés tels quels.

## Modification P6.4 (2026-12-18) : le compilateur lit `core` et `ref`
Décision de l'utilisateur : le compilateur SQL de la couche sémantique écrit de vraies jointures sur `core.*` et `ref.*`
(chemins fournis par Neo4j), et non plus une lecture de la vue `copilot.client_360`. `14_lecture_semantique.sql` accorde donc
`USAGE` sur `core` et `ref`, et `SELECT` sur `core.client`, `core.client_produit`, `core.client_score`, `core.mouvement_mensuel`
et sur les tables `ref.*`, à **deux rôles** : `sga_app_reader` (le résultat) et `sga_inference` (les groupes de l'anti-inférence,
qui doivent être découpés comme le résultat). **`core.client_identite` (le radical) n'est accordée à aucun des deux** ; aucun
droit d'écriture. La vue `client_360` reste pour les tableaux de bord (P9).
Conséquences assumées : les deux rôles voient les quasi-identifiants exacts (âge, date d'entrée) et les 12 mois de mouvements ;
c'est le PDP, la validation et le compilateur qui restreignent ce qui est demandé (le groupe FLUX gouverne l'accès aux mois).
Une vue par famille reste possible si une défense au niveau de la base est préférée.
