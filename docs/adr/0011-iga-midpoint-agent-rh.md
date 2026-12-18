# ADR 0011 — IGA : midPoint, agent RH NLP, provisionnement et révocation (Phase 8)

**Statut :** remplacé par l'ADR 0019 (2026-12-18, refonte v2 : midPoint, Keycloak et parcours RH supprimés).
*Ancien statut : accepté (Phase 8).*

## Contexte
Le cahier (couche 0) veut qu'une instruction RH en langage naturel (« Embauche de Nazim en CDD pour
6 mois », « Mutation de Sarah du Pôle Retail vers la Direction de l'Audit ») devienne un JSON, soit
réconciliée par Evolveum midPoint, puis propagée vers Keycloak (attributs `valid_until`, rôle…) et
Neo4j, avec révocation en cascade et blocage UCON après expiration. Le LLM ne décide jamais d'un droit
(ADR 0002).

## Décisions

### Architecture
`instruction → agent NLP (LLM, JSON contraint) → validation déterministe → midPoint → propagation →
Keycloak + Neo4j`.
- **midPoint 4.8.15 LTS** (image `evolveum/midpoint:4.8.15-alpine`, dépôt **natif PostgreSQL**) est la
  source de vérité des identités. Profil Docker **`iga`** (et `full`) : `midpoint-init` (schéma via
  `ninja`) puis `midpoint`, limité à 2 Go, port 8090. Base et rôle dédiés `midpoint` créés par
  `08_midpoint.sql` (additif, idempotent, sans droit sur la base applicative). Le volume `midpoint_home`
  est monté sur `/opt/midpoint/var` (le conteneur ignore `MIDPOINT_HOME`).
