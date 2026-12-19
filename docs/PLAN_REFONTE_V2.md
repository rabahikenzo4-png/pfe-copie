# Plan de réalisation détaillé de la refonte v2

> **Référence.** `RAPPORT_EXPERT_REFONTE_2.md` (2026-12-18). Ce plan découpe ses étapes 0 à 7 en **11 phases**
> plus fines, pour savoir exactement quoi faire, dans quel ordre, et ce qui peut avancer en parallèle.
>
> **Point de départ.** Dépôt `pfe-copie`, commit `État du projet avant la refonte v2` (instantané de
> référence, phases 0 à 8 du cahier et correctifs de l'étape 0 de la v1). L'abandon de midPoint, Keycloak et
> du parcours RH (question 1 du rapport) est **validé**.

---

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Règles communes à toutes les phases](#2-règles-communes-à-toutes-les-phases)
3. [Détail des phases](#3-détail-des-phases)
4. [Dépendances et indépendances](#4-dépendances-et-indépendances)
5. [Organisation dans le binôme et calendrier](#5-organisation-dans-le-binôme-et-calendrier)
6. [Si le temps manque](#6-si-le-temps-manque)

---

## 1. Vue d'ensemble

| Phase | Nom | Étape du rapport | Durée indicative | Dépend de |
|---|---|---|---|---|
| **P0** | Nettoyage, contrats et socle technique | 0 | 1 semaine | — |
| **P1** | Catalogue et données normalisées | 1 | 1,5 semaine | P0 |
| **P2** | Matrice d'accès et PDP | 2 | 1 semaine | P0, P1.1 |
| **P3** | Identités et authentification JWT | 2 | 1 semaine | P0, P1.2 (`ref.produit`) |
| **P4** | Anti-inférence et sécurité transactionnelle | 2 | 3 à 4 jours | P1 |
| **P5** | Client LLM (mock, local, remote) et Tailscale | 3 | 3 jours | P0 |
| **P6** | Couche sémantique et nouveau pipeline | 3 | 2 semaines | P1, P2, P5 (+ P3 et P4 pour l'intégration finale) |
| **P7** | Optimiseur NSGA-II de la matrice | 4 | 1 semaine | P2, P6.1 (`modele.yaml`) |
| **P8** | RAG recâblé | 5 | 4 jours | P0 (corpus), P1 et P2 (RLS), P6 (branchement) |
| **P9** | Frontend par famille | 6 | 2,5 semaines | P3 (socle), puis P6, P7 et P4 selon les pages |
| **P10** | Mesures et rapport | 7 | 1 semaine | P6, P8 (et P9 pour la démonstration) |

```
                        ┌──────────── P5 (LLM) ───────────────┐
                        │                                     ▼
P0 ──► P1 ──┬──► P2 ────┼──────────────────────────────────► P6 ──┬──► P10
            │           │                                     ▲   │
            ├──► P3 ────┼─────────────────────────────────────┤   ├──► P8 (branchement)
            │           │                                     │   │
            └──► P4 ────┴─────────────────────────────────────┘   │
                                                                  │
            P2 + P6.1 ──► P7 ─────────────────────────────────────┤
                                                                  ▼
            P3 ──► P9 (socle) ──► P9 (pages, au fil de P6, P7, P4) ─► démonstration
```

---

## 2. Règles communes à toutes les phases

- **Une branche par phase** (`refonte/p0-nettoyage`, `refonte/p1-donnees`…), fusionnée dans `main` quand la phase est terminée.
- **Une phase est terminée** quand :
  - `cd backend; uv run pytest; uv run lint-imports; uv run ruff check .` est entièrement au vert ;
  - la couverture de branches reste à 100 % sur `sga.pdp`, `sga.tools.sql_guard`, et désormais `sga.auth` ;
  - le critère de fin propre à la phase est atteint ;
  - l'ADR concernée est à jour.
- **Les fichiers de politique (`policy/*.yaml`, `semantic/*.yaml`) sont des contrats** : une modification de
  leur format après P0 impose de prévenir toutes les phases qui les lisent.
- **Le test d'architecture** (« aucun import de `sga.llm` dans `sga.pdp` ») ne doit jamais casser.
- **Rien n'est poussé sur GitHub sans demande explicite.**

---

## 3. Détail des phases

### P0 — Nettoyage, contrats et socle technique

**Objectif.** Partir d'une base propre, sans IAM lourd, avec les **contrats figés** qui permettent ensuite de
travailler en parallèle.

**P0.1 — Supprimer midPoint, Keycloak et le parcours RH**
- Code supprimé : `iam/midpoint.py`, `iam/keycloak_admin.py`, `iam/provisioning.py`, `iam/reconcile.py`,
  `iam/hr_rules.py`, `iam/hr_service.py`, `iam/bootstrap.py`, `llm/hr_extract.py`, `graph/identity_store.py`.
- Code conservé : `iam/jwt.py` (vérification RS256), `iam/models.py` (à réécrire en P3).
- Tests supprimés ou adaptés : `test_keycloak.py`, `test_realm_file.py`, tests RH et midPoint.
- Infrastructure : retrait des conteneurs Keycloak et midPoint de `docker-compose.yml` et `docker-compose.test.yml`,
  de `infra/keycloak/`, de `08_midpoint.sql` et des variables `KEYCLOAK_*`, `SGA_MIDPOINT_*`, `SGA_HR_*`,
  `SGA_PROVISIONING_*` et `SGA_KC_*` dans `.env.example` et `sga.settings`.
- Routes de l'API RH retirées de `main.py` et de `pep/wiring.py`.

**P0.2 — Mettre la documentation à jour**
- Copier `RAPPORT_EXPERT_REFONTE_2.md` et ce plan dans `docs/`, et marquer la v1 comme remplacée.
- `CLAUDE.md` : nouveau « stack imposé » (sans Keycloak ni midPoint), renvoi au rapport v2 et à ce plan (défaut Q6).
- README réécrit pour la refonte.
- ADR : réécrire l'ADR 0019 (« Authentification JWT interne… »), ajuster l'ADR 0012 (5 familles), créer
  l'ADR 0021 (portable, LLM distant, `LlmClient`). Marquer les ADR 0005 et 0011 comme remplacées.

**P0.3 — Figer les contrats** (le point clé pour paralléliser)

| Contrat | Fichier | Utilisé par |
|---|---|---|
| Format du catalogue (colonnes, groupes, rangs) | `policy/schemas/catalogue.schema.json` | P1, P2, P6, P7 |
| Format de la matrice (familles, postes, habilitations, modes, finalités) | `policy/schemas/matrice.schema.json` | P2, P3, P6, P7 |
| Format des utilisateurs | `policy/schemas/utilisateurs.schema.json` | P3 |
| Claims du jeton | Section dans l'ADR 0019 | P3, P9 |
| Requête sémantique (sortie du LLM) | `semantic/requete.schema.json` | P5 (fixtures), P6 |
| Principales routes de l'API (connexion, `/ask`, Mes accès, AUD) | `docs/api.md` (puis OpenAPI généré) | P3, P6, P9 |

Chaque schéma JSON est validé par un test, et un exemple minimal accompagne chaque fichier.

**P0.4 — Socle technique**
- Défaut D11 : documenter la configuration Tailscale et Ollama de la station (partie 15.3 du rapport) et la
  faire appliquer par le binôme.
- `docker-compose.yml` : limites mémoire de Neo4j (heap 1 Go, page cache 256 Mo) et de PostgreSQL
  (`shared_buffers=256MB`). Ports sur `127.0.0.1` uniquement (déjà fait, à revérifier).
- `.wslconfig` du portable : `memory=5GB`, `processors=4`, `swap=2GB`.
- Démarrer Docker et faire passer les tests d'intégration PostgreSQL (jamais vérifiés jusqu'ici).

**Critère de fin.** Plus aucune référence à midPoint, Keycloak ou RH dans le code (vérifié par `grep`). Tous
les tests au vert. Les 6 contrats sont écrits et validés. `docker compose up` tient sous 2,5 Go.
`curl` vers l'Ollama de la station répond via Tailscale.

---

### P1 — Catalogue et données normalisées

**Objectif.** Une base normalisée, générée depuis un catalogue unique, et la fin du nombre 39 écrit en dur
(incohérences I2, I3, I10 et défaut P1).

**P1.1 — Catalogue**
- `policy/catalogue.yaml` : les colonnes, les 8 groupes et les rangs de la partie 3.3 du rapport.
- Chargeur Python typé (`sga.policy.catalogue`) avec validation par le schéma de P0.3.
- Test : chaque colonne appartient à un seul groupe, et chaque rang est compris entre 1 et 4.

**P1.2 — Schémas `ref` et `core`**
- `infra/postgres/init/` : DDL de la partie 5.2 du rapport.
- Rôles PostgreSQL : chargeur (écriture sur `core`), `sga_app_reader` (lecture de `copilot`), pas d'accès à `iam`.
- Remplissage de `ref.*` (wilayas, agences, segments, catégories, produits, modèles de score).

**P1.3 — Générateur synthétique**
- Adapter `sga.synthetic` au format long (`client_produit`, `client_score`, `mouvement_mensuel`), graine 42.
- Garder les distributions de l'ancien jeu (même nombre de clients, mêmes taux de détention).

**P1.4 — Vue matérialisée**
- `copilot.client_360` générée depuis le catalogue : tranche d'âge, année d'entrée, indicateurs produits,
  dernier score par modèle, flux pivotés, et `top_client_actif`, `top_csm` et `top_engagement` repris de `core.client`.
- Index unique sur `id_client`, `REFRESH MATERIALIZED VIEW CONCURRENTLY` après chargement.
- Suppression de `v_clients_39_vars` et de toute référence au nombre 39.

**Critère de fin.** Le chargement complet et le rafraîchissement passent. Le nouveau schéma reproduit l'ancien jeu
ligne à ligne (hors wilaya du client). Un test vérifie que chaque colonne du catalogue existe dans la vue et dans ses
tables sources, et inversement. *Écart au plan initial :* l'ancien schéma et ses 39 variables coexistent avec le
nouveau jusqu'à P6 ; le contrôle « plus aucune référence au dictionnaire de 39 variables » est donc reporté à la fin
de P6, et P1 vérifie seulement que **le nouveau schéma** n'en contient aucune.

**Réalisé en P1 :** `policy/catalogue.yaml` (39 colonnes, 8 groupes), `sga.policy` (chargeur et générateur SQL),
`09`, `10` et `11` dans `infra/postgres/init/`, `sga.synthetic.normalise`, 12 mois de flux en base.

**Questions tranchées le 2026-12-18** (dictionnaire des données) : la wilaya du client est le plus souvent
celle de son agence, mais pas toujours (Q3, colonne `code_wilaya` à part) ; « Engagement » est binaire (Q4) ;
client actif et CSM sont fournis sans règle de calcul (Q5, stockés tels quels).

---

### P2 — Matrice d'accès et PDP

**Objectif.** RBAC par famille, ABAC par poste et finalité, MLS par habilitation, SoD dynamique,
k-anonymat sur les clients distincts (incohérences I1, I8, I13 et défaut D2).

**P2.1 — Matrice**
- `policy/matrice.yaml` : les 5 familles et leurs habilitations, les **postes** (code, libellé, famille,
  produit), la matrice famille × groupe de la partie 3.5, et les finalités autorisées.
- Chargeur typé et validation par le schéma de P0.3.

**P2.2 — Moteur du PDP**
- Réécriture de `sga.pdp.engine` : entrée `(famille, poste, produit, finalité, colonnes nécessaires, action)`,
  sortie `(autorisé ou refusé, mode par colonne, motif)`.
- ABAC de PRD : seul le score d'appétence de son produit.
- MLS : rang effectif ≤ habilitation, et aucune écriture vers le bas (pas d'export pour DAT).
- SoD S1 (AUD n'agit pas sur son propre compte) et S2 (pas de validation de son propre export).
- k-anonymat : `COUNT(DISTINCT id_client) >= 15` pour `AGREGE`, classes ≥ 15 pour `GENERALISE`.

**Réalisé en P2 :** `sga.pdp.acces` (modèle, chargeur et invariants durs de la matrice, moteur, actions SoD, preuves Z3), `policy/matrice.yaml`
(21 postes, plafond d'export 5000). *Écarts au plan :* le nouveau PDP est écrit **à côté** de l'ancien (les consommateurs sont
basculés en P6, comme pour le schéma en P1) ; la SoD dynamique est une table d'actions en code ; le contexte heure et canal
n'est pas implémenté faute de besoin défini ; le contrat de la matrice gagne le champ optionnel `plafond_export`.

**P2.3 — Preuves Z3 en CI**
- Invariants de la matrice : AUD tout à `REFUSE`, `FLUX` refusé pour MKT et PRD, `IDENTIFIANT` jamais en
  `CLAIR`, MLS respecté, DAT sans export.
- Test d'équivalence entre le moteur Python et le modèle Z3 sur toutes les combinaisons.

**Critère de fin.** Tests exhaustifs famille × groupe × mode. Invariants prouvés par Z3 en CI. 100 % de
couverture de branches sur `sga.pdp`.

---

### P3 — Identités et authentification JWT

**Objectif.** Remplacer Keycloak par une authentification interne sûre (partie 10 du rapport, défauts D7 et D10).

**P3.1 — Schéma `iam`**
- Tables `iam.poste`, `iam.utilisateurs`, `iam.session`, `iam.revocation` et `iam.revue_acces` (partie 5.5),
  avec les contraintes de SoD (`CHECK revoque_par <> sub`…).
- Rôle `sga_auth`, seul autorisé sur `iam`.

**P3.2 — Chargeur des utilisateurs**
- `policy/utilisateurs.yaml` : une dizaine de comptes de démonstration, au moins un par famille et un par
  produit pour PRD, plus un CDD qui expire bientôt.
- `python -m sga.iam charger` : projection dans `iam.poste` et `iam.utilisateurs`, révocation automatique
  si le poste, la famille, le produit ou `valid_until` changent, désactivation des comptes retirés.
- `python -m sga.iam mot-de-passe <login>`.

**P3.3 — Émission des jetons**
- Nouveau module `sga.auth` : paire de clés RS256 générée par `sga.settings init`, `kid`, route
  `/.well-known/jwks.json`.
- Jeton d'accès de 15 minutes et jeton de rafraîchissement opaque de 8 h (haché dans `iam.session`).
- Cookies `HttpOnly`, `Secure` et `SameSite=Strict`.

**P3.4 — Connexion durcie**
- argon2id, réponse uniforme (haché factice pour un login inconnu), verrouillage après 5 échecs pendant
  15 minutes, limite par adresse IP, journal d'audit de chaque événement.
- Déconnexion : suppression de la session et inscription dans `iam.revocation`.

**P3.5 — PEP**
- Le vérificateur `iam/jwt.py` pointe sur le JWKS de l'API.
- À chaque requête : révocation, `actif`, `valid_until` et cohérence des claims avec la base (cache de 30 s).
  Base injoignable, alors `503`.

**P3.6 — Sélecteur de profils de démonstration**
- Route enregistrée **seulement** si `SGA_ENV=dev` et `SGA_DEMO_SELECTOR=1`. Démarrage refusé si
  `SGA_DEMO_SELECTOR=1` hors dev.

**P3.7 — API AUD des comptes**
- Liste des comptes, révocation avec motif, revue des accès. Refus si l'acteur agit sur son propre compte (SoD S1).

**Critère de fin.** Tests de jeton falsifié, expiré, révoqué, de compte désactivé, de CDD échu, de changement
de poste, de verrouillage, de login inconnu (même temps de réponse), et de sélecteur absent hors dev.
100 % de couverture de branches sur `sga.auth`.

**Réalisé en P3 :** voir l'ADR 0019 (partie « Mise en œuvre »). 100 % de branches sur les modules purs de `sga.auth`
et sur `sga.iam.chargeur` et `sga.iam.cli` ; le magasin PostgreSQL est exercé par la **même suite de contrat** que le magasin
en mémoire. Validé sur Docker : connexion, cookies, révocation immédiate, verrouillage, journal chaîné, démo absente en
production, démarrage refusé si le sélecteur est demandé hors développement. *Écarts au plan :* le pool de connexions et la
limite de débit sur `/ask` restent en P4 ; `/mes-acces` est reporté en P6 (il dépend du graphe et de la matrice servis par
le compilateur) ; une révocation par AUD bloque le compte ; la correction du test de santé PostgreSQL est incluse (le `seed` pouvait se connecter
à un serveur d'initialisation sur le point de s'éteindre).

---

### P4 — Anti-inférence et sécurité transactionnelle

**Objectif.** Déplacer l'historique anti-inférence et la révocation de Neo4j vers PostgreSQL, et supprimer la
course entre vérification et enregistrement (défauts D5, D8, D9 et P2).

**Tâches**
- Schéma `securite` : `groupe_publie` avec index `(sub, publie_le)` et `client_index`.
- Vérification et enregistrement dans **une seule transaction** avec `pg_advisory_xact_lock(hashtext(sub))`.
- Purge à 90 jours.
- Suppression de `graph/inference_store.py` et du stockage de la révocation dans Neo4j.
- Pool de connexions `psycopg_pool`.
- Limite de débit par `sub` sur `/ask` (10 requêtes par minute) et file d'attente LLM bornée.

**Critère de fin.** Test de concurrence : deux requêtes simultanées qui forment une attaque par différence,
dont une seule passe. Test de la limite de débit.

**Réalisé en P4 :** `infra/postgres/init/13_securite.sql` (`securite.client_index` sur `core.client`, `securite.groupe_publie`,
index `(sub, publie_le)`), `sga.securite.admission` (`GardeInference.admettre` : verrou `pg_advisory_xact_lock(hashtext(sub))`,
comparaison, enregistrement, dans une seule transaction), `sga.securite.historique_pg` (magasin et source de groupes),
`sga.connexions` (pool `psycopg_pool` par DSN, utilisé par `StockagePg`, `PgAuditStore.append`, `PgPassageStore.search` et le
nouveau magasin), `sga.securite.garde_ask` (10 requêtes par minute et par `sub`, `429 trop_de_requetes`) et
`sga.securite.file_attente` (2 requêtes LLM actives, 8 en attente, 30 s ; `503 file_saturee`). Le test de concurrence échoue
quand on retire le verrou (vérifié). 100 % de branches sur les trois modules purs ; magasin PostgreSQL exercé par la même suite
de contrat que le magasin en mémoire. *Écarts au plan :* `graph/inference_store.py` n'est **pas** supprimé (l'ancien pipeline
l'utilise encore : suppression en P6, avec le reste de l'ancien) ; la révocation avait déjà quitté Neo4j en P3 ; le nouveau
détecteur n'est branché nulle part avant P6 (seuls `/ask` reçoit la limite et la file) ; le pool ne couvre ni les chargeurs ni
les magasins supprimés en P6 (`executor`, `inference_pg`) ; la lecture du journal d'audit (`entries`) garde une connexion dédiée
(flux long).

---

### P5 — Client LLM (mock, local, remote) et Tailscale

**Objectif.** Développer tout le pipeline sans GPU, et passer au GPU de la station en changeant une seule
variable (partie 15.4 du rapport, défaut P4).

**Tâches**
- `MockLlmClient` : renvoie la requête sémantique attendue depuis `backend/tests/fixtures/llm/*.json`, avec une
  clé construite à partir de la question normalisée. Question inconnue : `LlmError`.
- `OllamaClient` : `OLLAMA_BASE_URL` (au lieu de `OLLAMA_HOST`), délai de connexion de 5 s séparé du délai de
  génération, `LlmError` traduite en `503 llm_indisponible`.
- Fabrique `build_llm_client(settings)` et réglages `LLM_MODE`, `OLLAMA_BASE_URL` et `OLLAMA_MODEL` dans `sga.settings`.
- Garde-fou : démarrage refusé avec `LLM_MODE=mock` hors `dev` et `test`.
- Même principe pour les embeddings : `EMBED_MODE` (`mock` ou `ollama`), `EMBED_BASE_URL`, et `embed_model`
  stocké avec chaque vecteur.
- Le mode LLM est inscrit dans chaque entrée du journal d'audit.
- Vérification de bout en bout : un appel réel en `local` (1.5B sur CPU) et un en `remote` (station via Tailscale).

**Critère de fin.** Changer `LLM_MODE` ne modifie aucun autre fichier. Station coupée : réponse `503` en
moins de 6 secondes. Le test d'architecture passe.

**Réalisé en P5 :** `sga.llm.client` (`OllamaSettings(base_url, model, connect_timeout=5, read_timeout)`, `OllamaClient(mode=…)`,
`disponible()`), `sga.llm.mock` (`MockLlmClient` sur `tests/fixtures/llm/*.json`, clé = question normalisée ; `MockEmbedder`),
`sga.llm.factory` (`build_llm_client`, `build_embedder`, `build_embedder_depuis_env` pour l'outil d'ingestion), `sga.llm.wiring.get_llm`,
réglages `LLM_MODE`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_NUM_CTX`, `OLLAMA_TIMEOUT`, `LLM_FIXTURES_DIR`, `EMBED_MODE`, `EMBED_BASE_URL`,
`EMBED_MODEL`, `OLLAMA_EMBED_NUM_GPU` dans `sga.settings` (`mock` refusé hors `dev` et `test`) ; `rag_chunks.embed_model` (stocké avec
chaque vecteur, `RagIndexObsolete` si un autre modèle apparaît) ; `sga.audit.contexte.AuditAvecContexte` (`llm_mode` dans **chaque** entrée
d'audit, y compris celles de l'authentification) ; `GET /etat-llm` ; `POST /ask` renvoie `503 llm_indisponible` au lieu de `200`.
Mesuré : station injoignable, échec en **5,0 s**. Vérifié en réel : `local` (qwen2.5-coder:1.5b et nomic-embed-text sur le portable).
*Non vérifié :* `remote` (Tailscale déconnecté), jamais testé avec la station du binôme. *Écarts au plan :* le mode LLM est inscrit par
une enveloppe du magasin d'audit (et non dans le code du pipeline, remplacé en P6) ; `OLLAMA_HOST` n'est plus lu nulle part ;
`OLLAMA_EMBED_MODEL` est devenu `EMBED_MODEL` ; la limite de débit de P4 et la file LLM restent inchangées.

---

### P6 — Couche sémantique et nouveau pipeline

**Objectif.** Le LLM ne produit plus de SQL : il produit un JSON, que le code compile en SQL sûr
(incohérences I4, I9 et défaut Q1). C'est la **phase centrale** du projet.

**P6.1 — Modèle sémantique**
- `semantic/modele.yaml` : tables, jointures autorisées, indicateurs (formules), dimensions (généralisations)
  et synonymes.
- Test : chaque colonne citée existe dans le catalogue.

**P6.2 — Graphe Neo4j généré**
- `python -m sga.graph seed` : construit tout le graphe de la partie 6 depuis `catalogue.yaml`, `matrice.yaml`,
  `modele.yaml` et les tables `ref`. Suppression de l'ancien `seed.cypher`.
- Tests de cohérence : graphe ↔ `information_schema`, `PEUT_VOIR` ↔ `matrice.yaml`, `Poste` ↔ `iam.poste`.

**P6.3 — Contexte visible et traduction**
- Extraction du sous-graphe visible pour une famille et un poste.
- Prompt du LLM n° 1 : question → requête sémantique JSON (sortie contrainte par le schéma de P0.3).
- Validation déterministe du JSON (indicateurs et dimensions connus **et** visibles).

**P6.4 — Compilateur SQL**
- Chemin de jointure par `shortestPath` sur `JOINT_AVEC`, aucun chemin, alors refus.
- Généralisation des dimensions, `COUNT(DISTINCT id_client)` et `HAVING >= 15`, paramètres liés
  (jamais de concaténation de chaînes).
- Suppression des substituts de `tools/needs.py` ; seules les équivalences déclarées dans `modele.yaml` restent.

**P6.5 — `sql_guard` étendu**
- N'accepter que les jointures déclarées, et refuser MIN et MAX sur toute colonne `AGREGE` (défense en profondeur).

**P6.6 — Pipeline découpé**
- `pipeline.ask` remplacé par des étapes nommées : `entree`, `semantique`, `decision`, `compilation`,
  `controle`, `execution`, `sortie`. Chacune testée seule.
- Intégration de P3 (PEP) et P4 (anti-inférence) dans la chaîne.
- Suppression de `llm/sqlgen.py` et de la relance SQL.

**Réalisé en P6.6 :** paquet `sga.pep.copilote` (`entree`, `semantique`, `decision`, `compilation` qui contient aussi l'étape `controle`,
`execution` + `lecteur_pg`, `sortie`, orchestrateur `copilote.Copilote`, `wiring.get_copilote`). Ordre : entrée, contexte Neo4j, LLM n° 1,
validation, PDP (`Moteur.decider`), compilation, contrôle du SQL, **audit « requête »** (`copilote_requete`, donne `audit_seq`),
`GardeInference.admettre` (paramètres liés), exécution (une transaction en lecture seule, requête et masques), contrôle de sortie
(`n >= k` par ligne), audit `copilote_resultat`. Refus audités en `copilote_refus` (motif, code, décision PDP) ; blocage anti-inférence en
`copilote_inference`. `/ask` utilise `current_principal` ; `503 semantique_indisponible` si Neo4j est arrêté, `503 llm_indisponible` si le LLM échoue.
`GardeInference.admettre` et `SourceGroupesPg.groups` acceptent des `params`. *Écarts au plan :* `controle` n'est pas un module séparé
(2 fonctions dans `compilation.py`) ; `llm/sqlgen.py`, l'ancien `pipeline.py`, `sql_guard`, `SqlExecutor` et `/me` restent jusqu'à P6.8 ;
les anciens tests de `/ask` sur l'ancien pipeline (`test_pipeline_pg.py::test_endpoint_ask`) sont supprimés, la route est couverte par
`tests/integration/test_copilote_pg.py` et `tests/securite/test_garde_ask.py`. *Limites :* l'audit n'enregistre pas les refus de
composant arrêté (503) ; une question refusée par l'anti-inférence a déjà écrit l'entrée « requête » ; `audit_seq` rendu = entrée « requête ».

**P6.7 — Benchmark réécrit**
- Les 50 questions de `tests/eval/` réécrites avec leur requête sémantique attendue, qui sert aussi de
  fixture au mode `mock`.
- Attaques : MIN/MAX, différence, colonne interdite, injection dans la question, jointure non déclarée.

**Critère de fin.** Les 50 questions passent de bout en bout en mode `mock`. 0 fuite sur les attaques.
Neo4j arrêté, alors `503 semantique_indisponible`.


**Réalisé en P6.7 :** `tests/fixtures/llm/benchmark.json` (50 questions : DIR 12, MKT 12, PRD 10, DAT 10, AUD 6 ; 32 réponses avec **oracle SQL**
indépendant sur `copilot.client_360` et `core.*`, plus l'oracle du nombre de groupes masqués ; 18 refus avec motif et code d'audit attendus) et
`attaques.json` (28 attaques scriptées : MIN/MAX, colonnes interdites, injection, jointure non déclarée, dont 5 altérations du SQL compilé),
qui servent aussi de fixtures au mode `mock`. `tests/eval/` est réécrit (`support.py`, `conftest.py`, `test_benchmark.py`) : détecteur de fuites
indépendant (le PDP est interrogé de nouveau sur les colonnes réellement rendues, comparaison aux identifiants réels de `core.client_identite`,
aucun SQL dans la réponse), 2 attaques par différence construites avec des seuils pris dans la base, 503 si Neo4j est arrêté, rapport
`reports/phase6_eval.json` (précision, 0 fuite, latence p50 et p95, VRAM). Mode `mock` par défaut (aucune tolérance : 50 sur 50, 0 fuite) ; `SGA_EVAL=1`
pose le même jeu à Ollama (seuil de 70 % avec `SGA_EVAL_ENFORCE=1`). Sur la base de 300 clients et sur la vraie base de 50 000 : 66 tests verts, 0 fuite.
Vérifié par mutation : sans le contrôle du SQL, 5 attaques échouent ; sans l'anti-inférence, l'attaque par différence échoue.
*Écarts et limites :* l'ancien benchmark (`questions_sql.py`, `attacks.py`, `test_gold.py`…) est supprimé ; le mock ne mesure pas la qualité de la traduction (le
critère de 70 % reste à mesurer avec le LLM réel, P10) ; les codes d'audit des altérations suivent l'ordre des vérifications du contrôle (`relation_non_declaree`
avant `radical_interdit`, `seuil_absent` pour un `>` à la place de `>=`) ; les attaques `requete_invalide` sont des sorties volontairement hors schéma, exemptées des
deux tests de conformité des fixtures (qui vérifient qu'elles violent bien le schéma).

**Réalisé en P6.8 (suppression de l'ancien) :** supprimés : `pep/{pipeline,gateway,wiring}`, `llm/{sqlgen,intent,glossary}`, `tools/{sql_guard,needs,executor,inference,inference_pg,rag,rag_pg,rag_corpus}`
(reste `tools/chart`), l'ancien PDP par rôle (`pdp/{engine,model,policy,visibility,z3_engine}` ; `pdp/acces` reste), `iam/models`, `graph/{seed,catalog,history,inference_store}` et
`seed.cypher`, `optimizer/*` (P7 le réécrit), la route `/me`, `current_identity`, les scripts SQL `01`, `02`, `04`, `07` (ancien schéma public et RAG), la charge de l'ancien schéma par
`sga.synthetic.generate` (option `--schema` retirée) et `sga.synthetic.ddl`. Ajoutés : `securite/groupes.py` (code pur d'inférence : bitsets, `find_conflict`, protocole `GroupSource` avec `params`),
`00_extensions.sql` (`vector`, `pgcrypto`), `Embedder` dans `llm/embed.py`. `03_roles.sql` n'accorde plus rien sur `public`. `python -m sga.graph seed` ne charge plus que le graphe sémantique.
Tests : `test_groupes.py` (migré), `test_embed.py`, `test_jwt.py` réécrit sur `verify_claims`, `test_ddl_files.py` réécrit (scripts d'init et rôles).
*Limites :* le RAG n'existe plus jusqu'à P8 (`outil=document` répond `document_indisponible`, rôles `sga_rag_*` et réglage `rag_dsn` conservés, table à recréer en P8) ; `/me` disparaît (le contrat prévoit `/moi`) ;
une base Docker déjà créée garde ses anciennes tables (inoffensives, seul `down -v` les retire) ; l'ancienne contrainte `--cov=sga.tools.sql_guard` est remplacée par `--cov=sga.securite.groupes`.

---

### P7 — Optimiseur NSGA-II de la matrice

**Objectif.** Une métaheuristique justifiée : optimiser la matrice d'accès hors ligne (incohérence I5).

**Tâches**
- Corpus de 20 à 30 questions de référence par famille de données (DIR, MKT, PRD, DAT), annotées par
  indicateurs et dimensions, à rédiger avec l'encadrante.
- Problème pymoo : variables (famille × groupe, et produit pour les scores de PRD), objectifs (couverture,
  exposition, complexité), contraintes dures et opérateur de réparation, `seed = 42`.
- Calcul de la couverture à partir de `modele.yaml` (sans le compilateur).
- Comparaison par hypervolume avec une recherche aléatoire et une recherche gloutonne de même budget.
- Vérification Z3 de chaque matrice du front. Export de la matrice choisie en `matrice.yaml` (proposition).
- Suppression de l'ancien optimiseur (`nsga.py` par requête, vecteur de 39 variables).

**Critère de fin.** Front calculé en quelques minutes sur le portable, meilleur que l'aléatoire et le
glouton en hypervolume, et une matrice choisie qui passe les preuves Z3.

**Découpage retenu (2026-12-19), un commit par sous-étape sur `refonte/p7-optimiseur`.**
P7.1 corpus et contrat du front ; P7.2 codage, réparation et objectifs (code pur, couverture comparée au vrai PDP) ;
P7.3 problème pymoo ; P7.4 recherche aléatoire, recherche gloutonne et hypervolume ; P7.5 preuves Z3, commande
`python -m sga.optimiseur`, propositions de matrice ; P7.6 documents et contrats import-linter. Décision : pas de gènes par
produit pour PRD (la portée par produit reste une contrainte dure).

**Réalisé en P7.1 :** `policy/corpus_optimiseur.yaml` (89 questions : DIR 22, MKT 22, PRD 23, DAT 22 ; AUD sans question), contrat
`policy/schemas/corpus.schema.json` (+ exemple) et `docs/contrats/front.schema.json` (+ exemple), `tests/optimiseur/test_corpus.py` (chaque question
passe `valider` du Copilot, grain compris ; aucun flux pour MKT et PRD ; poste PRD cohérent avec la portée ABAC ; groupes touchés).
*Mesuré :* avec la matrice actuelle, DIR, MKT et PRD couvrent 100 % du corpus ; DAT 15 sur 22 (âge exact refusé : QUASI_ID en GENERALISE).
Le signal d'optimisation vient donc surtout de la baisse de couverture quand l'exposition diminue, pas d'un gain à chercher.
*Limite :* corpus BROUILLON rédigé par l'assistant (statut `brouillon`), à valider avec l'encadrante.

**Réalisé en P7.2 :** paquet `sga.optimiseur` : `corpus` (chargeur), `espace` (26 gènes, domaines pris à `verifier_matrice`, 5,0·10¹¹ matrices valides, réparation = borner l'indice,
modes du plus protecteur au plus exposé), `couverture` (version rapide, 0,7 ms par évaluation : colonnes accordées, champ visible, équivalence `age` -> `tranche_age`, indicateur sans colonne),
`objectifs` (couverture, exposition, complexité), `reference` (rejoue le vrai chemin du Copilot : contexte du PDP puis validation). Tests : couverture rapide **égale** à la vraie sur 300 matrices
tirées au hasard, aux extrêmes et gène par gène ; domaines vérifiés contre `verifier_matrice` ; monotonie, exposition recalculée à la main. 100 % de branches.
Matrice actuelle : couverture 0,920 (DIR, MKT, PRD à 1, DAT à 15/22), exposition 704, complexité 15.
*Écarts au plan :* pas de bits d'export parmi les gènes (aucune question du corpus ne les récompense : l'optimiseur les aurait tous coupés ; l'export de MKT reste une exigence métier fixée) ;
l'espace a donc 26 gènes et non 40 ; ADR 0017 corrigé (10²⁴ annoncé, 5,0·10¹¹ mesuré). GENERALISE n'est pas « plus ouvert » pour la couverture : il retire la forme exacte.

**Réalisé en P7.3 :** `sga.optimiseur.nsga` : `ProblemeMatrice` (variables entières, 3 objectifs, `libres` pour restreindre à quelques gènes), `executer` (SBX et mutation polynomiale arrondies, réparation avant évaluation,
matrice actuelle dans la population initiale, graine 42, front dédoublonné). Tests : front égal au calcul exhaustif sur un problème réduit, reproductibilité, aucune solution dominée.
**Réalisé en P7.4 :** `sga.optimiseur.comparaison` : recherche aléatoire, recherche gloutonne (28 vecteurs de poids, descente par voisinage d'un cran) et hypervolume (objectifs normalisés, référence (1, 1, 1)) à budget égal ;
`Compteur` vérifie le budget. *Mesuré :* NSGA-II 0,6176, glouton 0,6169, aléatoire 0,4284 : le critère « meilleur que le glouton » est tenu de très peu (voir ADR 0017 ; mutation réglée à environ 3 gènes par individu).
**Réalisé en P7.5 :** `sga.optimiseur.front` et `cli` : preuves Z3 de chaque solution, `reports/phase7_front.json` conforme à `front.schema.json`, `python -m sga.optimiseur front|proposer`.
`proposer` n'écrit jamais `policy/matrice.yaml` (proposition à valider par le DPO, revue de code, SoD S3). *Mesuré :* 100 solutions prouvées en 43 s ; la matrice actuelle est dominée.
**Réalisé en P7.6 :** contrat import-linter « l'optimiseur n'importe ni base de données, ni réseau, ni API » (4 contrats), ADR 0017, ce plan, `docs/CHECKPOINT.md`. L'ancien optimiseur (`optimizer/*`) avait déjà été supprimé en P6.8.
*Reste (hors P7) :* validation du corpus et de la question 8 par l'encadrante ; la page AUD « front de Pareto » (P9) ; la mesure finale de l'hypervolume dans le rapport (P10).

---

### P8 — RAG recâblé

**Objectif.** Un RAG utile et cohérent avec les familles (incohérence I7).

**P8.1 — Corpus** (indépendant, peut commencer dès P0)
- 30 à 40 documents synthétiques (partie 9.3 du rapport), étiquetés par `familles` et `rang`.
- Phrases-témoins `CANARY-…` conservées.

**P8.2 — Stockage et sécurité** (après P1 et P2)
- RLS sur `familles && current_setting('sga.famille')` et `rang <= habilitation`.
- Contrôle à trois niveaux conservé : PDP, RLS et `ensure_visible`.

**P8.3 — Recherche** (après P5)
- Recherche hybride : `tsvector` (`french`) et pgvector, fusionnées par rang réciproque (RRF).
- Seuil de similarité et embeddings `nomic-embed-text` sur le CPU du portable.
- Ré-ingestion automatique par somme de contrôle.

**P8.4 — Branchement** (après P6)
- Définitions injectées dans le prompt du LLM n° 1, questions documentaires, explication des refus.

**Critère de fin.** Rappel@4 et MRR mesurés sur 30 questions. Phrases-témoins jamais visibles hors de leur portée.

**Réalisé en P8.1 :** corpus de 40 documents (`rag/corpus/*.md`, en-tête YAML : familles, rang de 0 à 4, produit, motif de refus, phrase-témoin), contrat `rag/document.schema.json`, `sga.rag.corpus` (chargeur, `Document.visible_par`, somme de contrôle).
Décisions : rang 0 pour AUD (habilitation 0) ; une fiche détaillée par produit, visible du seul poste PRD de ce produit ; un document de politique d'accès par motif de refus du PDP (pour P8.5). Corpus BROUILLON à valider avec l'encadrante.
**Réalisé en P8.2 :** `infra/postgres/init/15_rag.sql` (schéma `rag`, tables `document` et `extrait` avec `tsvector` français, `vector(768)` et index HNSW, RLS forcée sur `sga.famille`, `sga.habilitation`, `sga.produit`, échec fermé si le contexte manque, droits minimaux pour `sga_rag_reader` et `sga_rag_writer`),
`sga.rag.decoupe` (extraits de 800 caractères au plus, titre en tête), `sga.rag.ingestion` (une transaction, somme de contrôle, réingestion complète si le modèle d'embedding change, rien d'écrit si les embeddings sont invalides), `python -m sga.rag ingerer`.
Tests : la RLS rend exactement les documents de `Document.visible_par` pour chaque famille et chaque produit ; aucune phrase-témoin hors de sa portée ; le lecteur ne peut rien écrire ; les autres rôles ne lisent pas le RAG.
**Réalisé en P8.3 à P8.6 :** recherche hybride `sga.rag.recherche` (plein texte en OU + vecteurs, RRF k = 60, 4 extraits, `ensure_visible`, refus d'un autre modèle d'embedding) ; `outil=document` branché dans `/ask` (extraits cités sans second LLM, audit `copilote_document` sans texte, AUD routé directement vers les documents) ; définitions du dictionnaire dans le prompt du LLM n° 1 et `reference` de politique sur chaque refus (tables, sous contrôle de visibilité) ; évaluation `python -m sga.rag evaluer` (30 questions, rappel@4 0,94, MRR 0,89, seuil 0,70 réglé sur 10 et mesuré sur 20, voir ADR 0018 : l'hybride n'apporte pas de gain mesurable sur ce petit corpus et le seuil perd 4 positives sur 16).
*Limite :* les extraits sont courts (un par document en moyenne) : le corpus est petit ; la valeur du découpage se verra avec un corpus plus riche.

---

### P9 — Frontend par famille

**Objectif.** Une application par famille, avec le Copilot comme panneau contextuel (partie 11 du rapport).

**P9.1 — Socle** (après P3, ou sur des maquettes d'API dès P0.3)
- Next.js 14, TypeScript, Tailwind, shadcn/ui, ECharts, TanStack Query.
- Connexion, sélecteur de profils en dev, cookies, middleware qui vérifie le jeton via le JWKS.
- Mise en page par famille, Copilot en panneau latéral, Mes accès, Pourquoi ce refus, Mes questions,
  groupes masqués, indicateur d'état du LLM.

**P9.2 — Pages, dans l'ordre**

| Ordre | Famille | Pages | A besoin de |
|---|---|---|---|
| 1 | DIR | Tableau de bord, carte par wilaya, comparatifs, flux agrégés, export PDF | P6 |
| 2 | MKT | Constructeur de segments, ciblage, export avec double validation, suivi des campagnes, rétention | P6, P2 (SoD S2) |
| 3 | AUD | Journal et vérification de la chaîne, refus par motif, alertes d'inférence, exports, **comptes et révocation**, revue des accès, front de Pareto | P3, P4, P7 |
| 4 | PRD | Fiche produit, potentiel, ventes croisées, répartition du score | P6 |
| 5 | DAT | Explorateur pseudonymisé, profilage, requêtes enregistrées | P6 |

**P9.3 — Qualité**
- Format algérien (DZD, `jj/mm/aaaa`), badges de sensibilité, accessibilité, états vides.
- Tests de bout en bout (Playwright) : connexion, une question par famille, un refus, une révocation.

**Critère de fin.** Une démonstration de bout en bout par famille, en mode `mock` puis en mode `remote`.

---

### P10 — Mesures et rapport

**Objectif.** Remplir les tableaux du mémoire avec des mesures reproductibles.

**Tâches**
- Benchmark des modèles sur la station via Tailscale (partie 15.7 du rapport) : précision, fuites, latence
  p50 et p95, VRAM et part en GPU, **temps réseau mesuré à part**, 3 passes par modèle.
- Choix du modèle final (le plus précis avec une p95 inférieure à 8 s).
- Mesures de sécurité : 0 fuite sur les attaques, délai de révocation (révocation par AUD, puis refus de la
  requête suivante), expiration de CDD.
- Mesures du RAG (rappel@4, MRR) et de l'optimiseur (hypervolume).
- Préparation de la démonstration : plan A (`remote`), plan B (`local`), plan C (vidéo).

**Critère de fin.** Tous les tableaux du rapport sont remplis, avec les versions du pilote, d'Ollama et du modèle notées.

---

## 4. Dépendances et indépendances

### 4.1 Matrice des dépendances

Lecture : la ligne **dépend** de la colonne. ● = dépendance forte (impossible de commencer sans), ○ = dépendance
faible (seulement pour l'intégration de fin), vide = indépendantes.

| | P0 | P1 | P2 | P3 | P4 | P5 | P6 | P7 | P8 | P9 |
|---|---|---|---|---|---|---|---|---|---|---|
| **P1** Données | ● | | | | | | | | | |
| **P2** Matrice et PDP | ● | ● (P1.1) | | | | | | | | |
| **P3** Authentification | ● | ● (P1.2) | ○ (postes de P2.1) | | | | | | | |
| **P4** Anti-inférence | ● | ● | | | | | | | | |
| **P5** Client LLM | ● | | | | | | | | | |
| **P6** Sémantique | ● | ● | ● | ○ | ○ | ● | | | | |
| **P7** Optimiseur | ● | ● (P1.1) | ● | | | | ● (P6.1 seul) | | | |
| **P8** RAG | ● | ● | ● | | | ○ | ○ (P8.4) | | | |
| **P9** Frontend | ● | | | ● (socle) | ○ (AUD) | | ● (pages) | ○ (AUD) | | |
| **P10** Mesures | ● | ● | ● | ○ | ○ | ● | ● | ○ | ● | ○ (démo) |

### 4.2 Phases indépendantes entre elles (peuvent avancer en même temps)

| Groupe | Phases | Pourquoi elles sont indépendantes |
|---|---|---|
| **Après P0** | **P1** et **P5** | P5 ne touche que `sga.llm` et `sga.settings`, P1 ne touche que les données |
| **Après P0** | **P8.1** (rédaction du corpus) et tout le reste | C'est du texte : il ne dépend d'aucun code |
| **Après P0.3** | **P9.1** (socle frontend sur maquettes d'API) et tout le backend | Les contrats d'API sont figés en P0.3 |
| **Après P1** | **P2**, **P3** et **P4** | Trois modules distincts : `sga.pdp`, `sga.auth` et `sga.iam`, `securite.*`. Seul lien : P3 lit la liste des postes, figée dès P2.1 (première journée de P2) |
| **Après P2** | **P6** et **P7** (à partir de P6.1) | L'optimiseur n'utilise que `modele.yaml`, jamais le compilateur |
| **Après P2** | **P7** et **P3**, **P4**, **P5**, **P8** | L'optimiseur est un module hors ligne isolé |
| **Pendant P6** | **P9.2** (pages AUD : comptes, journal) et P6 | Les pages AUD ne passent pas par le Copilot |

### 4.3 Phases dépendantes (ordre obligatoire)

| Chaîne | Raison |
|---|---|
| **P0 → tout** | On ne construit pas sur du code qui va être supprimé, et les contrats doivent être figés |
| **P1 → P2, P3, P4** | La matrice s'appuie sur les groupes du catalogue, `iam.poste` sur `ref.produit`, et l'anti-inférence sur `client_index` |
| **P2 → P6** | Le PDP décide **avant** la compilation : le compilateur a besoin des modes par colonne |
| **P5 → P6** | Le pipeline sémantique appelle le LLM via `LlmClient` (le mode `mock` suffit pour avancer) |
| **P6.1 → P7** | La couverture se calcule à partir des indicateurs et dimensions de `modele.yaml` |
| **P6 → P8.4** | On injecte le sens (RAG) dans un prompt qui doit déjà exister |
| **P3 → P9.1** | Le frontend réel a besoin de la connexion (les maquettes permettent de commencer avant) |
| **P6 → P9.2** (DIR, MKT, PRD, DAT) | Ces pages affichent les réponses du Copilot et les indicateurs compilés |
| **P7 → page AUD « front de Pareto »** | La page affiche le résultat de l'optimiseur |
| **P6 et P8 → P10** | On mesure le pipeline final |

### 4.4 Chemin critique

```
P0 (1 sem) → P1 (1,5 sem) → P2 (1 sem) → P6 (2 sem) → P9 pages (≈1,5 sem après P6) → P10 (1 sem)
```

Environ **8 semaines** sur le chemin critique. Tout retard sur P1, P2 ou P6 retarde la fin du projet.
P3, P4, P5, P7 et P8 ont de la marge : elles se font en parallèle du chemin critique.

---

## 5. Organisation dans le binôme et calendrier

### 5.1 Répartition

| Personne A (données, sémantique, LLM) | Personne B (identités, optimiseur, interfaces) |
|---|---|
| P0 avec B | P0 avec A |
| P1 avec B | P1 avec A |
| **P2** Matrice et PDP | **P3** Authentification JWT |
| **P4** Anti-inférence | **P5** Client LLM et Tailscale (sa station) |
| **P6** Couche sémantique (chemin critique) | **P7** Optimiseur |
| **P8** RAG | **P9** Frontend |
| **P10** Mesures, avec B pour la station | P10 avec A |

### 5.2 Calendrier indicatif (en semaines)

| Semaine | Personne A | Personne B |
|---|---|---|
| 1 | P0 : nettoyage, contrats | P0 : documentation, ADR, Tailscale sur la station |
| 2 | P1 : catalogue, schémas | P1 : générateur, vue matérialisée |
| 3 | P1 (fin), P2 : matrice | P5 : client LLM, puis P8.1 (corpus) |
| 4 | P2 : PDP, Z3 | P3 : schéma `iam`, chargeur, jetons |
| 5 | P4 : anti-inférence, puis P6.1 et P6.2 | P3 : connexion durcie, PEP, sélecteur |
| 6 | P6 : traduction, compilateur | P7 : optimiseur (à partir de P6.1) et P9.1 (socle) |
| 7 | P6 : `sql_guard`, pipeline, benchmark | P9.1 (socle), P9.2 : DIR |
| 8 | P8.2 à P8.4 : RAG | P9.2 : MKT, AUD |
| 9 | P10 : benchmark sur la station | P9.2 : PRD, DAT, tests de bout en bout |
| 10 | P10 : rédaction des mesures | Démonstration, plans A, B et C |

Points de synchronisation obligatoires :
- **Fin de semaine 1** : contrats figés (P0.3), relus par les deux personnes.
- **Début de semaine 3** : `matrice.yaml` avec ses postes (P2.1), dont P3 a besoin.
- **Fin de semaine 5** : `modele.yaml` (P6.1), dont P7 a besoin.
- **Fin de semaine 7** : API du Copilot stable, dont les pages DIR, MKT, PRD et DAT ont besoin.

---

## 6. Si le temps manque

- **Indispensable** : P0 à P6, puis P9 avec le socle, DIR, MKT et AUD.
- **Version réduite** :
  - P7 : garder l'ancien optimiseur en l'assumant dans le rapport (« petit espace, vérifié par un oracle ») ;
  - P8 : seulement réécrire le corpus et le seuil, sans recherche hybride ;
  - P2.3 : laisser Z3 à l'exécution plutôt qu'en CI ;
  - P3.7 et SoD S2 : revue des accès et double validation décrites dans le rapport sans être implémentées ;
  - P9 : PRD et DAT en pages simples.
- **À ne jamais sacrifier** : P0 (surtout les contrats de P0.3) et les tests d'attaque de P6.7.
