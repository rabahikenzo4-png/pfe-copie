"""Authentification interne (refonte v2, ADR 0019) : jetons RS256 émis et vérifiés par l'API.

Remplace Keycloak et midPoint. Contrat des jetons : `docs/contrats/jeton.md`.
Les modules purs (clés, mots de passe, jetons, service, contrôle) sont couverts à 100 % ;
`stockage_pg` n'est exercé que par les tests d'intégration PostgreSQL.
"""