- **Pas de connecteur ConnId vers Keycloak** : aucun n'existe prêt à l'emploi. Notre service
  `sga.iam.provisioning` lit l'état de midPoint (REST) et l'applique à Keycloak (API d'administration)
  et Neo4j. Ce choix évite un connecteur scripté lourd sur le portable de 12 Go.
- **Objets midPoint** : un `RoleType` par profil métier (5), un `OrgType` par direction (3),
  `activation/validTo` = fin de CDD (`valid_until`), `administrativeStatus` = activé/désactivé. Les
  formats REST ont été validés contre une instance réelle (création, `PATCH` avec `replace` de
  `assignment`, recherche par filtre texte).

### Autorité RH
- **Compte de service `sga-hr`** (client confidentiel Keycloak, hors des 5 profils) : seul autorisé à
  appeler `POST /hr/instructions` (`azp = sga-hr`, signature RS256, `iss`, `aud`). Un profil métier,
  même Data_Scientist, reçoit `401 wrong_client`. `sga-provisioning` : second compte de service avec les
  rôles `manage-users`, `view-users`, `query-users` du `realm-management`. Les deux sont créés
  **idempotemment dans le realm existant** par `python -m sga.iam.bootstrap` (ou le service
  `hr-bootstrap`) ; le fichier du realm n'est pas modifié (un import ne s'applique qu'à la création).
- **Le LLM n'extrait qu'un dictionnaire non fiable** (`sga.llm.hr_extract`, schéma contraint).
  `sga.iam.hr_rules.validate` (pur, **100 % des branches**, sous contrat « aucun LLM ») décide :
  action connue, nom bien formé, rôle parmi les 5, direction connue et **cohérente avec le rôle**,
  CDD de **1 à 24 mois** (CDI sans durée), dates avec fuseau.
- **Confirmation par le texte** : un rôle ou une direction extrait doit être confirmé par des
  mots-clés de l'instruction (`ROLE_ALIASES`, `DIRECTION_ALIASES`) ; un rôle est aussi accepté s'il est
  impliqué par une direction confirmée qui n'a qu'un seul rôle (Audit, DSI). Constaté en réel : le 1.5b a
  traduit « Data Analyst » en `Data_Scientist` (plus privilégié) ; l'instruction est désormais refusée
  (`role_non_confirme`) au lieu d'escalader silencieusement. `terminate` n'utilise que le nom (effet
  immédiat) ; `mutate` n'utilise ni contrat ni durée.

### Propagation et révocation en cascade
- `Provisioner.apply(plan)` écrit dans midPoint (création, remplacement de **toutes** les
  affectations, désactivation) puis `sync` relit midPoint : utilisateur Keycloak créé/mis à jour
  (attributs `role`, `direction`, `mls`, `valid_until`, activé ou non), relations Neo4j
  (`HAS_ROLE`, `MEMBER_OF`) remplacées.
- **Révocation** quand le rôle ou la direction change, ou que le compte est désactivé (départ, fin de
  CDD) : (1) affectations midPoint remplacées, (2) **sessions Keycloak révoquées** (`logout`),
  (3) anciennes relations Neo4j supprimées, (4) `User.revoked_before = int(now) + 1` dans Neo4j.
- **Révocation immédiate des jetons déjà émis** : le jeton d'accès Keycloak dure 5 minutes et
  n'est vérifié que localement ; le PEP d'entrée refuse maintenant tout jeton dont `iat <
  revoked_before` (`401 token_revoked`). Si le registre (Neo4j) est injoignable, l'API répond
  `503 revocation_check_unavailable` (**fail-closed** : toutes les routes protégées en dépendent).
- **UCON** : inchangé dans le PDP (`valid_until` du jeton, borne incluse). La réconciliation
  (`Provisioner.reconcile_expired`, `python -m sga.iam.reconcile`, à planifier) ferme en plus le compte
  et les sessions à l'échéance. Elle n'est pas planifiée automatiquement.
- **Audit chaîné** (acteur `sga-hr` / `HR_Service`) : `hr_instruction`, `hr_rejected`, `hr_applied`
  (avec les délais), `hr_revoked`, `hr_failed`. Écriture obligatoire (fail-closed).

## Mesures (portable, stack locale ; `reports/phase8_propagation.json`, 3 répétitions)
| Mesure | p50 | max |
|---|---|---|
| Embauche → premier jeton valide | 0,64 s | 0,78 s |
| Fin de CDD : réconciliation (désactivation + révocation) | 0,19 s | 0,20 s |
| Mutation → ancien jeton refusé | 0,30 s | 0,32 s |
| Mutation → nouveau jeton valide (profil Audit) | 1,10 s | 1,18 s |
| Départ → jeton refusé | 0,30 s | 0,31 s |

L'extraction par le LLM (1.5b, portable) domine largement le délai d'une instruction réelle : 8 à 22 s.
Le « nouveau jeton » attend jusqu'à 1 s car `revoked_before` est arrondi à la seconde supérieure.

## Limites
- Qualité d'extraction du 1.5b : il ajoute du bruit (durées inventées) ; le contrôle déterministe
  refuse ou ignore, jamais n'escalade. À remesurer avec le 7b.
- Pas de confirmation humaine avant application ; un mode « simulation » pourrait être ajouté (Phase 9).
- Le provisionnement n'est pas transactionnel entre midPoint, Keycloak et Neo4j : en cas d'échec
  partiel, `hr_failed` est journalisé et une nouvelle `sync` rejoue l'état de midPoint (idempotente).
- Mots de passe : les comptes créés n'ont pas de mot de passe (SSO attendu) ; seul le test en pose un.
- Secrets de développement (`change-me*`) ; mémoire : midPoint (~1,1 Go réels) ne tient pas avec
  l'API et Ollama sous le plafond WSL2 de 6 Go sur le portable (profil `iga` isolé).

## Vérification
- Unitaires : `tests/iam/` (règles à 100 %, clients à transport simulé, provisionnement, service RH,
  autorité `sga-hr`, révocation côté PEP).
- Réels (`tests/integration/test_hr_iga.py`, `SGA_TEST_MIDPOINT_URL`) : Nazim CDD (jeton, PDP `ucon`
  juste après `valid_until`, réconciliation, sessions à 0), Sarah Retail → Audit (cascade midPoint,
  Keycloak, Neo4j, ancien jeton `token_revoked`, nouveau jeton Auditeur refusé par le PDP sur les
  données clients), départ, doublons.
- Bout en bout manuel avec le vrai LLM et un jeton `sga-hr` (journal d'audit jetable).
