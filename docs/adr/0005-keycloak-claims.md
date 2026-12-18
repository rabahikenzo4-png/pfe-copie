# ADR 0005 — Realm Keycloak `sga` et contrat des claims

**Statut :** remplacé par l'ADR 0019 (2026-12-18, refonte v2 : Keycloak supprimé, claims `famille`, `poste`, `produit`, `valid_until`).
*Ancien statut : accepté (Phase 2).*

## Décision
- Realm `sga`, importé depuis `infra/keycloak/realm-sga.json` (5 utilisateurs synthétiques, un par profil du cahier, section 6).
- Claims du jeton d'accès (valeurs verbatim du cahier) :
  - `role` : `Analyste_Marketing` | `Data_Scientist` | `Product_Owner` | `Data_Engineer` | `Auditeur_Interne`
  - `mls` : `Confidentiel-Métier` | `Restreint-Analytique` | `Confidentiel-Métier (Agrégé)` | `Technique-Admin` | `Audit-Global`
  - `direction` : libellé de l'organigramme ; `valid_until` : date ISO-8601 UTC, facultative (absente = sans expiration).
- Audience `sga-api` ; issuer figé par `KC_HOSTNAME` (`http://localhost:8080/realms/sga`).
- Les 4 attributs sont déclarés dans le *user profile* avec lecture/écriture **admin uniquement** : un utilisateur ne peut pas modifier son propre rôle ou niveau MLS.
- Le backend n'accepte que RS256 (clés publiques via JWKS), rejette `none`/HS256, et vérifie `exp`, `iss`, `aud`, `sub` et la validité des claims. Réponse `401` ; `503` si Keycloak est injoignable.
- `valid_until` est transporté et lu en Phase 2 ; le blocage après expiration (UCON) relève du PDP (Phase 3).
- Clients : `sga-api` (bearer-only), `sga-frontend` (PKCE), `sga-test` et `sga-test-short` (mot de passe direct, jetons de 5 s) : **développement uniquement**.

## Conséquences
Le jeton ne fait que transporter l'identité ; aucune décision d'accès n'y est prise (ADR 0002).
