# Contrat : jeton d'accès et session

> Figé en phase P0.3. Implémenté en P3 (`sga.auth`), vérifié par le PEP (`sga.iam.jwt`), lu par le
> frontend (P9). Toute modification passe par l'ADR 0019 et prévient P3 et P9.

## 1. Jeton d'accès (JWT)

| Élément | Valeur | Remarque |
|---|---|---|
| `alg` (en-tête) | `RS256` | Tout autre algorithme est refusé (`unsupported_algorithm`), y compris `none` et `HS256` |
| `kid` (en-tête) | Identifiant de la clé de signature | Permet la rotation : deux clés publiées pendant 15 minutes |
| `iss` | `sga-api` | Variable `SGA_OIDC_ISSUER` |
| `aud` | `sga` | Variable `SGA_OIDC_AUDIENCE` |
| `sub` | Identifiant stable du compte, ex. `u-prd-01` | Celui de `policy/utilisateurs.yaml` |
| `iat` | Instant d'émission (epoch, secondes) | Comparé à `iam.revocation.revoked_before` |
| `exp` | `iat + 900` (15 minutes) | |
| `jti` | UUID v4 | Unicité, traçabilité dans le journal d'audit |
| `famille` | `DIR`, `MKT`, `PRD`, `DAT` ou `AUD` | Déduite du poste |
| `poste` | Code du poste, ex. `CDP_EPARGNE` | Celui de `policy/matrice.yaml` |
| `produit` | Code produit, ex. `epargne` | **Présent seulement pour PRD**, absent sinon |
| `valid_until` | Date ISO 8601, ex. `2027-04-05T00:00:00Z` | **Absent** pour un CDI |

Claims **retirés** par rapport aux 5 profils : `role`, `mls`, `direction`, `preferred_username`.
L'habilitation MLS se déduit de la famille dans `policy/matrice.yaml`, jamais du jeton.

Exemple de charge utile :

```json
{
  "iss": "sga-api", "aud": "sga", "sub": "u-prd-01",
  "iat": 1797840000, "exp": 1797840900, "jti": "6f1c0e2a-1b7e-4f43-9d2b-6f2f8c1a9e10",
  "famille": "PRD", "poste": "CDP_EPARGNE", "produit": "epargne",
  "valid_until": "2027-04-05T00:00:00Z"
}
```

## 2. Clés

- Clé privée RS256 (2048 bits minimum) : fichier PEM hors Git, chemin dans `SGA_JWT_PRIVATE_KEY_FILE`,
  générée par `python -m sga.settings init`. Identifiant dans `SGA_JWT_KID`.
- Clé publique : `GET /.well-known/jwks.json` (format JWKS standard).
- Réversibilité : rebrancher un fournisseur OIDC (Keycloak…) revient à changer `SGA_OIDC_ISSUER` et
  `SGA_OIDC_JWKS_URL`, à condition qu'il émette les mêmes claims métier.

## 3. Transport et session

| Élément | Valeur |
|---|---|
| Cookie du jeton d'accès | `sga_acces` : `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, durée 15 minutes |
| Cookie de rafraîchissement | `sga_session` : jeton opaque de 32 octets aléatoires, `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/auth`, durée 8 heures |
| Stockage du rafraîchissement | Haché SHA-256 dans `iam.session`, renouvelé à chaque usage (l'ancien est invalidé) |
| En-tête alternatif | `Authorization: Bearer <jeton>` accepté pour les tests et les outils en ligne de commande |
| Navigateur | Jamais de `localStorage` ni de `sessionStorage` |

En mode `SGA_ENV=dev` uniquement, `Secure` peut être omis sur `http://localhost`.

## 4. Contrôles du PEP, dans l'ordre

| # | Contrôle | Échec |
|---|---|---|
| 1 | Jeton présent | `401 jeton_absent` |
| 2 | En-tête lisible, `alg = RS256`, `kid` connu | `401 jeton_invalide` |
| 3 | Signature, `iss`, `aud`, `exp` | `401 jeton_invalide` ou `401 jeton_expire` |
| 4 | Claims métier présents et bien formés | `401 claims_invalides` |
| 5 | `iat` (secondes entières) **strictement supérieur** à la seconde de `revoked_before` | `401 jeton_revoque` |
| 6 | Compte présent, `actif`, `valid_until` non dépassé (cache 30 s au plus) | `401 compte_inactif` ou `401 contrat_expire` |
| 7 | `famille`, `poste`, `produit` du jeton égaux à ceux de `iam.utilisateurs` | `401 claims_perimes` |
| — | Base ou clés injoignables | `503 authentification_indisponible` (échec fermé) |

Les codes d'erreur ci-dessus sont ceux renvoyés dans le champ `erreur` (voir `api.md`).

**Précisions d'implémentation (P3).**
- Le contrôle 5 compare des secondes entières : un jeton émis **dans la même seconde** qu'une révocation est
  refusé (échec fermé) ; la connexion suivante, une seconde plus tard, est acceptée.
- La révocation n'est jamais mise en cache ; seul l'état du compte (contrôle 6) l'est, 30 secondes au plus.
- Se déconnecter écrit une révocation (`motif = deconnexion`, `revoque_par = systeme`) : les jetons d'accès
  déjà émis pour ce compte cessent de valoir, sur tous les appareils, jusqu'à leur renouvellement.
- Une révocation décidée par un auditeur **bloque aussi le compte** (`actif = false`) : sans cela, le
  mot de passe d'un compte compromis permettrait de se reconnecter aussitôt.
- Les cookies expirent à l'instant d'expiration du jeton (`Max-Age` d'environ 15 minutes et 8 heures).
- `valid_until` d'une date `AAAA-MM-JJ` du YAML vaut le premier instant de ce jour en UTC.
