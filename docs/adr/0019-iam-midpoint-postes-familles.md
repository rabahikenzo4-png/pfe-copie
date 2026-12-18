# ADR 0019 — IAM : postes et familles dans midPoint, RH humaine, réconciliation planifiée

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE.md`, partie 10 et 14 (question 10).
**Remplace** l'ADR 0011.

## Décision
- **midPoint est la source de vérité** (personnes, postes, contrats) ; tous les comptes y naissent. Keycloak n'est qu'une projection.
- Un `RoleType` métier par poste (porte `produit`), un `RoleType` applicatif par famille, inducement poste → famille, `validTo` → `valid_until`,
  exclusions de rôles (SoD), campagne de certification trimestrielle (AUD), tâche de réconciliation planifiée (fin de CDD → désactivation et
  révocation des sessions).
- Le compte de service `sga-hr` **disparaît** : la RH est une personne de la famille ADM. Parcours : phrase libre → LLM → JSON qui
  **pré-remplit un formulaire** → correction et confirmation humaines → validation déterministe (`hr_rules`) → midPoint. Audit nominatif.
- Postes en **liste fermée** (corrige l'alias « marketing » → Analyste, I12).
- Claims : `famille`, `poste`, `produit`, `valid_until` ; `mls` et `direction` retirés.
- Realm livré sans utilisateur ni client de test (déjà appliqué pour les clients : ADR 0013, D7).

## À valider
Workflow d'approbation midPoint pour les postes DAT ?
