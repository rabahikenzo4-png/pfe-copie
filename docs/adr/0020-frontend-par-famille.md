# ADR 0020 — Frontend par famille et Copilot contextuel

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 7**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE.md`, partie 11.
**Nouveau** (ancienne phase 9).

## Décision
- Une application par famille ; le Copilot est un **panneau contextuel** présent sur chaque page, pas l'unique interface.
- Socle commun : accueil par famille et poste, Copilot, « Mes accès », « Pourquoi ce refus ? », historique des questions, signalement
  des groupes masqués.
- Ordre de réalisation : socle, DIR, MKT, ADM, AUD, PRD, DAT (« trois familles bien faites valent mieux que six à moitié »).
- Stack inchangé : Next.js 14 + ECharts. Authentification par code + PKCE (`sga-frontend`) ; aucun mot de passe direct.
