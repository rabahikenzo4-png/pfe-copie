# ADR 0019 — Authentification JWT interne, gestion des postes et familles dans PostgreSQL et révocation immédiate

**Statut :** accepté (2026-12-18). L'abandon de l'objectif 3 du cahier a été validé (question 1 du rapport v2).
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 3.6, 5.5 et 10 ; contrat `docs/contrats/jeton.md`.
**Remplace** les ADR 0005 (realm Keycloak et claims) et 0011 (IGA midPoint, agent RH), ainsi que l'objectif 3 du
cahier des charges (« Gestion dynamique du cycle de vie RH, NLP → IGA »).

## Contexte
- Le développement se fait sur un portable de 12 Go de RAM (WSL2 plafonné à 5 Go). midPoint (2 à 4 Go) ne peut pas
  y tourner avec le reste de la pile ; Keycloak ajoute environ 0,8 Go.
- midPoint n'était pas la source de vérité (comptes créés par l'import du realm, RH en compte de service : I6),
  et le parsing RH par LLM avait des effets de bord (alias « marketing » → Analyste : I12).
- L'effort doit se concentrer sur le cœur scientifique : couche sémantique, PDP, anti-inférence, NSGA-II.

## Décision
1. **Suppression** de midPoint, de Keycloak, du parcours RH en langage naturel et de la famille ADM. Code retiré en P0 :
   `iam/{midpoint,keycloak_admin,provisioning,reconcile,hr_rules,hr_service,bootstrap}.py`, `llm/hr_extract.py`,
   `infra/keycloak/`, `08_midpoint.sql`, route `POST /hr/instructions`.
2. **Source de vérité des comptes** : `policy/utilisateurs.yaml` (qui occupe quel poste, jusqu'à quand), modifié
   uniquement par revue de code (auteur ≠ relecteur : SoD S4). Aucun mot de passe dans ce fichier.
3. **Projection** dans le schéma PostgreSQL `iam` (`poste`, `utilisateurs`, `session`, `revocation`, `revue_acces`)
   par `python -m sga.iam charger`, qui révoque automatiquement tout compte dont le poste, la famille, le produit ou
   `valid_until` change, et désactive les comptes retirés.
4. **Émission des jetons par l'API** (`sga.auth`) : JWT RS256, `kid`, durée 15 minutes, claims `sub`, `famille`,
   `poste`, `produit` (PRD), `valid_until` ; JWKS publié sur `/.well-known/jwks.json` ; rafraîchissement opaque de
   8 h haché dans `iam.session` ; cookies `HttpOnly`, `Secure`, `SameSite=Strict`.
5. **Contrôles du PEP à chaque requête** : signature et claims, `iam.revocation`, état du compte et `valid_until`
   relus en base (cache de 30 s au plus), cohérence des claims avec la base ; base injoignable → `503`.
6. **Connexion durcie** : argon2id, réponse uniforme (pas d'énumération), verrouillage après 5 échecs pendant
   15 minutes, limite par IP, journal d'audit de chaque événement, rotation de clé.
7. **Sélecteur de profils de démonstration** : uniquement si `SGA_ENV=dev` ; ailleurs la route n'est pas enregistrée,
   et l'API refuse de démarrer si `SGA_DEMO_SELECTOR=1` hors dev.
8. **AUD** consulte les comptes, **révoque** avec motif et mène la **revue trimestrielle des accès** ; il ne crée ni
   ne modifie aucun compte et n'agit jamais sur le sien (SoD S1, contraintes `CHECK`).
9. **Réversibilité** : les claims et le JWKS sont compatibles OIDC. Rebrancher Keycloak revient à changer
   `SGA_OIDC_ISSUER` et `SGA_OIDC_JWKS_URL`, sans toucher au PEP ni au PDP.

## Transition (P0 → P3)
Entre P0 et P3, aucun émetteur de jetons n'existe : l'API vérifie des jetons RS256 (tests avec des clés générées),
et le registre de révocation reste lu dans Neo4j (`graph/identity_store.py`, réduit à la lecture). P3 le remplace par
`iam.revocation` et supprime ce module.

## Conséquences
- Perdu par rapport au cahier : le parsing RH en langage naturel, les workflows d'approbation et la réconciliation
  midPoint, la mesure du délai de propagation IAM.
- Conservé : attribution par poste, expiration UCON, révocation immédiate, revue des accès, audit nominatif.
- Nouveau risque : la connexion est notre code (défaut D10), d'où les exigences du point 6 et une couverture de
  branches de 100 % imposée sur `sga.auth`.
